"""Wykrywa stare artykuły, które kanał RSS ponownie podaje z nową datą."""
from __future__ import annotations

import hashlib
import re
import threading
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

CACHE = {}
NOW = None
ENABLED = False
LOCK = threading.Lock()
FAILURES = 0

def dt(v):
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    if not v:
        return None
    for parser in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            d = parser(str(v).strip())
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except Exception:
            pass
    return None

def norm(t):
    t = str(t or "").lower().replace("’", "'")
    t = re.sub(r"^\s*(?:financialjuice|reuters|bloomberg|ap|breaking)\s*:\s*", "", t)
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", t)).strip()

def publisher(n):
    s = str(n.get("source") or "").strip()
    if s.lower().startswith("google news"):
        return s.split("/", 1)[1].strip() if "/" in s else ""
    for prefix in ("Investing.com", "CNBC", "Yahoo Finance", "MarketWatch"):
        if s.lower().startswith(prefix.lower()):
            return prefix
    return s

def headline(n):
    t = str(n.get("title_original") or n.get("title") or "").strip()
    pub = publisher(n)
    if str(n.get("source") or "").lower().startswith("google news"):
        if pub and t.lower().endswith(" - " + pub.lower()):
            t = t[:-(len(pub) + 3)].strip()
        # Agregator może pozostawić nazwę wydawcy w treści nagłówka.
        m = re.search(r"\s+-\s+(.+)$", t)
        if m and pub and len(m.group(1)) <= 45 and len(t[:m.start()].split()) >= 6:
            suffix = norm(m.group(1))
            generic = norm(pub).startswith("breaking news")
            if suffix and (norm(pub) == suffix or norm(pub).startswith(suffix + " ") or generic):
                t = t[:m.start()].strip()
    return t

def key_for(n):
    # Ten sam nagłówek może pojawić się z dopisaną nazwą wydawcy.
    return hashlib.sha1((norm(headline(n)) + "|" + norm(publisher(n))).encode()).hexdigest()[:16]

def same_publisher(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    for suffix in (" com", " co uk"):
        if a.endswith(suffix):
            a = a[:-len(suffix)]
        if b.endswith(suffix):
            b = b[:-len(suffix)]
    return a == b or a.startswith(b + " ") or b.startswith(a + " ")

def eligible(n):
    if not isinstance(n, dict) or n.get("synthetic") or str(n.get("id") or "").startswith("cal_rem_"):
        return False
    if n.get("ai") in ("calendar", "macro"):
        return False
    source = str(n.get("source") or "")
    if source == "Federal Reserve":
        return False
    t = headline(n)
    return len(norm(t).split()) >= 6 and bool(n.get("title_original") or n.get("title"))

def find_original(n, data):
    t = headline(n)
    pub = publisher(n)
    raw = str(n.get("title_original") or n.get("title") or "")
    current = dt(n.get("_published") or n.get("published") or n.get("published_at"))
    if current is None:
        return None
    root = ET.fromstring(data)
    originals = []
    publishers = [pub]
    # Zachowany w nagłówku człon wydawcy, np. "... - ABC News".
    if raw.startswith(t) and raw[len(t):].startswith(" - "):
        publishers.append(raw[len(t) + 3:])
    for el in root.iter("item"):
        original_title = str(el.findtext("title") or "")
        source = str(el.findtext("source") or "").strip()
        if source and original_title.endswith(" - " + source):
            original_title = original_title[:-(len(source) + 3)].strip()
        variants = [original_title]
        if source:
            first = source.split(" - ", 1)[0].strip()
            if first and original_title.endswith(" - " + first):
                variants.append(original_title[:-(len(first) + 3)].strip())
        if not any(norm(v) == norm(t) for v in variants):
            continue
        published = dt(el.findtext("pubDate"))
        if not published:
            continue
        if current - published < timedelta(days=7):
            continue
        matching = any(same_publisher(p, source) or same_publisher(p, source.split(" - ", 1)[0])
                       for p in publishers if p)
        if matching:
            originals.append(published)
    return min(originals) if originals else None

def reset(prev, now, enabled=True):
    global CACHE, NOW, ENABLED, FAILURES
    CACHE = {}
    NOW = now
    ENABLED = enabled
    FAILURES = 0
    old = ((prev or {}).get("meta") or {}).get("republication_checks") or {}
    if isinstance(old, dict):
        for k, v in old.items():
            if not isinstance(v, dict):
                continue
            seen = dt(v.get("s"))
            if seen and now - seen <= timedelta(days=3):
                CACHE[k] = dict(v)

def is_stale(n):
    if not ENABLED or not eligible(n):
        return False
    c = CACHE.get(key_for(n)) or {}
    original = dt(c.get("o"))
    current = dt(n.get("_published") or n.get("published") or n.get("published_at"))
    if original and current and current - original >= timedelta(days=7):
        return True
    return False

def filter_items(u, items, now, network=True):
    global FAILURES
    if not ENABLED:
        return items
    items = list(items or [])
    pending = {}
    for n in items:
        if not eligible(n):
            continue
        k = key_for(n)
        c = CACHE.get(k)
        checked = dt((c or {}).get("c"))
        if c:
            c["s"] = now.isoformat(timespec="seconds")
        if c and checked:
            ttl = timedelta(days=3) if c.get("o") else (
                timedelta(hours=1) if c.get("f") else timedelta(hours=48))
            if now - checked < ttl:
                continue
        if network and len(pending) < 40:
            pending.setdefault(k, n)

    def check(pair):
        global FAILURES
        k, n = pair
        with LOCK:
            if FAILURES >= 4:
                return
        t = headline(n).replace('"', " ").strip()
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": '"' + t + '"', "hl": "en-US", "gl": "US", "ceid": "US:en"})
        stamp = now.isoformat(timespec="seconds")
        try:
            data = u.http_get(url, timeout=6)
            original = find_original(n, data)
            rec = {"c": stamp, "s": stamp}
            if original:
                rec["o"] = original.isoformat(timespec="seconds")
                rec["t"] = t
        except Exception as exc:
            with LOCK:
                FAILURES += 1
                if getattr(exc, "code", None) == 429:
                    FAILURES = 4
            previous = CACHE.get(k) or {}
            if previous.get("o"):
                return
            rec = {"c": stamp, "s": stamp, "f": 1}
        with LOCK:
            CACHE[k] = rec

    if pending:
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(check, pending.items()))

    blocked_titles = stale_titles()
    out = []
    for n in items:
        stale = is_stale(n)
        if not stale and eligible(n):
            # Syndykowana kopia tego samego, bardzo szczegółowego nagłówka.
            h = norm(headline(n))
            if h in blocked_titles and blocking_applies(n, blocked_titles[h]):
                stale = True
        if stale:
            import news_events
            remembered = dict(n)
            remembered["_published"] = now
            remembered["published_at"] = now.isoformat(timespec="seconds")
            news_events._remember(remembered)
            base = headline(n)
            if base:
                news_events._remember({"title_original": base, "_published": now})
            if n.get("title_pl"):
                news_events._remember({"title_original": n["title_pl"], "_published": now})
            for c in CACHE.values():
                if c.get("o") and c.get("t") and norm(c["t"]) == norm(base):
                    p = list(c.get("p") or [])
                    for variant in (n.get("title_original") or n.get("title"), base, n.get("title_pl")):
                        if variant and variant not in p:
                            p.append(variant)
                    c["p"] = p[-12:]
                    break
            u.log("Pominięto ponownie opublikowany stary artykuł:", headline(n))
            continue
        out.append(n)
    return out

def stale_titles():
    out = {}
    for c in CACHE.values():
        if c.get("o") and c.get("t"):
            out[norm(c["t"])] = dt(c["o"])
    return out

def blocking_applies(n, original):
    # Krótsze, powtarzalne nagłówki mogą opisywać nowe podobne wydarzenie.
    current = dt(n.get("_published") or n.get("published") or n.get("published_at"))
    return bool(original and current and current - original >= timedelta(days=7)
                and len(norm(headline(n)).split()) >= 8)

def add_phone_suppressions(records, variants, current, now):
    if not ENABLED:
        return records
    import news_events
    blocked = stale_titles()
    visible = {news_events.title(n) for n in current or [] if isinstance(n, dict)}
    titles = set()
    for c in CACHE.values():
        if c.get("o") and c.get("t"):
            titles.add(c["t"])
    for c_items in [variants or []]:
        for v in c_items:
            if not isinstance(v, dict):
                continue
            tv = str(v.get("title_original") or v.get("title") or "").strip()
            if is_stale(v) or (norm(headline(v)) in blocked and blocking_applies(v, blocked[norm(headline(v))])):
                titles.add(tv)
    for k, v in CACHE.items():
        if v.get("o"):
            titles.update(v.get("p") or [])
    # Zapamiętaj warianty, aby blokada przetrwała kolejny przebieg.
    for t in titles:
        if t and t not in visible:
            records[t] = now.isoformat(timespec="seconds")
    for c in CACHE.values():
        if not c.get("o") or not c.get("t"):
            continue
        base = norm(c["t"])
        p = list(c.get("p") or [])
        for t in titles:
            nt = norm(t)
            if (nt == base or nt.startswith(base + " ")) and t not in p:
                p.append(t)
        c["p"] = p[-12:]
    return records

def export():
    items = sorted(CACHE.items(), key=lambda kv: kv[1].get("s", ""))
    return dict(items[-150:])

def phone_titles():
    import phone_suppression
    out = set()
    for c in CACHE.values():
        if c.get("o"):
            if c.get("t"):
                out.add(phone_suppression.normalize(c["t"]))
            out.update(phone_suppression.normalize(t) for t in c.get("p") or [])
    return out
