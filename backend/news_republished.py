"""Wykrywa stare artykuły, które kanał RSS ponownie podaje z nową datą."""
from __future__ import annotations

import hashlib
import html
import ipaddress
import json
from html.parser import HTMLParser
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

FED_FEED = "https://www.federalreserve.gov/feeds/press_monetary.xml"
FED_DECISION = re.compile(
    r"^(?:(?:breaking|update)\s*:\s*)?(?:the\s+)?"
    r"(?:(?:u\.?s\.?|american)\s+)?(?:federal reserve|fed|fomc|federal open market committee)\s+"
    r"(?:(?:has|had|just|again|unanimously)\s+)*"
    r"(?:"
    r"(?:raises?|raised|hikes?|hiked|cuts?|lowers?|lowered|reduces?|reduced|increases?|increased|"
    r"holds?|held|keeps?|kept|leaves?|left|maintains?|maintained)\s+"
    r"(?:(?:its|the|benchmark|key|main|short-term|overnight|federal funds|us|u\.s\.)\s+)*"
    r"(?:interest rates?|rates?|borrowing costs)"
    r"|"
    r"(?:announces?|announced|approves?|approved|delivers?|delivered)\s+"
    r"(?:(?:a|an|another|new|first|second|third|quarter-point|half-point)\s+)*"
    r"(?:interest[- ]rate|rate)\s+(?:hike|cut|increase|reduction|hold)"
    r")\b", re.I)

FED_LOADED = False
FED_DATA = None
FED_ERROR = None
FED_LOCK = threading.Lock()
HOST_FAILURES = {}
VERSION = 2
PHONE_CHECKED = set()
FED_CHECKED = set()

def fed_decision(n):
    t = headline(n)
    if not FED_DECISION.search(t):
        return False
    return not re.search(
        r"\?|\b(?:emergency|unscheduled|intermeeting|inter-meeting|forecasts?|expectations?|"
        r"projections?|not|denies|denied)\b", t, re.I)

def scheduled_fed(u, current):
    docs = getattr(u, "DOCS", None)
    if not docs:
        return False
    try:
        import json
        from pathlib import Path
        data = json.loads((Path(docs) / "calendar.json").read_text(encoding="utf-8"))
        for e in data.get("events") or []:
            title = str(e.get("title_pl") or "")
            if "decyzja fed" in title.lower() or "fomc" in title.lower():
                when = dt(e.get("time_utc"))
                if when and timedelta(hours=-2) <= current - when <= timedelta(days=7):
                    return True
    except Exception:
        pass
    return False

def fed_original(u, n, now):
    global FED_LOADED, FED_DATA, FED_ERROR
    current = dt(n.get("_published") or n.get("published") or n.get("published_at"))
    if current is None:
        return None
    with FED_LOCK:
        if not FED_LOADED:
            FED_LOADED = True
            try:
                FED_DATA = u.http_get(FED_FEED, timeout=8)
            except Exception as exc:
                FED_ERROR = exc
        if FED_ERROR is not None:
            raise FED_ERROR
        data = FED_DATA
    root = ET.fromstring(data)
    decisions = []
    recent_monetary = []
    for el in root.iter("item"):
        title = str(el.findtext("title") or "").strip()
        published = dt(el.findtext("pubDate"))
        if not published:
            continue
        low = title.lower()
        if "fomc statement" in low or ("federal open market committee" in low and "statement" in low):
            decisions.append(published)
        if low.startswith("minutes of") or "tentative schedule" in low:
            continue
        # Każdy inny świeży komunikat monetarny może opisywać nadzwyczajną decyzję.
        if now - published < timedelta(days=7) or current - published < timedelta(days=7):
            recent_monetary.append(published)
    if not decisions:
        raise ValueError("Brak decyzji FOMC w oficjalnym kanale Fed")
    latest = max(decisions)
    if recent_monetary or scheduled_fed(u, current):
        return None
    if current - latest >= timedelta(days=7):
        return latest
    return None

def direct_url(n):
    url = str(n.get("url") or n.get("link") or "").strip()
    try:
        p = urllib.parse.urlsplit(url)
        host = (p.hostname or "").lower()
        if p.scheme not in ("http", "https") or not host or p.username or p.password:
            return ""
        if host == "google.com" or host.endswith(".google.com"):
            return ""
        if "." not in host or host.endswith((".local", ".localhost", ".internal")):
            return ""
        try:
            ipaddress.ip_address(host)
            return ""
        except ValueError:
            pass
        return url
    except ValueError:
        return ""

class ArticlePage(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.scripts = []
        self.capture = False
        self.buffer = []

    def handle_starttag(self, tag, attrs):
        a = {str(k).lower(): v for k, v in attrs if k and v is not None}
        if tag.lower() == "meta":
            name = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if name in ("og:title", "twitter:title", "article:published_time", "datepublished"):
                self.meta.setdefault(name, a.get("content") or "")
        elif tag.lower() == "script" and a.get("type", "").lower().split(";")[0].strip() == "application/ld+json":
            self.capture = True
            self.buffer = []

    def handle_data(self, data):
        if self.capture:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "script" and self.capture:
            self.scripts.append("".join(self.buffer))
            self.capture = False
            self.buffer = []

def title_matches(candidate, wanted):
    candidate = html.unescape(str(candidate or "")).strip()
    a, b = norm(candidate), norm(wanted)
    if not a or not b:
        return False
    if a == b:
        return True
    for sep in (" | ", " - ", " – ", " — "):
        if sep in candidate:
            left, right = candidate.rsplit(sep, 1)
            if norm(left) == b and 0 < len(right) <= 45:
                return True
    return False

def page_original(n, data):
    current = dt(n.get("_published") or n.get("published") or n.get("published_at"))
    if current is None:
        return None
    if isinstance(data, bytes):
        data = data.decode("utf-8", errors="ignore")
    page = ArticlePage()
    page.feed(data)
    t = headline(n)
    dates = []
    live = []

    def walk(obj):
        if isinstance(obj, list):
            for x in obj:
                walk(x)
        elif isinstance(obj, dict):
            types = obj.get("@type") or []
            if isinstance(types, str):
                types = [types]
            types = [str(x) for x in types] if isinstance(types, list) else []
            if any(x.endswith("Article") or x in ("BlogPosting", "LiveBlogPosting") for x in types):
                if any(title_matches(obj.get(k), t) for k in ("headline", "name") if isinstance(obj.get(k), str)):
                    published = parse_page_date(obj.get("datePublished"))
                    if published:
                        dates.append(published)
                    if "LiveBlogPosting" in types:
                        modified = parse_page_date(obj.get("dateModified"))
                        if modified:
                            dates.append(modified)
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    walk(v)

    for script in page.scripts:
        try:
            walk(json.loads(script))
        except (ValueError, TypeError, RecursionError):
            continue
    if any(title_matches(page.meta.get(k), t) for k in ("og:title", "twitter:title")):
        published = parse_page_date(page.meta.get("article:published_time") or page.meta.get("datepublished"))
        if published:
            dates.append(published)
    if not dates or any(current - d < timedelta(days=7) for d in dates):
        return None
    return max(dates)

def parse_page_date(v):
    if not isinstance(v, str):
        return None
    v = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", v.strip())
    # Datę dzienną lub całkowicie niejednoznaczną pozostaw bez rozstrzygnięcia.
    if not re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", v):
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None

def method(n):
    if fed_decision(n):
        return "fed"
    if direct_url(n):
        return "page"
    return ""

def reset(prev, now, enabled=True):
    global CACHE, NOW, ENABLED, FAILURES, FED_LOADED, FED_DATA, FED_ERROR, HOST_FAILURES
    FED_LOADED, FED_DATA, FED_ERROR = False, None, None
    HOST_FAILURES = {}
    PHONE_CHECKED.clear()
    FED_CHECKED.clear()
    CACHE = {}
    NOW = now
    ENABLED = enabled
    FAILURES = 0
    old = ((prev or {}).get("meta") or {}).get("republication_checks") or {}
    if isinstance(old, dict):
        for k, v in old.items():
            if not isinstance(v, dict) or v.get("v") != VERSION:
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
        m = method(n)
        if not m:
            continue
        k = key_for(n)
        c = CACHE.get(k)
        checked = dt((c or {}).get("c"))
        if c:
            c["s"] = now.isoformat(timespec="seconds")
        if c and checked:
            ttl = timedelta(days=3) if c.get("o") else (
                timedelta(hours=1) if c.get("f") else timedelta(hours=48))
            if m == "fed":
                # Każdy przebieg ponownie sprawdza oficjalne komunikaty Fed.
                if k in FED_CHECKED and now - checked < timedelta(minutes=10):
                    continue
                if network:
                    pending.setdefault(k, n)
                continue
            if now - checked < ttl:
                continue
        if network and (len(pending) < 20 or m == "fed"):
            pending.setdefault(k, n)

    def check(pair):
        global FAILURES
        k, n = pair
        m = method(n)
        url = FED_FEED if m == "fed" else direct_url(n)
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        with LOCK:
            if HOST_FAILURES.get(host, 0) >= 2:
                return
        t = headline(n).strip()
        stamp = now.isoformat(timespec="seconds")
        try:
            if m == "fed":
                original = fed_original(u, n, now)
            else:
                original = page_original(n, u.http_get(url, timeout=6))
            rec = {"c": stamp, "s": stamp, "v": VERSION, "m": m}
            if original:
                rec["o"] = original.isoformat(timespec="seconds")
                rec["t"] = t
                with LOCK:
                    previous = CACHE.get(k) or {}
                    if previous.get("o") and previous.get("p"):
                        rec["p"] = list(previous["p"])
        except Exception as exc:
            with LOCK:
                FAILURES += 1
                HOST_FAILURES[host] = HOST_FAILURES.get(host, 0) + 1
                u.log("Nie udało się sprawdzić daty artykułu:", host, type(exc).__name__)
            previous = CACHE.get(k) or {}
            if previous.get("o"):
                return
            rec = {"c": stamp, "s": stamp, "f": 1, "v": VERSION, "m": m}
        with LOCK:
            CACHE[k] = rec

    # Najpierw oficjalne decyzje Fed, niezależnie od dostępności stron wydawców.
    fed = [(k, n) for k, n in pending.items() if method(n) == "fed"]
    pages = [(k, n) for k, n in pending.items() if method(n) != "fed"]
    for pair in fed:
        FED_CHECKED.add(pair[0])
        check(pair)
    if pages:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(check, pages))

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

def check_phone_fed(u, variants, now):
    """Sprawdź też nagłówki o decyzjach Fed dostępne tylko w kanałach telefonu."""
    if not ENABLED:
        return
    for n in variants or []:
        if not eligible(n) or not fed_decision(n):
            continue
        k = key_for(n)
        c = CACHE.get(k) or {}
        checked = dt(c.get("c"))
        if checked and now - checked < timedelta(minutes=1):
            continue
        if k in PHONE_CHECKED:
            continue
        PHONE_CHECKED.add(k)
        stamp = now.isoformat(timespec="seconds")
        try:
            original = fed_original(u, n, now)
        except Exception as exc:
            u.log("Nie udało się sprawdzić decyzji Fed:", type(exc).__name__)
            return
        # Zachowaj istniejące warianty, jeśli wiadomość nadal jest stara.
        if original and c.get("o"):
            c["c"] = stamp
            c["s"] = stamp
            c["o"] = original.isoformat(timespec="seconds")
            continue
        rec = {"c": stamp, "s": stamp, "v": VERSION, "m": "fed"}
        if original:
            rec["o"] = original.isoformat(timespec="seconds")
            rec["t"] = headline(n)
        CACHE[k] = rec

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
