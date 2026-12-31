"""Automatyczna kontrola publikowanego radaru. Działa w każdym przebiegu, bez zapytań do Gemini."""
from __future__ import annotations

import base64
import copy
import json
import math
import os
import re
import urllib.parse
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import analysis_concrete as ac
import calendar_feed as cf
import impact_scale
import macro_release
import news_consistency

WARSAW = ZoneInfo("Europe/Warsaw")
NEW_YORK = ZoneInfo("America/New_York")
TOKEN_EXPIRY = date(2027, 12, 27)
PAGES_URL = "https://87murawski.github.io/us100-market-radar/radar.json"
PRICE_RE = re.compile(r"(?<![\d:])\d{2}[ \u00a0\u202f]\d{3}(?:[,.]\d+)?(?!\d)")
ALERT_AFTER = 3
REMIND_HOURS = 24


def parse(v):
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=WARSAW)
    if not isinstance(v, str) or not v:
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=WARSAW)
    except ValueError:
        return None


def finite(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def price_num(s):
    return float(re.sub(r"[ \u00a0\u202f]", "", s).replace(",", "."))


def unquoted(text):
    return re.sub(r"„[^”]*”", " ", text or "")


def normalize_text(text: str) -> str:
    """Bezpieczne poprawki językowe; cytowane nagłówki pozostają bez zmian."""
    if not isinstance(text, str):
        return text

    def fix(s):
        # "spadła o -42 pkt (-0,15%)" -> "spadła o 42 pkt (0,15%)"
        pat = re.compile(
            r"\b(spad\w*|obniż\w*|straci\w*|zjecha\w*|zesz\w*|zmniejsz\w*)\s+o\s+[-−](\d+(?:[.,]\d+)?)\s*"
            r"(pkt|punkt\w*|%)(?:\s*\(\s*[-−](\d+(?:[.,]\d+)?)\s*%\s*\))?", re.I)

        def rep(m):
            out = f"{m.group(1)} o {m.group(2)} {m.group(3)}"
            if m.group(4):
                out += f" (-{m.group(4)}%)"
            return out

        s = pat.sub(rep, s)
        # Podwojone przedrostki czasowników opisujących ruch ceny.
        s = re.sub(r"\bz{2,}(ysk\w*)", r"z\1", s, flags=re.I)
        s = re.sub(r"\bZ{2,}(ysk\w*)", r"Z\1", s)
        s = re.sub(r"\bw{2,}(zr[oó]s\w*)", r"w\1", s, flags=re.I)
        s = re.sub(r"\bs{2,}(pad\w*)", r"s\1", s, flags=re.I)
        s = re.sub(r"\bss+(traci\w*|trac[ąi]\w*)", r"s\1", s, flags=re.I)
        s = re.sub(r"\b((?:cena|indeks|rynek|się|o|na|w|z|do|i|oraz))\s+\1\b", r"\1", s, flags=re.I)
        s = re.sub(r"\b(wzros\w*|zysk\w*)\s+o\s+\+(\d)", r"\1 o \2", s, flags=re.I)
        s = re.sub(r"\bwg\.\s+", "według ", s)
        s = re.sub(r"\bwedług\s+(\d{2}[ \u00a0\u202f]\d{3}(?:[,.]\d+)?\s*\([^()]*nie XTB\))", r"przy cenie \1", s)
        s = re.sub(r"\bwedług\s+(\d{2}[ \u00a0\u202f]\d{3}(?:[,.]\d+)?)", r"przy cenie \1", s)
        s = re.sub(r"\buwaga na o (\d\d:\d\d)", r"uwaga na wydarzenie o \1", s)
        s = re.sub(r"\bo\s+o\s+(\d\d:\d\d)", r"o \1", s)
        # Stary format zapasowy: [opóźnienie ok. 10 min), nie XTB; ...
        s = s.replace("[opóźnienie ok. 10 min), nie XTB", "[opóźnienie ok. 10 min], nie XTB")
        s = re.sub(r"\((opóźnienie ok\. \d+ min|ostatnie notowanie), nie XTB(;|\.)", r"\1, nie XTB)\2", s)
        return s

    parts = re.split(r"(„[^”]*”)", text)
    return "".join(p if p.startswith("„") and p.endswith("”") else fix(p) for p in parts)


def source_age_issues(text, market, facts, now):
    issues = []
    text = unquoted(text or "")
    symbol = market.get("symbol") or "NQ=F"
    ts = finite(market.get("last_trade_ts"))
    if not ts and isinstance(market.get("last_trade_time"), datetime):
        ts = market["last_trade_time"].timestamp()
    age = max(0.0, (now.timestamp() - ts) / 60.0) if ts else None
    if age is None and facts and facts.get("price_age_min") is not None:
        age = float(facts["price_age_min"])
    B = chr(92)
    delay_pattern = "opó[zź]ni" + B + "w*(?:[^.;]|[.]){0,25}?" + B + "b10" + B + "s*min|" + B + "b10[- ]minut" + B + "w*" + B + "s+opó[zź]ni"
    delay = re.search(delay_pattern, text, re.I)
    if delay and ((age is not None and (age > 15 or age < 5))
                  or market.get("data_stale") or market.get("index_close_fallback")):
        issues.append("analiza podaje nieprawdziwe opóźnienie ok. 10 min")
    if symbol == "NQ=F" and market.get("market_open", True) and age is not None and (market.get("data_stale") or age > 25):
        m = re.search("sprzed +([0-9]+) +min", text)
        if m and age - int(m.group(1)) > 10:
            issues.append("analiza podaje nieaktualny wiek ceny")
    if market.get("index_close_fallback"):
        label = str(market.get("index_close_label") or "")
        close_time = label.split()[-1] if label else ""
        if "zamknię" not in text.lower() or (close_time and close_time not in text):
            issues.append("analiza nie podaje czasu zamknięcia ^NDX")
        lq = market.get("live_qqq")
        has_qqq = (isinstance(lq, dict) and lq.get("change_pct") is not None) or (
            facts and facts.get("qqq_live_pct") is not None)
        if has_qqq and "QQQ" not in text:
            issues.append("analiza nie podaje bieżącej zmiany QQQ")

    if facts and facts.get("day_range_source"):
        sentences = re.split("(?<=[.!?]) +", text.replace(chr(10), " "))
        for sentence in sentences:
            if not PRICE_RE.search(sentence):
                continue
            range_words = re.search(r"zakres\w*\s+dnia|szczyt\w*\s+dnia|doł\w*\s+dnia|maksimum\s+dnia|minimum\s+dnia", sentence, re.I)
            level_words = re.search(r"wsparc\w*|op[oó]r\w*|opor\w*", sentence, re.I)
            if range_words or level_words:
                cleaned = re.sub(r"(?:vs|względem)\s+(?:poprzedniego\s+)?(?:zamknięci\w*\s+)?\^NDX", "", sentence, flags=re.I)
                if symbol not in cleaned:
                    issues.append("zakres dnia lub poziomy bez oznaczenia źródła " + symbol)
    return list(dict.fromkeys(issues))


def analysis_issues(analysis: dict | None, facts: dict | None, market: dict, trend: dict,
                    calendar: dict | None, now: datetime) -> list[str]:
    if not isinstance(analysis, dict) or not isinstance(analysis.get("text_pl"), str) or not analysis["text_pl"].strip():
        return ["brak analizy"]
    text = analysis["text_pl"]
    own = macro_release.without_release_sentence(analysis).get("text_pl") or ""
    own = unquoted(own)
    issues = []
    price = finite(market.get("price")) or 0
    sig = analysis.get("facts_sig") or {}
    reference = finite(sig.get("price")) or price
    symbol = market.get("symbol") or "NQ=F"

    if price > 0:
        if "nie XTB" not in own:
            issues.append("brak oznaczenia nie XTB")
        named = set()
        if re.search(r"\^NDX", own):
            named.add("^NDX")
        if "NQ=F" in own:
            named.add("NQ=F")
        if symbol in ("^NDX",) and "NQ=F" in named:
            issues.append("analiza podaje inne źródło ceny")
        if symbol == "NQ=F" and "^NDX" in named and "NQ=F" not in named:
            issues.append("analiza podaje inne źródło ceny")
        if sig.get("price_symbol") and sig.get("price_symbol") != symbol:
            issues.append("zmiana źródła ceny od poprzedniej analizy")
        provider = market.get("price_provider") or (facts or {}).get("price_provider")
        if ac.analysis_provider_changed(analysis, provider):
            issues.append("zmiana dostawcy ceny od poprzedniej analizy")

    if own.count("(") != own.count(")") or own.count("[") != own.count("]"):
        issues.append("niezamknięty nawias")
    if re.search(r"\b(None|NaN|nan|null)\b", own):
        issues.append("brakująca wartość w analizie")
    if ac.mentions_arrow(own):
        issues.append("opis zmiennej strzałki")

    # Check every quoted index level against facts and the price at generation.
    if price > 0:
        levels = []
        if facts:
            levels = ac.level_values(facts)
        for m in PRICE_RE.finditer(own):
            v = price_num(m.group())
            if abs(v / price - 1) > 0.05:
                issues.append(f"poziom {m.group()} niezgodny ze skalą ceny")
                break
        if facts and levels:
            # A cached analysis may mention slightly older EMA values. Allow a small drift.
            generated = parse(analysis.get("generated_at"))
            fresh = generated is not None and abs((now - generated).total_seconds()) <= 90
            tolerance = max(2.0, price * (0.00015 if fresh else 0.0015))
            allowed = levels + ([finite(sig.get("price"))] if finite(sig.get("price")) else [])
            for x in analysis.get("verified_levels") or []:
                if finite(x):
                    allowed.append(float(x))
            for m in PRICE_RE.finditer(own):
                v = price_num(m.group())
                if not any(abs(v - x) <= tolerance for x in allowed):
                    issues.append(f"poziom {m.group()} nie występuje w danych")
                    break

    # Named day extremes should match the official session extremes.
    for labels, key in ((r"szczyt\w* dnia|maksimum dnia", "day_high"),
                        (r"doł\w* dnia|minimum dnia", "day_low")):
        expected = finite((facts or {}).get(key)) or finite(market.get(key))
        if not expected:
            continue
        pats = [
            rf"\b(?:{labels})\s*(?:to|wyniósł|wynosi|wyniósł|osiągnął|na poziomie|:)?\s*({PRICE_RE.pattern})",
            rf"\b(?:{labels})\s+(?:zanotowano\s+)?o\s+\d\d:\d\d\s+na\s+(?:poziomie\s+)?({PRICE_RE.pattern})",
        ]
        for pat in pats:
            for m in re.finditer(pat, own, re.I):
                v = price_num(m.group(1))
                if abs(v - expected) > max(3.0, expected * 0.0003):
                    issues.append("nieaktualny szczyt lub dołek dnia")
                    break

    # Day extreme and its time, in either common word order.
    if facts:
        for labels, key in ((r"szczyt\w* dnia", "day_high"), (r"doł\w* dnia", "day_low")):
            expected_time = facts.get(key + "_time")
            if not expected_time:
                continue
            for pat in (
                rf"\b(?:{labels})\s+{PRICE_RE.pattern}\s*(?:\(|o\s+|z\s+)(\d\d:\d\d)",
                rf"\b(?:{labels})\s+(?:zanotowano\s+)?o\s+(\d\d:\d\d)\s+na\s+",
                rf"\b(?:{labels})\s+z\s+(\d\d:\d\d)\s+na\s+",
            ):
                for m in re.finditer(pat, own, re.I):
                    if m.group(1) != expected_time:
                        issues.append("niezgodna godzina szczytu lub dołka dnia")

    # Support and resistance relative to the price used when the analysis was written.
    for kind, pat in (
        ("support", rf"\bwsparc(?:ie|ia)\s*(?:to|jest|:)?\s*({PRICE_RE.pattern})"),
        ("resistance", rf"\bop(?:ór|oru)\s*(?:to|jest|:)?\s*({PRICE_RE.pattern})"),
    ):
        for m in re.finditer(pat, own, re.I):
            v = price_num(m.group(1))
            p = price or reference
            tol = max(5.0, p * 0.001)
            if p and kind == "support" and v > p + tol:
                issues.append("wsparcie powyżej ceny")
            if p and kind == "resistance" and v < p - tol:
                issues.append("opór poniżej ceny")

    low = own.lower()
    st = str(trend.get("status") or "")
    strong = bool((facts or {}).get("trend_strong", trend.get("edge_strong", False)))
    # Broader wording than the original validator: "przy tendencji spadkowej sprzedający mają przewagę".
    up = re.search(
        r"(?:tendencj\w*|trend\w*)\s+(?:jest\s+|15m\s+(?:jest\s+)?)?(?:umiarkowanie\s+)?wzrostow|"
        r"kupując\w*\s+mają\s+(?:\w+\s+)?przewagę|przewagę\s+mają\s+kupując", low)
    down = re.search(
        r"(?:tendencj\w*|trend\w*)\s+(?:jest\s+|15m\s+(?:jest\s+)?)?(?:umiarkowanie\s+)?spadkow|"
        r"sprzedając\w*\s+mają\s+(?:\w+\s+)?przewagę|przewagę\s+mają\s+sprzedając", low)
    edge_up = re.search(r"kupując\w*\s+mają\s+(?:\w+\s+)?przewagę|przewagę\s+mają\s+kupując", low)
    edge_down = re.search(r"sprzedając\w*\s+mają\s+(?:\w+\s+)?przewagę|przewagę\s+mają\s+sprzedając", low)
    if (st == "SPADKOWY" and up) or (st == "WZROSTOWY" and down):
        issues.append("analiza przeczy tendencji")
    if st in ("KONSOLIDACJA", "BRAK PRZEWAGI") and (up or down):
        issues.append("analiza podaje kierunek podczas konsolidacji")
    if not strong and (edge_up or edge_down):
        issues.append("analiza podaje przewagę bez potwierdzenia")

    events = (calendar or {}).get("events") or []
    upcoming = []
    for e in events:
        if not isinstance(e, dict):
            continue
        t = parse(e.get("time_utc") or e.get("time_pl"))
        if t and e.get("importance") in ("wysoka", "średnia") and 0 < (t - now).total_seconds() <= 3600:
            upcoming.append((t, e))
    upcoming.sort(key=lambda x: x[0])
    for t, e in upcoming[:3]:
        if t.astimezone(WARSAW).strftime("%H:%M") not in own:
            issues.append("brak nadchodzącej publikacji makro")
            break

    # A statement that a macro release will happen must refer to a future calendar event.
    future_pat = re.compile(
        r"(?:\b(?:uwaga|uważać|uważać)\s+na\b[^.;]{0,90}|"
        r"\bdalej\b[^.;]{0,90}|"
        r"[^.;]{0,100}\b(?:odbędzie się|rozpocznie się|zostanie opublikowan\w*|czeka\w*)\b[^.;]{0,60})",
        re.I)
    for m in future_pat.finditer(own):
        frag = m.group()
        if not re.search(r"\bfed\b|\bfomc\b|protok\w*|konferencj\w*|\bcpi\b|\bppi\b|\bpce\b|\bnfp\b|\bpkb\b|"
                         r"publikacj\w*|odczyt\w*|makro|inflacj\w*|decyzj\w*", frag, re.I):
            continue
        for hm in re.findall(r"\b(?:o|na)\s+(\d{1,2}:\d{2})\b", frag):
            matches = []
            for e in events:
                t = parse(e.get("time_utc") or e.get("time_pl")) if isinstance(e, dict) else None
                if t and t.astimezone(WARSAW).strftime("%H:%M") == hm.zfill(5) and abs((t - now).total_seconds()) < 36 * 3600:
                    matches.append(t)
            if matches and not any(t > now for t in matches):
                issues.append(f"analiza zapowiada wydarzenie, które już się odbyło ({hm})")
                break
            if not matches and calendar is not None and events:
                issue_time = frag.lower()
                if re.search(r"konferencj|decyzj.{0,15}fed|protok", issue_time):
                    issues.append(f"zapowiedź wydarzenia Fed spoza kalendarza ({hm})")
                    break

    if ac.false_fed_mention(text, now):
        issues.append("nieistniejące wydarzenie Fed")

    # Generic Fed decision/press conference check for any day.
    for clause in re.split(r"(?<=[.!?;])\s+", own):
        kind = None
        if re.search(r"konferencj\w*\s+(?:prasow\w*\s+)?(?:fed\b|fomc\b|rezerwy|szefa fed)", clause, re.I):
            kind = "Konferencja prasowa"
        elif re.search(r"decyzj\w*\s+(?:fed\b|fomc\b)", clause, re.I):
            kind = "Decyzja Fed"
        if kind and calendar is not None and events:
            day = now.astimezone(WARSAW).date()
            found = False
            for e in events:
                t = parse(e.get("time_utc") or e.get("time_pl")) if isinstance(e, dict) else None
                if t and str(e.get("title_pl") or "").startswith(kind):
                    if -1 <= (t.astimezone(WARSAW).date() - day).days <= 1:
                        found = True
            if not found:
                issues.append("wydarzenie Fed niezgodne z kalendarzem")

    # Referenced times of past news must correspond to a known headline when facts are available.
    if facts:
        known = set(re.findall(r"\b\d{2}:\d{2}\b", json.dumps(
            {k: v for k, v in facts.items() if not k.startswith("_") or k == "_known_news_times"},
            ensure_ascii=False, default=str)))
        extra = set(facts.get("_known_news_times") or [])
        for m in re.finditer(
            r"\b[Oo] (?:godzinie )?(\d{2}:\d{2})\s+(?:podano|pojawiła się|pojawił się|opublikowano|napłynęła|przekazano)",
            own):
            if (extra or facts.get("headlines")) and m.group(1) not in known | extra:
                issues.append(f"godzina wiadomości {m.group(1)} niezgodna z danymi")

    issues.extend(source_age_issues(own, market, facts, now))
    return list(dict.fromkeys(issues))


def countdown(n: dict) -> bool:
    return bool(n.get("ai") == "calendar" or str(n.get("id") or "").startswith("cal_rem_")
                or re.match(r"^Za \d+ min \(\d{2}:\d{2}\):", str(n.get("title_pl") or "")))


def countdown_time(n: dict):
    t = parse(n.get("event_time"))
    if t:
        return t
    m = re.match(r"^Za \d+ min \((\d{2}):(\d{2})\):", str(n.get("title_pl") or ""))
    pub = parse(n.get("published_at"))
    if not m or not pub:
        return None
    pub = pub.astimezone(WARSAW)
    ev = pub.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
    if ev < pub - timedelta(hours=12):
        ev += timedelta(days=1)
    return ev


def normalize_key(s):
    return re.sub(r"[^\w]+", " ", str(s or "").lower()).strip()


def check_calendar(calendar: dict | None, now: datetime) -> tuple[dict | None, list[str], list[str]]:
    """Kalendarz względem zapisanych oficjalnych harmonogramów BLS, Census i ISM oraz kalendarza poprzedniego."""
    if not isinstance(calendar, dict):
        return calendar, ["brak kalendarza"], []
    cal = copy.deepcopy(calendar)
    cal, _ = cf.remove_false_fed_events(cal)
    issues, fixed = [], []
    events = []
    seen = set()
    for e in cal.get("events") or []:
        if not isinstance(e, dict):
            fixed.append("usunięto niepoprawny wpis kalendarza")
            continue
        t = parse(e.get("time_utc") or e.get("time_pl"))
        if t is None or e.get("id") in cf.FALSE_FED_EVENT_IDS:
            fixed.append("usunięto niepoprawny wpis kalendarza")
            continue
        key = (e.get("title_pl"), t.astimezone(timezone.utc).isoformat())
        if key in seen:
            fixed.append("usunięto powtórzony wpis kalendarza")
            continue
        seen.add(key)
        pl = t.astimezone(WARSAW)
        if e.get("hour_pl") != pl.strftime("%H:%M") or e.get("date") != pl.date().isoformat():
            e["hour_pl"] = pl.strftime("%H:%M")
            e["date"] = pl.date().isoformat()
            e["time_pl"] = pl.isoformat(timespec="minutes")
            e["date_pl"] = f"{cf.PL_WEEKDAYS[pl.weekday()]}, {pl.strftime('%d.%m.%Y')}"
            fixed.append("poprawiono czas polski w kalendarzu")
        events.append(e)

    official = cf.from_bls_schedule() + [
        e for e in cf.official_fallbacks(now) if e.get("importance") != "święto"]
    for mo, dd in cf.RETAIL_2027:
        official.append(cf._event("Sprzedaż detaliczna", cf._ny(date(2027, mo, dd), 8, 30),
                                  "wysoka", "Census Bureau (harmonogram 2027)", key="Sprzedaż detaliczna"))

    for o in official:
        ot = parse(o["time_utc"])
        if not (now <= ot <= now + timedelta(days=21)):
            continue
        same = [e for e in events if e.get("title_pl") == o["title_pl"]
                and abs((parse(e.get("time_utc") or e.get("time_pl")) - ot).total_seconds()) <= 3 * 86400]
        exact = [e for e in same if parse(e.get("time_utc") or e.get("time_pl")) == ot]
        if exact:
            continue
        # Another live official source can legitimately reschedule a release; report the discrepancy.
        if same:
            issues.append(f"rozbieżność kalendarza: {o['title_pl']} {ot.astimezone(WARSAW):%d.%m %H:%M}")
        else:
            events.append(o)
            fixed.append(f"uzupełniono kalendarz: {o['title_pl']} {ot.astimezone(WARSAW):%d.%m %H:%M}")

    # Major releases on a weekend or a US market holiday are suspicious (weekly claims can move).
    for e in events:
        t = parse(e.get("time_utc") or e.get("time_pl"))
        if e.get("importance") == "wysoka" and t >= now:
            d = t.astimezone(NEW_YORK).date()
            if d.weekday() >= 5 or d.isoformat() in cf.US_MARKET_HOLIDAYS:
                issues.append(f"ważna publikacja w dzień wolny: {e.get('title_pl')} {d:%d.%m}")

    events.sort(key=lambda e: parse(e.get("time_utc") or e.get("time_pl")).timestamp())
    cal["events"] = events
    return cal, issues, fixed


def fetch_json(url: str, timeout: int = 8):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def cnbc_quote(symbol: str) -> dict | None:
    cnbc = {"^NDX": ".NDX", "NQ=F": "@ND.1"}.get(symbol)
    if not cnbc:
        return None
    url = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols="
           + urllib.parse.quote(cnbc, safe="")
           + "&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json")
    data = fetch_json(url)
    quotes = data["FormattedQuoteResult"]["FormattedQuote"]
    if isinstance(quotes, dict):
        quotes = [quotes]
    for q in quotes:
        if q.get("symbol") != cnbc:
            continue
        p = finite(str(q.get("last") or "").replace(",", ""))
        t = parse(str(q.get("last_time") or ""))
        if p and p > 0 and t:
            return {"source": "CNBC", "symbol": symbol, "price": p, "time": t.isoformat(),
                    "previous_close": finite(str(q.get("previous_day_closing") or "").replace(",", ""))}
    return None


def send_health_alert(topic: str, message: str) -> bool:
    server = (os.environ.get("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")
    title = "US100 Market Radar · wymaga uwagi"
    headers = {
        "Title": "=?UTF-8?B?" + base64.b64encode(title.encode("utf-8")).decode("ascii") + "?=",
        "Priority": "high",
        "Tags": "warning",
        "Content-Type": "text/plain; charset=utf-8",
        "User-Agent": "us100-market-radar",
    }
    token = os.environ.get("NTFY_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{server}/{urllib.parse.quote(topic)}", data=message.encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return 200 <= r.status < 300
    except Exception:
        return False


def update_alerts(previous: dict, issues: list, now: datetime, sender=None) -> tuple[dict, list]:
    """Jeden alert na awarię, najwcześniej po 3 kolejnych przebiegach; przypomnienie najwyżej co 24 h."""
    prev_state = previous if isinstance(previous, dict) else {}
    state = {}
    pending = []
    current = {i["code"]: i for i in issues if i.get("severity") == "critical" and not i.get("auto_fallback")}
    for code, issue in current.items():
        old = prev_state.get(code) or {}
        st = {
            "since": old.get("since") or now.isoformat(timespec="seconds"),
            "count": int(old.get("count") or 0) + 1,
            "sent_at": old.get("sent_at"),
            "healthy": 0,
        }
        sent = parse(st["sent_at"])
        if sent is not None and old.get("count") == 0:
            # Krótki powrót po już zgłoszonej awarii nie rozpoczyna nowego alertu,
            # ale przypomnienie po 24 h nadal ma zostać wysłane.
            st["count"] = ALERT_AFTER
        due = sent is None or (now - sent) >= timedelta(hours=REMIND_HOURS)
        threshold = 1 if issue.get("immediate") else ALERT_AFTER
        if st["count"] >= threshold and due:
            pending.append(code)
        state[code] = st
    # Keep resolved incidents briefly so a one-run recovery does not cause another alert.
    for code, old in prev_state.items():
        if code in current or not isinstance(old, dict):
            continue
        healthy = int(old.get("healthy") or 0) + 1
        if healthy < 2 and old.get("sent_at"):
            state[code] = dict(old, healthy=healthy, count=0)
    delivered = []
    if pending and sender:
        by = {i["code"]: i for i in issues}
        msg = "\n".join("• " + by[c]["message"] for c in pending)
        msg += "\nNie opieraj decyzji na nieaktualnych lub niezweryfikowanych danych radaru."
        try:
            ok = bool(sender(msg))
        except Exception:
            ok = False
        if ok:
            for c in pending:
                state[c]["sent_at"] = now.isoformat(timespec="seconds")
            delivered = list(pending)
    return state, delivered


def change_reference_issues(u, market, live_info, now, fixes):
    """Porównuje zmianę procentową z instrumentem i punktem odniesienia podanym w opisie."""
    problems = []
    price = finite(market.get("price"))
    change = finite(market.get("change_pct"))
    if not price or change is None:
        return problems
    symbol = market.get("symbol") or "NQ=F"
    ref = str(market.get("change_reference") or "")
    source = market.get("change_from")
    shown = str(market.get("change_pl") or "")

    def differs(actual, expected):
        return abs(actual - expected) > 0.03

    def calc(a, b):
        a, b = finite(a), finite(b)
        if a and b and a > 0 and b > 0:
            return (a / b - 1.0) * 100.0
        return None

    corrected = None
    if source == "QQQ" and ref != u.QQQ_CHANGE_REF:
        corrected = u.QQQ_CHANGE_REF
    elif symbol == "NQ=F" and "^NDX" in ref:
        # Stare zapisy: zmiana NQ=F względem kontraktu z chwili zamknięcia sesji kasowej.
        corrected = "vs zapisany punkt odniesienia NQ=F"
    elif symbol == "^NDX" and ("NQ=F" in ref or "QQQ" in ref):
        corrected = "vs zapisany punkt odniesienia ^NDX"

    if corrected:
        market["change_reference"] = corrected
        market["change_pl"] = f"{u.pl_pct(change)} · {corrected}"
        fixes.append(f"poprawiono opis punktu odniesienia zmiany: {ref or 'brak'} -> {corrected}")
        note = str(market.get("note") or "")
        if ref and ("Zmiana " + ref + ":") in note:
            market["note"] = note.replace("Zmiana " + ref + ":", "Poziom odniesienia przeliczony dla wyświetlanej ceny:")
        ref = corrected
        shown = market["change_pl"]

    if ref and shown and ref not in shown:
        problems.append("wyświetlany opis zmiany nie odpowiada zapisanemu punktowi odniesienia")

    basis = market.get("change_basis") if isinstance(market.get("change_basis"), dict) else {}
    expected_symbol = None
    if "QQQ" in ref:
        expected_symbol = "QQQ"
    elif "^NDX" in ref:
        expected_symbol = "^NDX"
    elif "NQ=F" in ref:
        expected_symbol = "NQ=F"

    if basis and expected_symbol and basis.get("symbol") != expected_symbol:
        problems.append("źródło obliczenia zmiany jest inne niż w jej opisie")

    actual = None
    if expected_symbol == "QQQ":
        q = live_info.get("qqq") if isinstance(live_info.get("qqq"), dict) else None
        if q:
            qp, _, _ = u.qqq_extended_quote(q)
            actual = calc(qp, q.get("prev_close"))
        if actual is None and basis.get("symbol") == "QQQ":
            actual = calc(basis.get("price"), basis.get("reference"))
        if actual is None:
            lq = market.get("live_qqq") if isinstance(market.get("live_qqq"), dict) else {}
            actual = calc(lq.get("price"), lq.get("prev_close"))
    elif expected_symbol == "^NDX":
        n = live_info.get("ndx") if isinstance(live_info.get("ndx"), dict) else None
        if n:
            actual = calc(price, n.get("prev_close"))
        elif basis.get("symbol") == "^NDX":
            actual = calc(price, basis.get("reference"))
    elif expected_symbol == "NQ=F":
        if basis.get("symbol") == "NQ=F":
            actual = calc(price, basis.get("reference"))
        else:
            actual = calc(price, market.get("prev_close"))

    if actual is not None and differs(change, actual):
        problems.append(
            f"zmiana {u.pl_pct(change)} nie odpowiada punktowi odniesienia {expected_symbol} "
            f"({u.pl_pct(actual)})")

    published = calc(price, market.get("prev_close"))
    if published is not None and differs(change, published):
        problems.append("zmiana procentowa nie zgadza się z ceną i zapisanym punktem odniesienia")
    return list(dict.fromkeys(problems))


def run(u, radar: dict, prev: dict, now: datetime, *, facts=None, calendar=None, live_info=None,
        network: bool = False, dry: bool = True, ntfy_failures: int = 0) -> tuple[dict, dict | None]:
    now = now.astimezone(timezone.utc)
    issues = []
    fixes = []

    def add(code, severity, message, immediate=False):
        if not any(i["code"] == code for i in issues):
            item = {"code": code, "severity": severity, "message": message}
            if immediate:
                item["immediate"] = True
            issues.append(item)

    prev_health = (prev or {}).get("health") or {}
    market = radar.setdefault("market", {})
    trend = radar.setdefault("trend", {})
    meta = radar.setdefault("meta", {})
    live_info = live_info if isinstance(live_info, dict) else {}

    # --- market ---
    symbol = market.get("symbol") or "NQ=F"
    price = finite(market.get("price"))
    prev_close = finite(market.get("prev_close"))
    change = finite(market.get("change_pct"))
    if not price or price <= 0:
        market.update({"data_ok": False, "data_stale": True, "status": "STARE DANE"})
        add("market_missing", "critical", "Radar nie ma aktualnej ceny US100.")
        price = None
    else:
        label = str(market.get("label") or "")
        if symbol not in label or "nie XTB" not in label:
            if symbol == "^NDX" and market.get("data_ok"):
                market["label"] = "US100 (^NDX · na żywo · nie XTB)"
            elif symbol == "NQ=F":
                market["label"] = u.NQ_DELAYED_LABEL if market.get("market_open") else u.NQ_CLOSED_LABEL
            else:
                market["label"] = f"US100 ({symbol} · nie XTB)"
            fixes.append("poprawiono oznaczenie źródła ceny")
        # Zaokrąglenie zapisanej liczby może zmienić zapis najwyżej o 0,1 pkt.
        try:
            displayed = float(re.sub(r"[ \u00a0\u202f]", "", str(market.get("price_pl") or "")).replace(",", "."))
        except ValueError:
            displayed = None
        if displayed is None or abs(displayed - price) > 0.055:
            market["price_pl"] = u.pl_number(price, 1)
            fixes.append("poprawiono zapis ceny")
        reference_problems = change_reference_issues(u, market, live_info, now, fixes)
        if reference_problems:
            add("change_reference", "warning",
                "Niezgodność dziennej zmiany: " + "; ".join(reference_problems) + ".")
        if prev_close and prev_close > 0:
            calculated = (price / prev_close - 1) * 100
            if change is None or abs(calculated - change) > 0.03:
                market["change_pct"] = round(calculated, 3)
                change = calculated
                fixes.append("przeliczono zmianę dzienną")
        if change is not None:
            ref = market.get("change_reference")
            if ref:
                expected = f"{u.pl_pct(change)} · {ref}"
                if market.get("change_pl") != expected:
                    market["change_pl"] = expected
                    if "przeliczono zmianę dzienną" not in fixes:
                        fixes.append("poprawiono zapis zmiany dziennej")

        if market.get("data_ok") is False:
            market["data_stale"] = True
            if market.get("market_open"):
                market["status"] = "STARE DANE"
            add("market_missing", "critical" if market.get("market_open") else "warning",
                "Radar nie mógł pobrać nowych notowań US100 i pokazuje ostatnią zapisaną cenę.")
        else:
            lt = finite(market.get("last_trade_ts"))
            age = (now.timestamp() - lt) / 60 if lt else None
            limit = 8 if symbol == "^NDX" else 30
            if lt and lt > now.timestamp() + 300:
                market.update({"data_stale": True, "status": "STARE DANE"})
                add("market_stale", "critical", "Notowanie US100 ma nieprawidłowy czas.")
            elif market.get("market_open") and (age is None or age > limit):
                grace = symbol == "NQ=F" and not u.futures_price_stale(
                    now, datetime.fromtimestamp(lt, tz=timezone.utc) if lt else None)
                index_close = market.get("index_close_fallback") and symbol == "^NDX" and u.us_session_phase(now) != "regular"
                if not grace and not index_close:
                    market.update({"data_stale": True, "status": "STARE DANE"})
                    add("market_stale", "critical", "Notowania US100 są nieaktualne, mimo że rynek jest otwarty.")
            elif market.get("data_stale"):
                add("market_stale", "critical", "Notowania US100 są nieaktualne.")

        hi, lo = finite(market.get("day_high")), finite(market.get("day_low"))
        if symbol == "^NDX" and market.get("data_ok"):
            if hi is not None and price > hi and price / hi < 1.03:
                market["day_high"] = price
                fixes.append("uzupełniono maksimum dnia")
            if lo is not None and 0 < price < lo and lo / price < 1.03:
                market["day_low"] = price
                fixes.append("uzupełniono minimum dnia")

    # Previous value: reject an implausible jump by restoring the previous verified quote.
    pm = (prev or {}).get("market") or {}
    pp = finite(pm.get("price"))
    if price and pp and pm.get("symbol") == symbol and abs(price / pp - 1) > 0.12:
        old_ts = finite(pm.get("last_trade_ts")) or 0
        if now.timestamp() - old_ts < 6 * 3600:
            restored = copy.deepcopy(pm)
            restored.update({"data_ok": False, "data_stale": True,
                             "status": "STARE DANE" if restored.get("market_open") else "ZAMKNIĘTY"})
            radar["market"] = market = restored
            price = finite(market.get("price"))
            fixes.append("odrzucono nieprawdopodobny skok ceny")
        add("price_jump", "critical", "Radar otrzymał nieprawdopodobną zmianę ceny US100.")

    # --- cross-check against another instrument and, hourly, CNBC ---
    cross = []
    mismatch = False
    if price and market.get("data_ok") is not False:
        phase = u.us_session_phase(now)
        ndx = live_info.get("ndx") if isinstance(live_info.get("ndx"), dict) else None
        qqq = live_info.get("qqq") if isinstance(live_info.get("qqq"), dict) else None
        if phase == "regular" and symbol == "^NDX" and qqq and u.bar_age_sec(qqq, now) <= 600:
            a = finite(market.get("change_pct"))
            _, _, b = u.qqq_extended_quote(qqq)
            b = finite(b)
            # Regular-session QQQ metadata is preferable to avoid extended-hours differences.
            qp, qprev = finite(qqq.get("price")), finite(qqq.get("prev_close"))
            if qp and qprev:
                b = (qp / qprev - 1) * 100
            if a is not None and b is not None:
                diff = abs(a - b)
                cross.append({"source": "QQQ", "type": "zmiana dzienna", "difference_pp": round(diff, 3),
                              "ok": diff <= 0.75})
                mismatch |= diff > 0.75
        if symbol == "NQ=F" and ndx:
            np = finite(ndx.get("price"))
            if np:
                diff = abs(price / np - 1) * 100
                cross.append({"source": "^NDX", "type": "cena kontraktu względem indeksu",
                              "difference_pct": round(diff, 3), "ok": diff <= 4.0})
                mismatch |= diff > 4.0

    hourly = copy.deepcopy(prev_health.get("periodic") or {})
    last_periodic = parse(hourly.get("checked_at"))
    due_periodic = last_periodic is None or (now - last_periodic) >= timedelta(minutes=55)
    if network and due_periodic:
        hourly = {"checked_at": now.isoformat(timespec="seconds")}
        try:
            q = cnbc_quote(symbol)
            if q:
                hourly["cnbc"] = q
            else:
                hourly["cnbc_error"] = "brak notowania"
        except Exception as e:
            hourly["cnbc_error"] = type(e).__name__
        try:
            pages = fetch_json(PAGES_URL + "?health=" + str(int(now.timestamp())))
            pt = parse(pages.get("updated_at"))
            hourly["pages_updated_at"] = pt.isoformat() if pt else None
            if pt is None:
                hourly["pages_error"] = "brak czasu"
        except Exception as e:
            hourly["pages_error"] = type(e).__name__
        pages_time = parse(hourly.get("pages_updated_at"))
        if hourly.get("pages_error") or (pages_time and now - pages_time > timedelta(minutes=40)):
            try:
                raw = fetch_json("https://raw.githubusercontent.com/87murawski/us100-market-radar/main/docs/radar.json?health="
                                 + str(int(now.timestamp())))
                rt = parse(raw.get("updated_at"))
                if rt is None or now - rt > timedelta(minutes=40):
                    hourly["raw_error"] = "stare dane"
            except Exception as e:
                hourly["raw_error"] = type(e).__name__
        previous_official = (prev_health.get("periodic") or {}).get("official_calendar") or {}
        checked_official = parse(previous_official.get("checked_at"))
        if checked_official and now - checked_official < timedelta(hours=6):
            hourly["official_calendar"] = previous_official
        else:
            official = {"checked_at": now.isoformat(timespec="seconds"), "events": [], "sources": []}
            for name, fn in (("Fed", cf.from_fed), ("BEA", cf.from_bea), ("Census", cf.from_census)):
                status = []
                try:
                    got = fn(status)
                    official["sources"].extend(status)
                    for e in got:
                        t = parse(e.get("time_utc"))
                        if t and now <= t <= now + timedelta(days=21):
                            official["events"].append({"title_pl": e["title_pl"], "time_utc": e["time_utc"]})
                except Exception as e:
                    official["sources"].append(f"{name}: błąd {type(e).__name__}")
            hourly["official_calendar"] = official

    independent = hourly.get("cnbc") or {}
    if price and market.get("data_ok") is not False and independent.get("symbol") == symbol:
        it = parse(independent.get("time"))
        checked = parse(hourly.get("checked_at"))
        ip = finite(independent.get("price"))
        # Compare only during the check's own run, because the stored independent quote ages.
        if it and ip and checked and abs((now - checked).total_seconds()) <= 120:
            lt = finite(market.get("last_trade_ts"))
            if lt is None or abs(it.timestamp() - lt) <= 20 * 60:
                diff = abs(price / ip - 1) * 100
                previous_close = finite(independent.get("previous_close"))
                entry = {"source": "CNBC", "type": "ta sama cena", "price": ip,
                         "difference_pct": round(diff, 3), "ok": diff <= 0.6}
                if symbol == "^NDX" and previous_close and prev_close:
                    if abs(prev_close / previous_close - 1) > 0.001:
                        entry["ok"] = False
                        entry["previous_close_mismatch"] = True
                cross.append(entry)
                mismatch |= not entry["ok"]
                hourly["cnbc_mismatch"] = not entry["ok"]

    # Persist an independent mismatch only until the next periodic check; don't discard it after one run.
    if hourly.get("cnbc_mismatch") and not any(c.get("source") == "CNBC" for c in cross):
        mismatch = True
        cross.append({"source": "CNBC", "type": "ta sama cena", "ok": False, "cached": True})
    if mismatch:
        market["data_stale"] = True
        market["status"] = "STARE DANE"
        add("price_mismatch", "critical", "Cena US100 różni się od notowania z drugiego źródła.")

    if hourly.get("pages_error"):
        add("pages", "warning", "Strona GitHub Pages nie odpowiada; aplikacja pobiera dane bezpośrednio z GitHub.")
    elif hourly.get("pages_updated_at"):
        pt = parse(hourly.get("pages_updated_at"))
        checked = parse(hourly.get("checked_at")) or now
        if pt and (checked - pt) > timedelta(minutes=40):
            add("pages", "warning", "Strona GitHub Pages nie publikuje nowych danych od ponad 40 minut; aplikacja pobiera dane bezpośrednio z GitHub.")

    if hourly.get("raw_error"):
        add("publication", "critical", "Ani GitHub Pages, ani bezpośredni adres GitHub nie udostępniają aktualnych danych radaru.")

    # --- trend and arrow ---
    if trend.get("status") not in ("WZROSTOWY", "SPADKOWY", "KONSOLIDACJA", "BRAK PRZEWAGI"):
        trend.update({"status": "KONSOLIDACJA", "confirmed": False, "edge_strong": False})
        fixes.append("zastąpiono nieprawidłową tendencję")
    if market.get("data_stale") or market.get("data_ok") is False:
        if trend.get("edge_strong"):
            trend["edge_strong"] = False
            facts = dict(facts, trend_strong=False) if facts else facts
            fixes.append("wyłączono przewagę przy nieaktualnych danych")

    # --- primary futures feed ---
    feed = market.get("futures_feed") if isinstance(market.get("futures_feed"), dict) else {}
    problem = str(feed.get("problem") or "")
    if u.schedule_open(now):
        displayed_ts = finite(market.get("last_trade_ts"))
        if not problem and market.get("symbol") == "NQ=F" and displayed_ts:
            displayed_dt = datetime.fromtimestamp(displayed_ts, tz=timezone.utc)
            if u.futures_price_stale(now, displayed_dt):
                problem = f"cena NQ=F jest sprzed {int((now - displayed_dt).total_seconds() // 60)} min"
        if not problem:
            problem = str(live_info.get("primary_futures_problem") or "")
        if problem:
            resolved = str(feed.get("resolved_by") or "")
            usable = bool(resolved and market.get("data_ok") is not False and not market.get("data_stale"))
            msg = "Problem z podstawowym kanałem kontraktów: " + problem + "."
            if usable:
                msg += " Radar automatycznie używa zapasowych danych: " + resolved + "."
                fixes.append("automatyczne źródło zapasowe: " + resolved)
            else:
                msg += " Brak aktualnego źródła zapasowego."
            add("futures_feed", "critical", msg)
            issue = next(i for i in issues if i["code"] == "futures_feed")
            issue["auto_fallback"] = usable
            if usable:
                issue["fallback_source"] = resolved

    # --- calendar ---
    cal, cal_issues, cal_fixes = check_calendar(calendar, now)
    fixes.extend(cal_fixes)
    for issue in cal_issues:
        add("calendar_discrepancy", "warning", issue)
    if cal is not None:
        cal_time = parse(cal.get("updated_at"))
        if cal_time and now - cal_time > timedelta(hours=24):
            add("calendar_stale", "critical", "Kalendarz makro nie był aktualizowany od ponad 24 godzin.")
        failed = [s for s in cal.get("sources") or [] if "niedostępny" in str(s) or ": błąd" in str(s)]
        if failed:
            add("calendar_sources", "warning", "Część źródeł kalendarza nie odpowiada; radar używa zapisanych danych.")
    else:
        add("calendar_stale", "critical", "Radar nie ma kalendarza publikacji makro.")

    official = hourly.get("official_calendar") or {}
    if cal is not None:
        for o in official.get("events") or []:
            ot = parse(o.get("time_utc"))
            if not ot or ot <= now:
                continue
            found = False
            for e in cal.get("events") or []:
                et = parse(e.get("time_utc") or e.get("time_pl"))
                if et != ot:
                    continue
                title = str(e.get("title_pl") or "")
                if title == o.get("title_pl") or (
                    str(o.get("title_pl") or "").startswith("Dochody i wydatki") and title.startswith("Inflacja PCE")):
                    found = True
                    break
            if not found:
                # Could be an official rescheduling or a missed refresh; the next calendar refresh will rebuild it.
                add("calendar_official_live", "warning",
                    f"Kalendarz różni się od oficjalnego harmonogramu: {o.get('title_pl')} {ot.astimezone(WARSAW):%d.%m %H:%M}.")

    # --- news ---
    cleaned = []
    ids, titles = set(), set()
    for original in radar.get("news") or []:
        if not isinstance(original, dict):
            fixes.append("usunięto niepoprawną wiadomość")
            continue
        n = dict(original)
        if countdown(n):
            et = countdown_time(n)
            if et is None or et <= now:
                fixes.append("usunięto nieaktualne odliczanie")
                continue
        pt = parse(n.get("published_at"))
        if pt is None or pt > now + timedelta(minutes=5):
            fixes.append("usunięto wiadomość bez prawidłowego czasu")
            continue
        if u.title_needs_translation(n):
            fixes.append("usunięto nieprzetłumaczoną wiadomość")
            continue
        if news_consistency.is_promotional(str(n.get("title_original") or "")):
            fixes.append("usunięto reklamę produktu inwestycyjnego")
            continue
        if not n.get("synthetic") and now - pt > timedelta(hours=48):
            fixes.append("usunięto wiadomość starszą niż 48 h")
            continue
        if str(n.get("id") or "").startswith("sudden_"):
            text_before = str(n.get("title_pl") or "")
            n["title_pl"] = re.sub(r"\b(spadł|wzrósł) o [-−+](\d)", r"\1 o \2", text_before)
            if now - pt > timedelta(hours=1):
                fixes.append("usunięto nieaktualny alert nagłego ruchu")
                continue
        nid = n.get("id")
        title = normalize_key(n.get("title_pl"))
        if (nid and nid in ids) or (title and title in titles):
            fixes.append("usunięto powtórzoną wiadomość")
            continue
        if nid:
            ids.add(nid)
        if title:
            titles.add(title)
        if news_consistency.reconcile(n):
            fixes.append("uzgodniono kierunek lub opis wiadomości")
        imp = n.get("impact")
        if not isinstance(imp, int) or isinstance(imp, bool) or not 1 <= imp <= 5:
            imp = impact_scale.score_item(n).get("wplyw", 2)
            n["impact"] = imp
            fixes.append("poprawiono ocenę wpływu wiadomości")
        try:
            if (not n.get("synthetic") and u.news_filter.is_aggregator(n)
                    and not n.get("corroborated_by") and int(n.get("impact") or 0) > 3):
                n["impact"] = n["wplyw"] = 3
                n["wplyw_pl"] = impact_scale.LABELS[3]
                fixes.append("ograniczono wpływ niepotwierdzonego agregatora")
        except Exception:
            pass
        if "wplyw" in n and n.get("wplyw") != n.get("impact"):
            n["wplyw"] = n["impact"]
            n["wplyw_pl"] = impact_scale.LABELS[int(n["impact"])]
            fixes.append("uzgodniono oceny wpływu wiadomości")
        cleaned.append(n)
    for n in cleaned:
        n["server_verified"] = True
    ordered = u.sort_news_newest(cleaned)
    if [n.get("id") for n in ordered] != [n.get("id") for n in cleaned]:
        fixes.append("posortowano wiadomości od najnowszych")
    radar["news"] = ordered
    meta["news_count"] = len(ordered)

    feeds = [str(f) for f in meta.get("feeds") or []]
    failed_feeds = [f for f in feeds if "BLAD" in f]
    if feeds and len(failed_feeds) == len(feeds):
        add("feeds", "critical", "Żadne źródło wiadomości nie odpowiada.")
    elif failed_feeds:
        add("feeds_partial", "warning", f"Niedostępne źródła wiadomości: {len(failed_feeds)} z {len(feeds)}.")
    if len(feeds) >= 6 and len(failed_feeds) >= math.ceil(len(feeds) * 0.75) and len(failed_feeds) < len(feeds):
        add("feeds", "critical", "Większość źródeł wiadomości nie odpowiada.")

    ai_note = str(meta.get("ai_note") or "")
    ai_state = meta.get("ai_state") or {}
    if meta.get("ai") == "fallback" and ("brak GEMINI" in ai_note or ai_state.get("last_ok") is False):
        add("ai", "warning", "Analiza AI jest chwilowo niedostępna; radar używa analizy wyliczanej automatycznie.")

    if ntfy_failures:
        add("ntfy", "warning", "Nie udało się wysłać powiadomienia ntfy; radar ponowi próbę dla świeżych wiadomości.")

    # --- analysis ---
    analysis = radar.get("analysis")
    if isinstance(analysis, dict) and isinstance(analysis.get("text_pl"), str):
        analysis = dict(analysis)
        release = analysis.get("macro_release_pl")
        base = macro_release.without_release_sentence(analysis)
        normalized = normalize_text(base.get("text_pl") or "")
        if normalized != base.get("text_pl"):
            base["text_pl"] = normalized
            analysis = dict(base)
            if release:
                analysis = macro_release.add_release_sentence(
                    analysis, {"sentence": release, "event_id": analysis.get("macro_release_event") or
                               (radar.get("analysis") or {}).get("macro_release_event")})
            fixes.append("poprawiono język analizy")
        if release:
            release_event = next((e for e in (cal or {}).get("events") or []
                                  if e.get("id") == analysis.get("macro_release_event")), None)
            rt = parse(release_event.get("time_utc") or release_event.get("time_pl")) if release_event else None
            if rt is None or not (timedelta(0) <= now - rt <= timedelta(minutes=60)):
                analysis = macro_release.without_release_sentence(analysis)
                fixes.append("usunięto nieaktualny opis publikacji makro")
        radar["analysis"] = analysis

    check_facts = dict(facts) if isinstance(facts, dict) else None
    if check_facts is not None:
        known_times = set()
        for n in list(ordered) + list((prev or {}).get("news") or []):
            for k in ("published_at", "release_published_at"):
                t = parse(n.get(k)) if isinstance(n, dict) else None
                if t:
                    known_times.add(t.astimezone(WARSAW).strftime("%H:%M"))
        check_facts["_known_news_times"] = sorted(known_times)

    if price:
        found = analysis_issues(radar.get("analysis"), check_facts, market, trend, cal, now)
        if found:
            if check_facts and check_facts.get("price"):
                body = normalize_text(ac.strip_arrow_mentions(ac.fallback_concrete(check_facts)))
                old_analysis = radar.get("analysis") if isinstance(radar.get("analysis"), dict) else {}
                replacement = {
                    "text_pl": f"({now.astimezone(WARSAW):%H:%M}) {ac.strip_time_prefix(body)}",
                    "source": "fallback",
                    "generated_at_pl": f"{now.astimezone(WARSAW):%H:%M}",
                    "generated_at": now.isoformat(timespec="seconds"),
                    "concrete": True,
                    "analysis_version": ac.ANALYSIS_VERSION,
                    "facts_sig": ac.facts_sig(check_facts),
                    "refresh_reason": "kontrola automatyczna: " + "; ".join(found[:4]),
                }
                if old_analysis.get("macro_release_pl"):
                    replacement = macro_release.add_release_sentence(replacement, {
                        "sentence": old_analysis["macro_release_pl"],
                        "event_id": old_analysis.get("macro_release_event")})
                radar["analysis"] = replacement
                fixes.append("zastąpiono analizę tekstem wyliczonym z danych: " + "; ".join(found[:4]))
                remaining = analysis_issues(replacement, check_facts, market, trend, cal, now)
                if remaining:
                    add("analysis", "warning", "Analiza zapasowa wymaga sprawdzenia: " + "; ".join(remaining[:3]))
            else:
                # No facts: remove potentially misleading directional analysis.
                label = market.get("label") or f"{symbol} · nie XTB"
                radar["analysis"] = {
                    "text_pl": (f"({now.astimezone(WARSAW):%H:%M}) Ostatnia dostępna cena: "
                                f"{u.pl_number(price, 1)} ({label}). Brak wystarczających danych do weryfikacji analizy; "
                                "brak wyraźnej przewagi."),
                    "source": "fallback",
                    "generated_at_pl": f"{now.astimezone(WARSAW):%H:%M}",
                    "generated_at": now.isoformat(timespec="seconds"),
                    "concrete": False,
                }
                fixes.append("usunięto nieweryfikowalną analizę")
    else:
        radar["analysis"] = {
            "text_pl": f"({now.astimezone(WARSAW):%H:%M}) Brak aktualnych danych rynkowych. Brak wyraźnej przewagi.",
            "source": "fallback",
            "generated_at_pl": f"{now.astimezone(WARSAW):%H:%M}",
            "generated_at": now.isoformat(timespec="seconds"),
            "concrete": False,
        }

    a = radar.get("analysis")
    if isinstance(a, dict) and check_facts and "verified_levels" not in a:
        a = dict(a)
        a["verified_levels"] = [round(float(x), 2) for x in ac.level_values(check_facts)]
        radar["analysis"] = a

    # --- expiry of the external scheduler token ---
    today = now.astimezone(WARSAW).date()
    days = (TOKEN_EXPIRY - today).days
    if days <= 30:
        if days < 0:
            msg = "Wygasł token GitHub używany przez cron-job.org do aktualizacji radaru co 5 minut. Utwórz nowy token."
        else:
            msg = (f"Token GitHub używany przez cron-job.org do aktualizacji radaru wygasa 27.12.2027 "
                   f"(pozostało dni: {days}). Utwórz nowy token przed tą datą.")
        # Separate stages notify only at 30, 14, 7, 1 and 0 days; each stage is a new incident.
        stage = next(s for s in (0, 1, 7, 14, 30) if days <= s) if days >= 0 else -1
        add(f"token_{stage}", "critical", msg, immediate=True)

    topic = (os.environ.get("NTFY_TOPIC") or "").strip()
    sender = None
    if topic and not dry:
        sender = lambda message: send_health_alert(topic, message)
    alert_state, delivered = update_alerts(prev_health.get("alerts") or {}, issues, now, sender=sender)

    critical = [i for i in issues if i["severity"] == "critical" and not i.get("auto_fallback")]
    status = "error" if critical else ("warning" if issues else "ok")
    if critical:
        message = "Uwaga: " + " ".join(i["message"] for i in critical)
    elif issues:
        message = "Radar działa z ograniczeniami: " + " ".join(i["message"] for i in issues)
    else:
        message = "Automatyczna kontrola danych: wszystko w porządku."
    radar["health"] = {
        "status": status,
        "checked_at": now.astimezone(WARSAW).isoformat(timespec="seconds"),
        "message_pl": message,
        "issues": issues,
        "auto_fixes": list(dict.fromkeys(fixes)),
        "price_checks": cross,
        "periodic": hourly,
        "alerts": alert_state,
    }
    # Existing app and widget already display these fields.
    base_label = f"Aktualizacja: {now.astimezone(WARSAW):%H:%M} (czas PL)"
    radar["updated_label"] = base_label + (" · UWAGA: problem z danymi" if critical else "")
    if critical:
        market["note"] = message + " " + str(market.get("note") or "")
        # Append after the analysis, keeping its required (HH:MM) prefix. Store marker for next run.
        a = radar.get("analysis")
        if isinstance(a, dict) and isinstance(a.get("text_pl"), str):
            a = dict(a)
            warning = "Uwaga: dane rynkowe lub połączenie wymagają sprawdzenia."
            if warning not in a["text_pl"]:
                a["text_pl"] = a["text_pl"] + " " + warning
            a["health_warning_pl"] = warning
            radar["analysis"] = a
    _ = delivered
    return radar, cal


def strip_warning(analysis):
    if not isinstance(analysis, dict) or not analysis.get("health_warning_pl"):
        return analysis
    a = dict(analysis)
    warning = a.pop("health_warning_pl")
    if isinstance(a.get("text_pl"), str):
        a["text_pl"] = a["text_pl"].replace(warning, "").strip()
    return a
