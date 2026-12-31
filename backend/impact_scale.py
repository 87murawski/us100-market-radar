"""Skala wpływu wiadomości na US100 od 1 do 5 (kalibracja na 128 największych dniach ^NDX 2020-2026).

5 - zaskoczenie decyzją Fed / szok na konferencji, duże zaskoczenie CPI/PCE, szok celny lub zawieszenie ceł,
    wybuch wojny lub poważny atak, szok wyborczy uderzający w AI/technologię
4 - wyniki Nvidii i megaspółek, nagłe nagłówki o AI, ograniczenia eksportu chipów, mocne zaskoczenie NFP,
    skok rentowności obligacji, zawieszenie broni / porozumienie pokojowe
3 - inne wyniki spółek, PPI, protokół Fed, geopolityka bez eskalacji
2 - Chicago PMI, ISM, komentarze i wystąpienia urzędników, zapowiedzi i opisy rynku
1 - powtórzenia i drobne odczyty (np. zapasy ropy, Cushing), chyba że skrajne zaskoczenie

Modyfikatory: wyższa ocena makro tylko przy zaskoczeniu (odczyt vs prognoza); -1 gdy wiadomość jest spóźniona
(starsza niż 15 min w chwili publikacji); -1 i najwyżej 3 dla niepotwierdzonego agregatora.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

import news_filter as nf

LABELS = {1: "minimalny", 2: "niski", 3: "średni", 4: "wysoki", 5: "bardzo wysoki"}
DELAY_MIN = 15

MEGA = r"(nvidia|nvda|apple|aapl|microsoft|msft|alphabet|google|amazon|amzn|meta\b|tesla|tsla)"
AI_NAMES = r"(openai|anthropic|claude|grok|\bai\b|artificial intelligence|chatgpt|gemini|deepseek|spacex|semiconductor|chips?\b)"

PREVIEW = re.compile(
    r"ahead of|await|before (the )?(fed|fomc|cpi|jobs|payroll)|look(s|ing)? (ahead|to)|eyes on|on tap|preview|"
    r"\bloom|set to be released|due (today|wednesday|thursday|this week)|what to (expect|watch)|brace|in focus|"
    r"focus on|will be released|to be released|expected to|could (give|show|reveal|hurt)|may reveal|among key data|"
    r"key data due|in run-up|run-up to", re.I)
MARKET_COLOUR = re.compile(
    r"stock market today|markets wrap|wall street|stocks? (drift|churn|inch|tick|edge|open|rise|fall|slip)|"
    r"futures (rise|fall|edge|steady|subdued|muted|inch|tick|little changed)|s&p 500 and nasdaq|dow jones futures|"
    r"nasdaq (eyes|futures)|snapshot|follow live|stocks drift|equit(y|ies) futures", re.I)
OPINION = re.compile(r"\bsays\b|\bsaid\b|warns|according to|analyst|strategist|goldman|jpmorgan|yardeni|krugman|"
                     r"musk|ceo|economist", re.I)

OIL_DETAIL = re.compile(r"cushing|distillate|gasoline|natural gas storage|\bapi\b.{0,20}(stock|inventor)|heating oil", re.I)
OIL_HEADLINE = re.compile(r"crude (oil )?inventor|eia crude|crude stocks|crude oil stocks", re.I)
OIL_SETTLE = re.compile(r"crude futures settle|brent crude|wti crude", re.I)

CHICAGO_ISM = re.compile(r"chicago pmi|\bism\b|pmi\b|consumer confidence|consumer sentiment|michigan|jolts|"
                         r"dallas fed|philly fed|empire state|richmond fed|kansas city fed", re.I)
CPI_PCE = re.compile(r"\bcpi\b|\bpce\b|consumer price|inflation (rate|data|report)", re.I)
PPI = re.compile(r"\bppi\b|producer price", re.I)
NFP = re.compile(r"nonfarm|non-farm|\bnfp\b|payrolls", re.I)
FED_MINUTES = re.compile(
    r"(fomc|fed|federal reserve)(?:\s+(?:january|february|march|april|may|june|july|august|september|october|november|december|"
    r"meeting|policy|latest|its|releases?|released|publishes|published)){0,3}\s+minutes|"
    r"minutes (of|from) the (fomc|fed)", re.I)
FED_DECISION = re.compile(r"(fed|fomc|federal reserve|powell)\b.{0,60}(cuts?|raises?|hikes?|holds?|leaves?)\b.{0,30}rates?|"
                          r"rate (cut|hike|decision)|fomc (statement|decision)|emergency (rate )?cut|basis points", re.I)
FED_PRESSER = re.compile(r"(powell|fed chair|warsh)\b.{0,40}(press conference|speaks|remarks)", re.I)
FED_SPEECH = re.compile(r"(fed|fomc|powell|warsh|jefferson|williams|waller|bowman|barr|kashkari|goolsbee|daly|logan|"
                        r"musalem|collins|hammack|bostic|schmid)\b.{0,50}\b(says|said|speech|speaks|remarks|warns|"
                        r"signals|sees|expects|testimony|tells)\b", re.I)

TARIFF_SHOCK = re.compile(r"tariff (pause|truce|delay|relief)|pause[sd]? .{0,20}tariffs|suspends? .{0,20}tariffs|"
                          r"(impose|imposes|imposed|announces|slaps|hits) .{0,30}tariffs|new tariffs|tariff shock|"
                          r"retaliat\w* .{0,20}tariffs|trade war (escalat|intensif)|raises? tariffs", re.I)
TARIFF_ANY = re.compile(r"tariffs?", re.I)
EXPORT_CURBS = re.compile(r"export (curbs|controls|restrictions|bans?)|chip (curbs|export)|restrict\w* .{0,30}(chip|nvidia)|"
                          r"chip ban|ban .{0,20}(chip|nvidia)|chip bill|curb .{0,20}chip", re.I)
WAR_MAJOR = re.compile(r"invasion|invades|declares war|outbreak of war|nuclear (strike|attack)|"
                       r"(launches|conducted|carries out|carried out) .{0,30}(strikes?|attack|military)|"
                       r"military strikes?|\bstrikes? on\b|\bhits cuba|\bhits iran|airstrikes?|missile (attack|strike)|"
                       r"attacks? .{0,20}(iran|israel|cuba|taiwan)", re.I)
WAR_WORDS = re.compile(r"\bstrikes?\b|\bwar\b|military|attack|missile|drone|troops", re.I)
GEO_PLACE = re.compile(r"cuba|iran|israel|russia|ukraine|china|taiwan|venezuela|north korea|gaza|houthi|middle east|putin", re.I)
PEACE = re.compile(r"ceasefire|cease-fire|peace (deal|agreement)|truce|peace deal", re.I)
PEACE_WEAK = re.compile(r"not a .{0,20}ceasefire|reject|denies|deny|no ceasefire|ruled out|talks|negotiat|hopes?|wants?|would|could", re.I)
ELECTION_SHOCK = re.compile(r"election", re.I)
EARNINGS = re.compile(r"earnings|results|quarterly|q[1-4] (revenue|profit)|beats estimates|misses estimates|guidance", re.I)
YIELD_SPIKE = re.compile(r"(yields?|treasury)\b.{0,40}(spike|soar|surge|jump|shoot|highest since|hit .{0,10}high)|"
                         r"(spike|soar|surge|jump) .{0,20}yields", re.I)
SUDDEN_AI = re.compile(r"cut(s|ting)? .{0,30}off|cuts? access|covert|secret|breach|hack|ban(s|ned)?|probe|lawsuit|"
                       r"antitrust|halts?|suspend", re.I)
OFFICIAL_COMMENT = re.compile(r"^(trump|president|white house|rubio|bessent|lutnick|musk|[A-Z][a-z]+'s [A-Z])|"
                              r"\b(trump|rubio|bessent|lutnick|powell)\s*:", re.I)


def _text(n: dict) -> str:
    return str(n.get("title_original") or n.get("title") or n.get("title_pl") or "")


def _macro(n: dict, title: str):
    if isinstance(n.get("macro_actual"), dict) and n["macro_actual"]:
        return n["macro_actual"]
    try:
        return nf.parse_macro_actual(title)
    except Exception:
        return None


def base_score(n: dict) -> tuple[int, str]:
    """Ocena typu wiadomości przed modyfikatorami. Zwraca (ocena, powód)."""
    title = _text(n)
    t = title.lower().replace("’", "'")
    ma = _macro(n, title)

    if n.get("synthetic"):
        if str(n.get("id") or "").startswith("cal_rem_"):
            # przypomnienie: ocena typu nadchodzącej publikacji
            s, why = base_score({"title_original": str(n.get("title_pl") or "")})
            return max(2, min(s, 4)) if s >= 3 else 2, "przypomnienie makro"
        return int(n.get("impact") or 3), "alert rynkowy"

    if not n.get("synthetic"):
        from news_consistency import is_promotional
        if is_promotional(title):
            return 1, "reklama produktu inwestycyjnego"

    if ma:
        label = str(ma.get("label_pl") or "") + " " + t
        diff = ma.get("diff")
        surprise = diff is not None and abs(float(diff)) > 1e-9
        big = bool(ma.get("big_surprise"))
        if OIL_DETAIL.search(t) or nf.is_minor_macro(title):
            return 1, "drobny odczyt"
        if OIL_HEADLINE.search(t) or ma.get("secondary"):
            if int(n.get("impact") or 0) >= 4 and ma.get("extreme_surprise"):
                return 3, "skrajne zaskoczenie zapasami ropy przy ruchu ropy"
            return 1, "zapasy ropy (czynnik pośredni)"
        if CPI_PCE.search(label):
            if big:
                return 5, "duże zaskoczenie CPI/PCE"
            return (4 if surprise else 3), "CPI/PCE"
        if NFP.search(label):
            return (4 if big else 3), "NFP"
        if PPI.search(label):
            return 3, "PPI"
        if re.search(r"chicago pmi|\bism\b", label):
            return 2, "Chicago PMI / ISM"
        if CHICAGO_ISM.search(label):
            return 2, "wskaźnik koniunktury"
        return (3 if big else 2), "inny odczyt makro"

    import news_shipping
    if news_shipping.incident(title) and not n.get("macro_actual"):
        import news_events
        if not news_events.BROAD.search(title):
            return 4, "zagrożenie dla szlaku dostaw energii"

    if OIL_DETAIL.search(t) or OIL_HEADLINE.search(t) or OIL_SETTLE.search(t) or nf.is_minor_macro(title):
        return 1, "ropa / drobny odczyt"

    preview = bool(PREVIEW.search(t))
    if FED_MINUTES.search(t):
        if preview or MARKET_COLOUR.search(t):
            return 2, "zapowiedź protokołu Fed"
        return 3, "protokół Fed"
    if FED_DECISION.search(t) and not preview and not re.search(r"seeks?|calls?|urges?|wants?|demands?", t):
        surprise = bool(re.search(r"surprise|unexpected|emergency|shock|larger than expected|bigger than expected|"
                                  r"50 basis|75 basis|100 basis", t))
        return (5 if surprise else 4), "decyzja Fed"
    if CPI_PCE.search(t) and not preview:
        if re.search(r"hotter|cooler|surprise|unexpected|well above|well below|shock", t):
            return 5, "zaskoczenie inflacją"
        return 3, "inflacja"
    if NFP.search(t) and not preview:
        return (4 if re.search(r"surprise|unexpected|blowout|far (above|below)|much (stronger|weaker)", t) else 3), "rynek pracy"
    if PPI.search(t) and not preview:
        return 3, "PPI"
    if CHICAGO_ISM.search(t) and not preview:
        return 2, "Chicago PMI / ISM"

    if TARIFF_SHOCK.search(t) and not re.search(r"could|may|might|threat", t):
        return 5, "szok celny / zawieszenie ceł"
    if EXPORT_CURBS.search(t) and not re.search(r"despite|seeks", t):
        return 4, "ograniczenia eksportu chipów"
    if TARIFF_ANY.search(t):
        return 3, "cła"

    if PEACE.search(t):
        if PEACE_WEAK.search(t) or OFFICIAL_COMMENT.search(title):
            return 3, "geopolityka bez eskalacji"
        return 4, "zawieszenie broni / porozumienie pokojowe"
    if WAR_MAJOR.search(t) and (GEO_PLACE.search(t) or "conducted strikes" in t):
        if MARKET_COLOUR.search(t) and not re.search(r"hits|strike", t):
            return 3, "geopolityka"
        if re.search(r"raise stakes|motive|misleading|reaction|respond|condemn|ministry|says|said", t):
            return 3, "geopolityka bez nowej eskalacji"
        return 5, "poważny atak wojskowy"
    if WAR_WORDS.search(t) and GEO_PLACE.search(t):
        return 3, "geopolityka bez eskalacji"

    if ELECTION_SHOCK.search(t) and re.search(AI_NAMES + "|" + MEGA, t) and re.search(r"shock|upset|surprise|wins|victory", t):
        return 5, "szok wyborczy"

    if EARNINGS.search(t):
        if re.search(MEGA, t):
            return 4, "wyniki megaspółki"
        return 3, "wyniki spółki"

    if YIELD_SPIKE.search(t):
        return 4, "skok rentowności"

    if MARKET_COLOUR.search(t):
        return 2, "opis rynku"
    if SUDDEN_AI.search(t) and re.search(AI_NAMES + "|" + MEGA, t):
        return 4, "nagły nagłówek o AI"

    if preview:
        return 2, "zapowiedź"
    if FED_SPEECH.search(t) or FED_PRESSER.search(t):
        return 2, "wystąpienie przedstawiciela Fed"
    if OPINION.search(t):
        return 2, "komentarz"
    if OFFICIAL_COMMENT.search(title) and ":" in title:
        return 2, "wypowiedź urzędnika"
    if MARKET_COLOUR.search(t):
        return 2, "opis rynku"
    if re.search(AI_NAMES + "|" + MEGA, t):
        return 3, "megaspółka / AI"
    old = int(n.get("impact") or 3)
    return max(1, min(old, 3)), "pozostałe"


def _dt(v):
    if isinstance(v, datetime):
        return v
    if not v or not isinstance(v, str):
        return None
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None


def score_item(n: dict, late: bool = False) -> dict:
    """Zwraca {wplyw, wplyw_pl, wplyw_powod} dla pozycji."""
    s, why = base_score(n)
    notes = []
    if late and not n.get("synthetic"):
        s -= 1
        notes.append("spóźniona")
    agg = False
    try:
        agg = nf.is_aggregator(n) and not n.get("corroborated_by")
    except Exception:
        agg = False
    if agg and not n.get("synthetic"):
        s -= 1
        s = min(s, 3)
        notes.append("agregator")
    s = max(1, min(5, int(s)))
    reason = why + (" (" + ", ".join(notes) + ")" if notes else "")
    return {"wplyw": s, "wplyw_pl": LABELS[s], "wplyw_powod": reason}


def _late(n: dict, now: datetime | None) -> bool:
    """Spóźniona = po raz pierwszy opublikowana w radarze ponad 15 min po publikacji źródła.
    Decyzja zapada raz (pierwsza_publikacja) i jest przenoszona w kolejnych uruchomieniach."""
    if n.get("synthetic") or now is None or any(n.get(f) for f in ("backfilled", "backfill", "_backfill")):
        return bool(n.get("wplyw_spozniona"))
    if "pierwsza_publikacja" not in n:
        n["pierwsza_publikacja"] = now.isoformat(timespec="minutes")
        pub = _dt(n.get("_published")) or _dt(n.get("published_at"))
        late = False
        if pub is not None and pub.tzinfo is not None and now.tzinfo is not None:
            late = (now - pub) > timedelta(minutes=DELAY_MIN)
        n["wplyw_spozniona"] = bool(late)
    return bool(n.get("wplyw_spozniona"))


KNOWN_BEFORE_SCALE = "2026-12-30T19:00"
KNOWN_IDS: set = set()


def carry_first_publication(items: list, previous: list) -> None:
    """Przenosi zapisaną chwilę pierwszej publikacji z poprzedniego radar.json / historii."""
    known = {}
    for p in previous or []:
        if isinstance(p, dict) and p.get("id") and "pierwsza_publikacja" in p:
            known[p["id"]] = p
    for p0 in previous or []:
        if isinstance(p0, dict) and p0.get("id"):
            KNOWN_IDS.add(p0["id"])
    for n in items or []:
        if not isinstance(n, dict) or "pierwsza_publikacja" in n:
            continue
        p = known.get(n.get("id"))
        if p is None and n.get("id") in KNOWN_IDS:
            # pozycja była już publikowana przed wdrożeniem skali: nie oznaczaj jej jako spóźnionej
            n["pierwsza_publikacja"] = KNOWN_BEFORE_SCALE
            n["wplyw_spozniona"] = False
            continue
        if p is not None:
            n["pierwsza_publikacja"] = p["pierwsza_publikacja"]
            n["wplyw_spozniona"] = bool(p.get("wplyw_spozniona"))


def apply(items: list, now: datetime | None = None) -> None:
    for n in items or []:
        if not isinstance(n, dict):
            continue
        late = _late(n, now)
        r = score_item(n, late=late)
        n["impact"] = r["wplyw"]
        n["wplyw"] = r["wplyw"]
        n["wplyw_pl"] = r["wplyw_pl"]
        n["wplyw_powod"] = r["wplyw_powod"]
        if r["wplyw"] >= 4:
            n["category"] = "WAŻNE"
        elif n.get("category") == "WAŻNE":
            n["category"] = "MAKRO" if n.get("macro_actual") else "RYNEK"
