"""Łączy powtarzające się informacje o jednym wydarzeniu i podsumowania okresów, także przez północ."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")

def rx(s):
    return re.compile(s, re.I)

PREFIX = r"^(?:(?:financialjuice|breaking|update|snapshot|live)\s*:\s*)*"
TARIFF = rx(r"\btariffs?\b|\bimport duties\b|\bimport levies\b")
COUNTRIES = {
 "canada": r"canad(?:a|ian|ians)",
 "china": r"china|chinese|beijing",
 "mexico": r"mexico|mexican",
 "europe": r"eu|european union|europe|european",
 "india": r"india|indian",
 "japan": r"japan|japanese",
 "brazil": r"brazil|brazilian",
 "korea": r"south korea|korean",
 "switzerland": r"switzerland|swiss",
}
PRODUCTS = {
 "autos": r"autos?|automobiles?|automotive|auto parts|cars?|vehicles?|trucks?|car imports",
 "copper": r"copper",
 "steel": r"steel",
 "aluminium": r"alumin(?:i)?um",
 "semiconductors": r"chips?|semiconductors?",
 "pharma": r"pharmaceutical\w*|pharma|drugs",
 "lumber": r"lumber|timber",
 "aircraft": r"aircraft|airplanes?|aeroplanes?",
 "furniture": r"furniture",
}
CLARIFICATION = rx(
 r"\btariffs?\b.{0,45}\b(?:only apply|applies only|apply only|will apply only|only applies)\b|"
 r"\b(?:only apply|applies only|apply only)\b|"
 r"\bremov\w*\s+(?:the\s+)?references?\s+to\b|"
 r"\b(?:clarif\w*|revised proclamation|revised order|exempt\w*)\b"
)
REACTION = rx(
 r"\b(?:unjustified|unjust|unfair|unacceptable|condemns?|condemned|criticiz\w*|criticis\w*|"
 r"slams?|slammed|denounces?|denounced|decries|protests? against|calls? .{0,40}(?:illegal|bad))\b"
)
RELIEF = rx(
 r"\b(?:suspends?|suspended|suspending|lifts?|lifted|waives?|waived|removes?|removed|cancels?|cancelled|canceled|"
 r"delays?|delayed|pauses?|paused|reduces?|reduced|lowers?|lowered|rolls? back|rolled back|scraps?|scrapped)\b"
 r".{0,55}\b(?:tariffs?|duties)\b|"
 r"\btariffs?\b.{0,25}\b(?:suspended|lifted|waived|removed|cancelled|canceled|delayed|paused|reduced)\b|"
 r"\btariff\s+(?:pause|truce)\b"
)
MARKET = (
 r"(?:u\.?s\.?\s+)?(?:wall street|wall st\.?|nasdaq(?:[- ]100)?|s&p(?: 500)?|dow(?: jones)?|"
 r"stocks|stock market|stock futures|futures|equities|markets|stock indices)"
)
MARKET_START = rx(r"^" + MARKET + r"(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s*&\s*)" + MARKET + r")*\b")
PERIOD = rx(
 r"\b(?:end(?:s|ed)?|clos(?:e|es|ed)|finish(?:es|ed)?|wrap(?:s|ped)?(?: up)?|bids? farewell to)\s+"
 r"(?:(?:a|an|the|its|their|tumultuous|volatile|turbulent|difficult|rough|strong|weak|record|historic|"
 r"final|last|trading|shortened|first|second|third|fourth|half)\s+)*"
 r"(?:year|week|month|quarter|20\d\d|january|february|march|april|may|june|july|august|september|"
 r"october|november|december)\b|"
 r"\b(?:annual(?:ly)?|full[- ]year|year[- ]end|year[- ]to[- ]date|ytd|yearly|"
 r"(?:in|over|during|for|across)\s+(?:the\s+)?(?:(?:past|last|previous)\s+)?(?:one|a|12|twelve|\d+)?\s*"
 r"(?:year|years|months|quarter)|this year|last year|past year|past 12 months|"
 r"from (?:its |their |an? )?(?:all[- ]time|record|historic) highs?|year in review)\b"
)
DOWN = rx(r"\b(?:fall\w*|fell|drop\w*|slid\w*|slip\w*|sink\w*|sank|plung\w*|tumbl\w*|declin\w*|lower|"
          r"down|los(?:e|es|ing)|loss(?:es)?|sell[- ]?off|slump\w*|retreat\w*)\b")
UP = rx(r"\b(?:ris(?:e|es|en|ing)|rose|gain\w*|jump\w*|rall(?:y|ies|ied|ying)|rebound\w*|"
        r"higher|surg\w*|soar\w*|climb\w*|advanc\w*|up)\b")
NEW_EVENT = rx(
 r"\b(?:earnings|quarterly results|reports? (?:revenue|profit)|beats|misses|guidance|acquir\w*|acquisition|"
 r"merger|bankrupt\w*|resigns?|steps down|launches)\b|"
 r"\b(?:fed|fomc|federal reserve)\s+(?:cuts?|raises?|holds?|hikes?|announces?)\b|"
 r"\b(?:imposes?|imposed|announces?|threatens?)\b.{0,40}\btariffs?\b|"
 r"\b(?:cpi|payrolls|nonfarm)\b|\bactual\s*[:=]"
)
COMPANIES = {
 "nvidia": r"nvidia|nvda", "apple": r"apple|aapl", "microsoft": r"microsoft|msft",
 "alphabet": r"alphabet|google", "amazon": r"amazon|amzn", "meta": r"meta",
 "tesla": r"tesla", "broadcom": r"broadcom", "tsmc": r"tsmc|taiwan semiconductor",
 "amd": r"amd", "micron": r"micron", "anthropic": r"anthropic",
}

def clean(t):
    return re.sub(PREFIX, "", str(t or "").replace("’", "'").replace("‘", "'").strip(), flags=re.I)

def movement(t):
    t = clean(t).lower()
    first = re.split(r";|\s+(?:as|after|amid|before|ahead|because|despite|while)\s+", t, maxsplit=1)[0]
    if re.search(r"\b(?:on a low note|in the red|weakest (?:annual |yearly )?(?:gains?|growth|returns?|performance)|"
                 r"smallest (?:annual |yearly )?(?:gains?|growth)|losing streak|losing year)\b", first):
        return "down"
    if re.search(r"\b(?:on a high note|in the green)\b", first):
        return "up"
    d, u = DOWN.search(first), UP.search(first)
    if d and u:
        return "down" if d.start() < u.start() else "up"
    if d:
        return "down"
    if u:
        return "up"
    return ""

def target_rate(t):
    t = clean(t).lower().replace("percent", "%")
    for p in (
        r"\bto\s+(\d+(?:\.\d+)?)\s*%",
        r"\b(\d+(?:\.\d+)?)\s*%\s+(?:(?:ad valorem|new|import|additional|us|u\.s\.)\s+)*(?:tariffs?|duties)",
        r"\btariffs?\s+(?:(?:of|at)\s+)?(\d+(?:\.\d+)?)\s*%",
    ):
        m = re.search(p, t)
        if m:
            return float(m.group(1))
    return None

def tariff(t):
    import news_events as ne
    t = clean(t)
    if not TARIFF.search(t):
        return None
    if MARKET_START.match(t) or re.match(r"^(?:oil|crude)\b", t, re.I):
        return None
    c = re.sub(r"\bcanada[- ]us[- ]mexico\b|\busmca\b|\bcusma\b", " ", t, flags=re.I)
    countries = {k for k, p in COUNTRIES.items() if re.search(r"\b(?:" + p + r")\b", c, re.I)}
    products = {k for k, p in PRODUCTS.items() if re.search(r"\b(?:" + p + r")\b", t, re.I)}
    if not countries:
        return None
    clarification = bool(CLARIFICATION.search(t))
    reaction = bool(REACTION.search(t))
    if ne.REQUEST.search(t):
        return None
    if re.search(r"\b(?:court|judge|supreme court|lawsuit|sues?|ruled|ruling|blocked)\b", t, re.I):
        return None
    if ne.END_RELIEF.search(t):
        kind = "impose"
    elif clarification:
        kind = "impose"
    elif RELIEF.search(t) and not ne.RELIEF_NEG.search(t):
        kind = "relief"
    else:
        kind = "impose"
    if re.search(r"\bretaliat\w*\b", t, re.I):
        actor = "retaliation"
    else:
        actor = "us"
        for k, p in COUNTRIES.items():
            if re.match(r"^(?:" + p + r")(?:'s)?\s+(?:(?:government|officials?)\s+)?"
                        r"(?:imposes?|imposed|slaps?|slapped|announces?|announced|raises?|raised|to impose|"
                        r"will impose|suspends?|lifts?|plans?)\b", t, re.I):
                actor = k
    stage = "proposal" if ne.SPECULATIVE.search(t) and not clarification and not reaction else "actual"
    return {"type": "tariff", "countries": countries, "products": products, "kind": kind,
            "actor": actor, "stage": stage, "rate": target_rate(t),
            "clarification": clarification, "reaction": reaction}

def info(t):
    t = clean(t)
    if not t:
        return None
    tr = tariff(t)
    if tr:
        return tr
    if TARIFF.search(t) or NEW_EVENT.search(t):
        return None

    stripped = re.sub(r"^stock market today\s*[,:\-]?\s*(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2})?\s*[:\-–]?\s*",
                      "", t, flags=re.I)
    foreign = re.match(
        r"^(?:canadian?|india\w*|japan\w*|korea\w*|australia\w*|brazil\w*|mexico|mexican|britain|british|"
        r"european|europe|asian|asia|china|chinese|hong kong|ftse|nikkei|kospi|tsx|dax|stoxxx?)\b", stripped, re.I)
    if MARKET_START.match(stripped) and not foreign:
        move = movement(stripped)
        period = bool(PERIOD.search(stripped))
        # Ogólne podsumowania zakończonej sesji dotyczące ropy, wojny lub serii spadków.
        generic = bool(re.search(
            r"\b(?:stocks slide|stocks fall|stocks drop|stocks rise|stocks rally|stocks end|"
            r"stocks close|wall street ends|wall street closes|losing streak|winning streak)\b", stripped, re.I))
        if move and (period or generic or re.search(r"\b(?:oil|crude|war fears|war worries)\b", stripped, re.I)):
            if not re.search(r"\bfutures\b|\bpre[- ]?market\b|\bcould\b|\bmay\b|\?", stripped, re.I):
                return {"type": "market", "move": move, "period": period}
        return None

    # Podsumowanie wyników spółki: spółka musi być podmiotem początku nagłówka.
    found = []
    for k, p in COMPANIES.items():
        m = re.match(r"^(?:(?:the\s+)?(?:shares|stock)\s+(?:of|in)\s+)?(?:" + p + r")\b", stripped, re.I)
        if m:
            found.append((m.start(), k))
    if found and PERIOD.search(stripped):
        move = movement(stripped)
        if move and not re.search(r"\?", stripped):
            k = sorted(found)[0][1]
            return {"type": "company", "company": k, "move": move}

    m = rx(r"\b(one|two|three|four|five|six|\d+)\s+(?:(?:more|further|additional)\s+)?"
           r"(?:(?:fed(?:eral reserve)?|interest|us)\s+)*rate\s+(hikes?|cuts?)\b").search(t)
    if m and re.search(r"\b(?:fed|fomc|federal reserve)\b", t, re.I) and re.search(
            r"\b(?:expects?|expected|sees?|forecasts?|predicts?|anticipates?|prices? in|pricing in|bets?)\b", t, re.I):
        nums = {"one":"1","two":"2","three":"3","four":"4","five":"5","six":"6"}
        count = nums.get(m.group(1).lower(), m.group(1).lower())
        direction = "hike" if m.group(2).lower().startswith("hike") else "cut"
        return {"type": "fed", "count": count, "direction": direction}
    return None

def completed_session(dt):
    """Sesja USA zakończona przed publikacją; None w trakcie sesji kasowej."""
    ny = dt.astimezone(NY)
    if ny.weekday() < 5 and (ny.hour, ny.minute) >= (9, 30) and ny.hour < 16:
        return None
    d = ny.date()
    if ny.hour < 16:
        d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d

def compatible(a, b, ta, tb):
    if not a or not b or a["type"] != b["type"] or ta is None or tb is None:
        return False
    hours = abs((ta - tb).total_seconds()) / 3600
    typ = a["type"]
    if typ == "tariff":
        if hours > 36:
            return False
        if a["kind"] != b["kind"] or a["actor"] != b["actor"] or a["stage"] != b["stage"]:
            return False
        if not (a["countries"] & b["countries"]):
            return False
        pa, pb = a["products"], b["products"]
        if pa and pb and pa.isdisjoint(pb):
            return False
        if (a["rate"] is not None and b["rate"] is not None and a["rate"] != b["rate"]
                and not a["clarification"] and not b["clarification"]):
            return False
        return True
    if typ == "market":
        if hours > 72 or a["move"] != b["move"]:
            return False
        sa, sb = completed_session(ta), completed_session(tb)
        if sa is not None and sa == sb:
            return True
        # Roczne podsumowania są publikowane także podczas kolejnych dni wolnych.
        return bool(a["period"] and b["period"] and hours <= 36)
    if typ == "company":
        return hours <= 72 and a["company"] == b["company"] and a["move"] == b["move"]
    if typ == "fed":
        return hours <= 24 and a["count"] == b["count"] and a["direction"] == b["direction"]
    return False

def same(a, b):
    import news_events as ne
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    if any(ne.special(n) or n.get("macro_actual") for n in (a, b)):
        return False
    return compatible(info(ne.title(a)), info(ne.title(b)), ne._time(a), ne._time(b))

def dedupe(items):
    import copy
    import news_events as ne
    items = list(items or [])
    records = {}
    for i, n in enumerate(items):
        if isinstance(n, dict) and not ne.special(n) and not n.get("macro_actual"):
            k = info(ne.title(n))
            if k and ne._time(n) is not None:
                records[i] = k

    def priority(i):
        n = items[i]
        k = records[i]
        tm = ne._time(n)
        t = clean(ne.title(n))
        if k["type"] == "tariff":
            primary = not k["clarification"] and not k["reaction"]
            official = bool(re.match(r"^(?:the )?(?:white house|us|u\.s\.|trump|united states)\b", t, re.I))
            return (int(primary), int(k["rate"] is not None), int(official), -tm.timestamp())
        if k["type"] == "company":
            # Preferuj podsumowanie całego okresu, a nie pojedynczy dystans od szczytu.
            annual = bool(re.search(r"\b(?:20\d\d|year|annual)\b", t, re.I))
            probe = bool(re.search(r"\b(?:probe|investigation|antitrust)\b", t, re.I))
            return (int(probe), int(annual), int(n.get("impact") or 0), -tm.timestamp())
        if k["type"] == "market":
            return (int(k["period"]), int(n.get("impact") or 0), -tm.timestamp())
        return (int(n.get("impact") or 0), -tm.timestamp())

    groups = []
    for i in sorted(records, key=priority, reverse=True):
        for g in groups:
            j = g[0]
            if all(compatible(records[i], records[x], ne._time(items[i]), ne._time(items[x]))
                   for x in [j]):
                g.append(i)
                break
        else:
            groups.append([i])

    remove = set()
    for g in groups:
        best = g[0]
        if records[best]["type"] == "tariff":
            details = list(items[best].get("related_details") or [])
            for i in sorted(g[1:], key=lambda x: ne._time(items[x])):
                n = items[i]
                k = records[i]
                for old in n.get("related_details") or []:
                    if old not in details:
                        details.append(old)
                if k["clarification"]:
                    original = ne.title(n)
                    translated = str(n.get("title_pl") or "").strip()
                    detail = {"title_original": original, "title_pl": translated}
                    existing = next((d for d in details if d.get("title_original") == original), None)
                    if existing is None:
                        details.append(detail)
                    elif translated and not existing.get("title_pl"):
                        existing["title_pl"] = translated
            if details:
                items[best] = dict(items[best])
                items[best]["related_details"] = copy.deepcopy(details[:3])
                restore_details(items[best])
        for i in g[1:]:
            remove.add(i)
            ne._remember(items[i])
    return [n for i, n in enumerate(items) if i not in remove]

def restore_details(n):
    if not isinstance(n, dict) or not n.get("related_details"):
        return n
    import news_events as ne
    summary = str(n.get("summary_pl") or "")
    marker = " Wyjaśnienia:"
    base = summary.split(marker, 1)[0].rstrip()
    fragments = []
    for d in n.get("related_details") or []:
        if not isinstance(d, dict):
            continue
        original = str(d.get("title_original") or "")
        text = str(d.get("title_pl") or "").strip()
        if not text or text == original:
            if re.search(r"\bonly\s+apply\b|\bapplies\s+only\b", original, re.I) and re.search(
                    r"non[- ]us content", original, re.I):
                text = "Cło obejmie wyłącznie wartość komponentów pochodzących spoza USA."
            elif re.search(r"remov\w*\s+(?:the )?references?\s+to", original, re.I):
                rate = target_rate(original)
                text = ("Zmieniony dokument nie zawiera wzmianki o "
                        + (f"{rate:g}-procentowym cle." if rate is not None else "wcześniej podanych cłach."))
            else:
                continue
        text = ne.fix_known_polish(original, text)
        if text and text[-1] not in ".!?":
            text += "."
        if text not in fragments:
            fragments.append(text)
    if fragments:
        n["summary_pl"] = (base + marker + " " + " ".join(fragments)).strip()
    return n

CAP_BRANDS = re.compile(r"^(?:iPhone|iPad|iOS|eBay|iMac|macOS|mRNA)\b")

def polish(original, text, *, headline=False):
    if not isinstance(text, str) or not text:
        return text
    o = str(original or "")
    s = text
    if re.search(r"\btraders?\b", o, re.I):
        forms = {
            "tracerzy": "traderzy", "tracerów": "traderów", "tracerom": "traderom",
            "tracerami": "traderami", "tracerach": "tracerach".replace("tracer", "trader"),
            "tracery": "tradery", "traderzy": "traderzy", "trejderzy": "traderzy",
        }
        def replace(m):
            w = m.group(0)
            out = forms[w.lower()]
            return out[:1].upper() + out[1:] if w[:1].isupper() else out
        s = re.sub(r"\b(?:" + "|".join(forms) + r")\b", replace, s, flags=re.I)
    if re.search(r"\btariffs?\b", o, re.I):
        for a, b in [
            (r"\bśrodki taryfowe\b", "cła"), (r"\bśrodków taryfowych\b", "ceł"),
            (r"\btaryfa będzie miała zastosowanie\b", "cło będzie miało zastosowanie"),
            (r"\bpodniesienie taryf\b", "podniesienie ceł"),
            (r"\btaryfy importowe\b", "cła importowe"),
            (r"\btaryf importowych\b", "ceł importowych"),
            (r"\bwartość treści spoza USA\b", "wartość komponentów spoza USA"),
            (r"\bwartości treści spoza USA\b", "wartości komponentów spoza USA"),
            (r"\bpakt Kanada[-–]USA[-–]Meksyk\b", "umowa między Kanadą, USA i Meksykiem"),
            (r"\bpaktu Kanada[-–]USA[-–]Meksyk\b", "umowy między Kanadą, USA i Meksykiem"),
        ]:
            def sub(m, b=b):
                return b[:1].upper() + b[1:] if m.group(0)[:1].isupper() else b
            s = re.sub(a, sub, s, flags=re.I)
    if re.search(r"\ball[- ]time highs?\b", o, re.I) and re.search(
            r"\b(?:drops?|dropped|falls?|fell|down|declin\w*)\b", o, re.I):
        s = re.sub(r"\b(?:spadają|spada|spadły|spadła|spadł) o (\d+(?:[,.]\d+)?%?) z (?:najwyższego poziomu w historii|historycznego maksimum|wszech czasów)\b",
                   r"są o \1 poniżej historycznego maksimum", s)
    if headline:
        s = s.strip()
        m = re.match(r"^([„“\"'«(\[]*)([a-ząćęłńóśźż])", s)
        if m and not CAP_BRANDS.match(s[len(m.group(1)):]):
            idx = len(m.group(1))
            s = s[:idx] + s[idx].upper() + s[idx + 1:]
    return s
