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


def _base_score(n: dict) -> tuple[int, str]:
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


# Nagłówki opisujące skutki lub kontekst nie dziedziczą znaczenia głównego wydarzenia.
PREFIX_NEWS = re.compile(r"^(?:(?:financialjuice|reuters|bloomberg|ap|breaking|update|live)\s*:\s*)+", re.I)
CONTEXT = re.compile(
    r"\b(?:after|following|amid|amongst|in (?:the )?(?:wake|aftermath) of|as a result of|"
    r"in response to|because of|due to|on the back of|as|since|before|ahead of|"
    r"on (?:reports?|news)|over)\b", re.I)
EXPLAINER = re.compile(
    r"^(?:factbox|explainer|timeline|analysis|opinion|recap|what we know|how to)\b|"
    r"\b(?:what we know|what to know|what you need to know|takeaways|year in review)\b|\?\s*$", re.I)
DISRUPTION = re.compile(
    r"\b(?:airlines?|airports?|carriers?|cruise lines?|railways?|rail operators?|ferry operators?)\b"
    r".{0,55}\b(?:suspend\w*|cancel\w*|divert\w*|halt\w*|ground\w*|rerout\w*|resum\w*|cut\w*)\b|"
    r"\b(?:flights?|airspace|airports?)\b.{0,45}\b(?:suspend\w*|cancel\w*|divert\w*|closed|closes|grounded|rerout\w*)\b|"
    r"\b(?:schools?|universities|museums?|restaurants?|tourist\w*|travel\w*|evacuat\w*|shelters?)\b"
    r".{0,55}\b(?:clos\w*|evacuat\w*|cancel\w*|suspend\w*|flee\w*|strand\w*|return\w*)\b|"
    r"\b(?:embass\w*|consulates?)\b.{0,45}\b(?:warn\w*|urg\w*|clos\w*|evacuat\w*|advis\w*)\b|"
    r"\b(?:urges?|urging|asks?|appeals?|petitions?|calls? on|condemns?|criticiz\w*|denounces?)\b|"
    r"\b(?:raises?|raise|hikes?|cuts?)\s+stakes\b|\braise stakes\b", re.I)
FORECAST = re.compile(
    r"\b(?:traders?|investors?|markets?|economists?|analysts?|wall street|futures|betting markets|"
    r"goldman\w*|morgan stanley|jpmorgan\w*|bank of america|citigroup|ubs|barclays)\b"
    r".{0,45}\b(?:expect\w*|forecast\w*|predict\w*|sees?|see|price\w*|pricing|bets?|betting|"
    r"anticipat\w*|count\w* on|look\w* for)\b|"
    r"\bodds\b|\bprobability\b|\bchances? of\b|"
    r"\b(?:fed|fomc|federal reserve)\b.{0,25}\bofficials?\b.{0,50}\b(?:see|sees|signal\w*|support\w*|"
    r"expect\w*|say|says|warn\w*|favor\w*|favour\w*|open to|call\w*)\b|"
    r"\b(?:fed|fomc|federal reserve|powell|warsh)\s+(?:signals?|sees|expects|hints?|may|might|could|likely)\b", re.I)
SPECULATION = re.compile(
    r"\b(?:consider\w*|weigh\w*|mull\w*|threaten\w*|potential\w*|possible|could|might)\b", re.I)
ACTOR = (
    r"(?:the\s+)?(?:u\.?s\.?(?:\s+(?:military|forces|government|president|administration))?|america|"
    r"american(?:\s+forces)?|trump|president\s+trump|white house|pentagon|washington|"
    r"iran(?:ian\s+forces)?|israel|russia|china|ukraine|north korea|biden)"
)
DIRECT_WAR = re.compile(
    r"^" + ACTOR + r"(?:'s)?\s+(?:(?:has|have|had|just|newly|now|again|military|forces)\s+)*"
    r"(?:launch\w*|conduct\w*|carr(?:y|ies|ied) out|begin\w*|began|start\w*|hit\w*|strike\w*|struck|"
    r"attack\w*|invad\w*|bomb\w*|declar\w*|bomb(?:s|ed)?|fires?|fired)\b.{0,100}"
    r"\b(?:strikes?|attacks?|airstrikes?|missiles?|iran|cuba|israel|ukraine|taiwan|war|china|russia|"
    r"venezuela|military)\b|"
    r"^" + ACTOR + r"\s+(?:(?:new|fresh|renewed|surprise|military|massive|major)\s+)*"
    r"(?:strikes?|attacks?|airstrikes?|invasion)\b|"
    r"^" + ACTOR + r"\s+(?:announces?|confirms?|says)\s+(?:(?:it|they|that|has|have|the|us|u\.s\.|new|fresh)\s+)*"
    r"(?:(?:launched|conducted|carried out)\s+)?(?:strikes?|attacks?|airstrikes?|invasion)\b|"
    r"^(?:u\.?s\.? )?general\s+\w+:.*\b(?:us|u\.s\.)\s+(?:conducted|launched)\s+strikes\b|"
    r"\b(?:nuclear (?:strike|attack)|outbreak of war)\b", re.I)
FED_ACTUAL = re.compile(
    r"^(?:the\s+)?(?:u\.?s\.?\s+)?(?:fed|fomc|federal reserve)(?:'s)?\s+"
    r"(?:(?:unexpectedly|surprisingly|unanimously|emergency|aggressively|again|has|announces?|decides? to)\s+)*"
    r"(?:surprises? (?:markets?|investors?|wall street)?\s*(?:with)?|delivers?|makes?|issues?|"
    r"cuts?|cut|raises?|raised|hikes?|hiked|holds?|held|keeps?|kept|leaves?|left|lowers?|lowered|"
    r"pauses?|announces? (?:an? )?(?:emergency )?(?:rate|interest))\b|"
    r"^(?:the\s+)?(?:fed|fomc|federal reserve)\s*:\s*(?:cuts?|raises?|hikes?|holds?|leaves?|keeps?)\b", re.I)
TARIFF_DECISION = re.compile(
    r"\b(?:trump|white house|u\.?s\.?|united states|washington|china|eu|european union)\b"
    r"[^;,:]{0,35}\b(?:imposes?|imposed|slaps?|slapped|hits?|announces?|announced|raises?|raised|"
    r"hikes?|hiked|increases?|increased|doubles?|doubled|suspends?|suspended|lifts?|lifted|"
    r"pauses?|paused|removes?|removed|to impose|to raise|to increase|to hike|will impose|will raise|"
    r"will increase|will suspend)\b[^;]{0,65}\b(?:tariffs?|duties)\b|"
    r"\b(?:trump|white house)\b[^;]{0,100}\b(?:increase|raise|impose|suspend|lift|double)\b"
    r"[^;]{0,70}\btariffs?\b|"
    r"\b(?:trump|white house)\s*:\s*(?:new\s+)?tariffs?\b[^;]{0,70}\b(?:will\s+)?"
    r"(?:increase|rise|be imposed|suspended|lifted)\b|"
    r"\b(?:trump|white house|u\.?s\.?)\s+(?:tariff\s+(?:pause|truce)|"
    r"(?:imposes?|announces?)\s+tariff)\b", re.I)
TARIFF_NOT_NEW = re.compile(
    r"\b(?:not|no|won't|will not|doesn't|does not|clarif\w*|revised|only appl\w*|applies only|"
    r"consider\w*|threat\w*|could|might|may|reportedly|likely|plans? to|urges?|unjustified|"
    r"criticiz\w*|condemns?)\b", re.I)
NARROW_TARIFF = re.compile(r"\b(?:copper|aluminium|aluminum|steel|lumber|solar|furniture|sugar|lobsters?|seafood)\b", re.I)
RECAP = re.compile(
    r"\b(?:ends?|ended|closes?|closed|finishes|finished|posts?|posted|logs?|logged)\b.{0,40}"
    r"\b(?:20\d\d|year|week|month|quarter)\b|"
    r"\b(?:in|throughout|during)\s+20\d\d\b|\b(?:annual|yearly|year-end|full-year)\b|"
    r"\bthe economic year\b|\bweek in review\b", re.I)
BROAD_MARKET = re.compile(
    r"^(?:the\s+)?(?:u\.?s\.?\s+)?(?:nasdaq(?:[- ]100)?|s&p(?: 500)?|dow(?: jones)?|"
    r"wall street|stocks|stock market|stock futures|us stocks)\b", re.I)


def _clean_news(title: str) -> str:
    return PREFIX_NEWS.sub("", title.lower().replace("’", "'").replace("‘", "'").strip())


def _direct_event(segment: str) -> bool:
    segment = segment.strip(" ,:-—–")
    segment = re.sub(r"^(?:president|president donald)\s+(?=trump)", "", segment)
    if SPECULATION.search(segment):
        return False
    if re.search(r"\b(?:urges?|urging|asks?|appeals?|petitions?|calls? on|condemns?|criticiz\w*|denounces?)\b", segment):
        return False
    if FED_ACTUAL.search(segment) and not FORECAST.search(segment):
        return True
    if DIRECT_WAR.search(segment):
        return True
    if TARIFF_DECISION.search(segment):
        # Tylko gdy decyzja celna jest podmiotem tej części nagłówka.
        m = TARIFF_DECISION.search(segment)
        if m and m.start() <= 12 and not TARIFF_NOT_NEW.search(segment):
            return True
    if re.search(r"^(?:" + MEGA + r")\b.{0,50}\b(?:beats?|miss(?:es)?|reports?|reported|posts?|"
                 r"raises? (?:guidance|forecast)|cuts? (?:guidance|forecast))\b", segment):
        return True
    if re.search(r"^(?:the\s+)?(?:u\.?s\.?|united states|trump|white house|biden|china|israel|iran|russia)"
                 r"\b.{0,35}\b(?:announces?|agrees?|signs?|imposes?|bans?|restrictions?|restricts?|"
                 r"tightens?|expands?)\b", segment):
        return True
    if re.match(r"^(?:u\.?s\.?\s+)?(?:cpi|pce|consumer prices|inflation|nonfarm payrolls|"
                r"payrolls)\b", segment):
        return True
    return False


def _segments(t: str):
    # "After X, Y ..." -> najpierw właściwa informacja Y.
    m = re.match(r"^(?:after|following|amid|in (?:the )?wake of)\s+[^,]+,\s*(.+)$", t)
    if m:
        t = m.group(1) + "; " + t[:m.start(1)].rstrip(", ")
    return [x.strip() for x in re.split(r";|\s+[—–]\s+|(?<=[a-z])\.\s+", t) if x.strip()]


def _head(segment: str) -> tuple[str, str]:
    for m in CONTEXT.finditer(segment):
        if m.start() == 0:
            continue
        head = segment[:m.start()].strip(" ,:-")
        if head:
            return head, segment[m.start():]
    return segment, ""


def _tariff_clarified(n: dict) -> bool:
    """Późniejsze wyjaśnienie dołączone do wiadomości wycofuje lub wyraźnie ogranicza cło."""
    title = _text(n)
    if not re.search(r"\b(?:tariffs?|duties)\b", title, re.I):
        return False
    for detail in n.get("related_details") or []:
        if not isinstance(detail, dict):
            continue
        text = str(detail.get("title_original") or "")
        if re.search(r"\b(?:tariffs?|duties)\b", text, re.I) and re.search(
            r"\b(?:remov\w*|delet\w*|drop\w*|omit\w*)\b.{0,40}\breferences?\b|"
            r"\b(?:revised|corrected|amended)\b.{0,100}\b(?:remov\w*|delet\w*|drop\w*|omit\w*)\b|"
            r"\b(?:only\s+apply|applies\s+only|apply\s+only|will\s+be\s+limited\s+to)\b|"
            r"\b(?:retract\w*|denies|denied|walks?\s+back|walked\s+back|no\s+(?:new\s+)?tariffs?)\b",
            text, re.I):
            return True
    return False


def _headline_score(n: dict) -> tuple[int, str]:
    original = _base_score(n)
    if n.get("synthetic"):
        return original
    title = _text(n)
    if _macro(n, title):
        return original
    t = _clean_news(title)
    score, why = original
    if why in ("reklama produktu inwestycyjnego", "drobny odczyt"):
        return original

    segments = _segments(t)
    heads = [_head(seg) for seg in segments] or [(t, "")]
    direct = [h for h, _ in heads if _direct_event(h)]

    if EXPLAINER.search(t):
        return min(score, 2), "wyjaśnienie lub podsumowanie wcześniejszego wydarzenia"

    # Prognozy i komentarze do polityki Fed nie są decyzją Fed.
    if why.startswith("decyzja Fed") or FED_DECISION.search(t):
        if FED_MINUTES.search(t) or re.search(r"\bminutes show\b", t):
            return min(score, 3), "protokół Fed"
        if not any(FED_ACTUAL.search(h) for h in direct):
            if FORECAST.search(t) or RECAP.search(t) or score >= 4:
                # Niezależny, znaczący ruch rentowności zachowuje własną ocenę.
                return min(score, 2), "oczekiwania lub komentarz dotyczący stóp"

    if direct:
        h = direct[0]
        if DIRECT_WAR.search(h) and not SPECULATION.search(h) and score < 5:
            own = _base_score(dict(n, title_original=h, title=h))
            if own[1] == "poważny atak wojskowy":
                return own
        if TARIFF_DECISION.search(h) and not TARIFF_NOT_NEW.search(h) and not FED_ACTUAL.search(h):
            if NARROW_TARIFF.search(h):
                return min(max(score, 3), 3), "cła na wąski sektor"
            return 5, "szok celny lub zawieszenie ceł"
        if why == "poważny atak wojskowy" or score < 4:
            own = _base_score(dict(n, title_original=h, title=h))
            if own[0] >= 4:
                return own
        return original

    if DISRUPTION.search(t) and score >= 3:
        if any(p.search(t) for p in (WAR_WORDS, TARIFF_ANY, FED_DECISION, CPI_PCE)):
            return 2, "skutek wydarzenia lub komentarz"

    if RECAP.search(t) and score >= 4:
        return 2, "podsumowanie wcześniejszych wydarzeń"

    contextual = [(h, tail) for h, tail in heads if tail and tail.split()[0] != "over"]
    # Łącznik "over" opisuje temat komentarza, ale nie zawsze skutek zdarzenia.
    over = [(h, tail) for h, tail in heads if tail.startswith("over")]

    if contextual and any(
        p.search(tail) for _, tail in contextual
        for p in (WAR_WORDS, TARIFF_ANY, FED_DECISION, CPI_PCE, NFP, EXPORT_CURBS, ELECTION_SHOCK)
    ):
        head = heads[0][0]
        big_move = False
        percentages = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)\s*%", head)]
        tail = " ".join(x[1] for x in contextual)
        new_action = bool(re.search(
            r"\b(?:launches|declares|invades|imposes|announces|suspends|cuts|raises|hikes|"
            r"orders|starts|begins)\b", tail))
        if BROAD_MARKET.search(head) and percentages:
            if max(percentages) >= 1 and score == 5 and new_action and not SPECULATION.search(tail):
                return 5, "nowe wydarzenie z dużym wpływem na szeroki rynek"
            if max(percentages) >= 1:
                big_move = True
        if (re.match(r"^(?:" + MEGA + r")(?:'s)?\s+(?:shares|stock)\b", head)
                and percentages and max(percentages) >= 3 and score >= 3 and not RECAP.search(t)):
            return min(score, 4), "duży ruch akcji megaspółki"
        # Szeroki rynek reaguje na właśnie ogłoszony atak: ważna informacja, ale nie poziom 5.
        if BROAD_MARKET.search(head) and score >= 4 and not RECAP.search(t):
            for _, context in contextual:
                announced = re.sub(r"^(?:after|following|as|amid)\s+", "", context)
                direct_new = re.match("^" + ACTOR + r"\s+(?:announces|launches|declares|invades|strikes|attacks|begins|starts)\b.{0,100}\b(?:strikes?|attacks?|airstrikes?|war|invasion|military|ukraine|taiwan)\b", announced, re.I)
                if direct_new and not SPECULATION.search(announced):
                    return 4, "reakcja szerokiego rynku na nowe wydarzenie wojskowe"
        # Duży, samodzielny ruch głównego indeksu lub megaspółki jest istotną informacją rynkową.
        if score >= 3:
            # Zamknięcie ważnego szlaku energetycznego jest samodzielnym zagrożeniem.
            if why == "zagrożenie dla szlaku dostaw energii" and re.search(
                    r"\b(?:strait|hormuz|pipeline|red sea|suez)\b.{0,45}\b(?:clos\w*|block\w*|shut\w*|halts?|halted)\b", head):
                return original
            if big_move:
                return 4 if score >= 4 else 3, "duży ruch szerokiego rynku"
            own = _base_score(dict(n, title_original=head, title=head, impact=2))
            # Osobny, samodzielny skok rentowności lub inne ważne zdarzenie w pierwszej części.
            if own[0] >= 4 and own[1] in ("skok rentowności", "wyniki megaspółki"):
                return min(own[0], 4), own[1]
            return min(score, 2), "skutek wydarzenia lub reakcja na nie"

    if score >= 5:
        if SPECULATION.search(t):
            return 3, "zapowiedź lub możliwość wydarzenia"
        if why == "poważny atak wojskowy":
            # Ważna eskalacja opisana innym szykiem; reakcje na nią mają niższy wpływ.
            if re.search(r"^(?:the\s+)?(?:war|invasion)\s+(?:begins?|breaks? out|erupts?)\b", t):
                return original
            return (2 if over or MARKET_COLOUR.search(t) else 3), "informacja o wydarzeniu wojskowym bez nowej eskalacji"
        if why.startswith("szok celny"):
            if NARROW_TARIFF.search(t):
                return 3, "cła na wąski sektor"
            if TARIFF_DECISION.search(t) and not TARIFF_NOT_NEW.search(t):
                first = heads[0][0]
                if TARIFF_DECISION.search(first):
                    return original
            return 3 if TARIFF_ANY.search(heads[0][0]) and not MARKET_COLOUR.search(t) else 2, "informacja o cłach bez nowej decyzji"
        if why == "decyzja Fed" and not FED_ACTUAL.search(t):
            return 2, "oczekiwania lub komentarz dotyczący stóp"

    return original



def base_score(n: dict) -> tuple[int, str]:
    result = _headline_score(n)
    import news_durable
    if not n.get("synthetic") and not n.get("macro_actual"):
        import news_20270102
        headline = _text(n)
        if news_20270102.announced_attack(headline):
            if result[1] == "poważny atak wojskowy":
                return result
            return 5, "poważny atak wojskowy"
        issue = news_20270102.directional_issue(headline)
        if issue == "agreement_under_strain_20270102" and result[1] in (
            "zawieszenie broni / porozumienie pokojowe", "geopolityka bez eskalacji"
        ):
            return 3, "zagrożenie dla zawieszenia broni lub porozumienia"
    if not n.get("synthetic"):
        headline = _text(n)
        if news_durable.diplomatic_withdrawal(headline):
            return 3, "wycofanie dyplomatów z powodu zagrożenia"
        if news_durable.deescalation_statement(headline):
            return 3, "ograniczenie ryzyka działań wojskowych"
    if not n.get("synthetic"):
        import news_relevance_20270101 as nr
        title = _text(n)
        reason = nr.noise(title)
        if reason:
            return 1, reason
        if nr.violation(title):
            # Naruszenie zawieszenia broni nie jest podpisaniem nowego porozumienia.
            # Bezpośredni nowy atak zachowuje ocenę poważnego wydarzenia wojskowego.
            direct = any(_direct_event(h) and DIRECT_WAR.search(h) for h, _ in
                         [_head(seg) for seg in (_segments(_clean_news(title)) or [title])])
            if direct or result[1] in ("poważny atak wojskowy", "zagrożenie dla szlaku dostaw energii") or re.search(r"\b(?:launches?|launched|invades?|invaded|declares? war)\b", title, re.I):
                return result
            if PEACE.search(title.lower()) or re.search(r"cease[ -]?fire|peace (?:deal|agreement)|\btruce\b", title, re.I):
                if re.match(r"^(?:(?:financialjuice|reuters|bloomberg|breaking)\s*:\s*)*(?:nasdaq|s&p|dow|wall street|stocks|stock futures|us stocks)\b", title, re.I):
                    return result
                return 3, "zerwanie lub naruszenie zawieszenia broni"

    if not n.get("synthetic") and result[0] > 3 and _tariff_clarified(n):
        return 3, "cła ograniczone lub skorygowane późniejszym wyjaśnieniem"
    return result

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
    if why == "zagrożenie dla szlaku dostaw energii" and not n.get("synthetic"):
        pub = _dt(n.get("_published")) or _dt(n.get("published_at"))
        if pub is not None and pub.tzinfo is not None:
            age = (datetime.now(pub.tzinfo) - pub).total_seconds() / 3600
            if -1 <= age <= 36:
                s = max(s, 3)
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
