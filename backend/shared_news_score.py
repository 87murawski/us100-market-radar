"""Ocena kierunku wspólna dla backendu i aplikacji Android (te same wzorce JSON)."""
from __future__ import annotations

import json
import re
from pathlib import Path

RULES_PATH = Path(__file__).resolve().parent.parent / "android/app/src/main/resources/news_scoring_rules.json"
DATA = json.loads(RULES_PATH.read_text(encoding="utf-8"))
R = {k: re.compile(v, re.I) for k, v in DATA["patterns"].items()}

UP = "WZROSTOWY"
DOWN = "SPADKOWY"
NEUTRAL = "NEUTRALNY"


def has(k, t):
    return bool(R[k].search(t))


def normalize(title):
    t = (title or "").lower().replace("’", "'").replace("‘", "'")
    t = re.sub(r"^\s*financialjuice\s*:\s*", "", t)
    return re.sub(r"\s+", " ", t).strip()


def market_colour(t):
    original = t
    t = re.sub(r"^(?:snapshot|breaking|update(?: \d+)?|live|stock market today)\s*[:\-–]?\s*", "", t)
    if re.match(r"(?:a |the )?(?:rally|surge|rebound|sell-?off) (?:of|in) (?:ai |tech |us |u\.s\. )?(?:stocks|shares)", t) or re.match(
            r"(?:rally|rajd|wzrost|wzrosty|odbici\w*|spad\w*) (?:akcji|na giełd\w*|nasdaq\w*)", t):
        return DOWN if re.match(r"sell-?off|spad", t) else UP
    t2 = re.sub(r"^(?:early |late |premarket |after-hours |u\.s\.\s+(?=stock futures))", "", t)
    m = R["market_start"].match(t2)
    if not m:
        return ""
    rest = t2[m.end():]
    clause = re.split(r";|\bas\b|\bafter\b|\bahead\b|\bbefore\b|\bamid\b|\bmimo\b|(?<=\w)\.\s", rest, maxsplit=1)[0]
    head = " ".join(clause.split()[:9])
    if re.search(r"\b(sees|expects?|forecasts?|predicts?|analysts?)\b", head):
        return ""
    up = R["market_up"].search(head)
    down = R["market_down"].search(head)
    if not up and not down:
        if original.startswith("stock market today"):
            return NEUTRAL
        return ""
    if up and down:
        if re.search(r"\bmixed\b|\blittle changed\b", head):
            return NEUTRAL
        return UP if up.start() < down.start() else DOWN
    if down and re.fullmatch(r"mixed|little changed|flat", down.group(0)):
        return NEUTRAL
    return UP if up else DOWN


def add_derived():
    p = DATA["patterns"]
    derived = {
        "market_start": "(?:the )?(" + p["_GROUP"] + r"(?:\s*(?:,|and|&|oraz|i)\s*" + p["_GROUP"] + r")*)\b",
        "market_up": r"\b" + p["_UP"] + r"\b",
        "market_down": r"\b" + p["_DOWN"] + r"\b",
    }
    for k, v in derived.items():
        R[k] = re.compile(v, re.I)


add_derived()


def macro_direction(title):
    """Jednoznaczny kierunek polityki pieniężnej; pusty tekst, gdy brak reguły."""
    t = normalize(title)
    cleaned = R["purpose"].sub(" ", t)
    foreign = (has("FOREIGN_CB", cleaned) or has("FOREIGN_ECON", cleaned)) and not has("us_context", cleaned)
    if foreign:
        return ""

    neg = False
    pos = False
    uncertain = False
    policy = cleaned

    if has("hike_negated", policy):
        policy = R["hike_negated"].sub(" ", policy)
        uncertain = True
    if has("cuts_negated", policy):
        policy = R["cuts_negated"].sub(" ", policy)
        neg = True

    if has("hawkish", policy):
        neg = True
    if has("dovish", policy):
        pos = True

    if has("yields_up", cleaned) and not has("yields_reverse", cleaned):
        if not (has("foreign_yield", cleaned) and not re.search(r"\b(us|u\.s\.|usa)\b", cleaned)):
            neg = True
    hot = has("inflation_hot", cleaned)
    cool = has("inflation_cool", cleaned)
    if hot and not cool:
        neg = True
    elif cool and not hot:
        pos = True

    if neg and pos:
        return NEUTRAL
    if neg:
        return DOWN
    if pos:
        return NEUTRAL if uncertain and not has("dovish", policy) else UP
    if uncertain:
        return NEUTRAL
    if re.search(r"\byields?\b", cleaned) or re.search(r"rentowno\w*", cleaned):
        if re.search(r"\byields?\b.{0,25}\b(?:lower|fall\w*|fell|drop\w*|declin\w*|eas\w*|slip\w*|dip\w*|retreat\w*)|rentowno\w*.{0,45}(?:spad\w*|niżej)", cleaned):
            return NEUTRAL
    return ""


def _count(k, t):
    n = 0
    for m in R[k].finditer(t):
        before = t[max(0, m.start()-24):m.start()]
        if R["negation_before"].search(before):
            continue
        n += 1
    return n


def political(t, direction):
    if direction not in (UP, DOWN):
        return direction
    if not has("_POL_ACTOR", t):
        return direction
    cleaned = re.sub(r"\b(trump|putin|kremlin|white house|biden|vance|rubio|xi)\s+(shares|shared)\b", r"\1 posts", t)
    if re.search(r"\b(charts?|graphs?|photos?|pictures?|videos?|memes?)\b", cleaned):
        cleaned = re.sub(r"(?:'[^']{1,60}'|\"[^\"]{1,60}\"|“[^”]{1,60}”)", " ", cleaned)
    market = has("_POL_CLEAR_MARKET", cleaned) or bool(re.search(
        r"\b(?:jumps?|jumped|surged|surges|soars|soared|rises|rose|gains|gained|falls|fell|drops|dropped|plunges|plunged|slides|slid|rallies|rallied)\s+(?:by\s+)?(?:more than\s+|nearly\s+)?[+-]?\d+(?:[.,]\d+)?\s*%", cleaned))
    if market:
        return direction
    if has("_POL_NEGATED", cleaned) and direction == UP:
        return NEUTRAL
    if has("_POL_CONCRETE", cleaned):
        return direction
    if has("_POL_COMMENT", cleaned):
        return NEUTRAL
    return direction


def direction_override(title):
    """Reguły kierunku z news_scoring_rules.json, wspólne z aplikacją."""
    t = str(title or "").replace("’", "'")
    for rule in DATA.get("direction_overrides") or []:
        start = rule.get("start")
        if start and not re.search(start, t, re.I):
            continue
        if not all(re.search(p, t, re.I) for p in rule.get("require") or []):
            continue
        if any(re.search(p, t, re.I) for p in rule.get("exclude") or []):
            continue
        if any(has(k, t) for k in rule.get("exclude_patterns") or [] if k in R):
            continue
        d = rule.get("direction")
        if d in (UP, DOWN, NEUTRAL):
            return d
    return ""


def direction(title):
    import news_filter as nf
    ma = nf.parse_macro_actual(title or "")
    if ma:
        return ma["direction"]
    override = direction_override(title or "")
    if override:
        return override
    t = normalize(title)
    if not t or has("STRUCTURED", t) or has("hypothetical", t):
        return NEUTRAL
    t = R["purpose"].sub(" ", t)
    t = R["negative_rally"].sub(" ", t)

    market = market_colour(t)
    macro = macro_direction(t)

    # Rzeczywisty ruch indeksu na początku nagłówka opisuje reakcję rynku.
    broad_start = bool(re.match(
        r"^(?:(?:snapshot|stock market today)\s*[:,]?\s*)?(?:early |late |premarket |after-hours |the )?"
        r"(?:(?:us|u\.s\.)\s+)?(?:wall street|nasdaq|s&p|dow|stocks|stock futures|equities|markets|futures|akcje|kontrakty)", t))
    if broad_start and market in (UP, DOWN):
        return market

    if macro:
        # Jastrzębi Fed ma pierwszeństwo przed ogólnymi słowami pozytywnymi.
        return macro

    if market:
        return political(t, market)

    down = _count("EQUITY_DOWN", t) > 0 or _count("pl_down", t) > 0
    up = _count("EQUITY_UP", t) > 0 or _count("pl_up", t) > 0
    if has("pressure", t):
        down, up = True, False
    if down or up:
        result = DOWN if down and not up else UP if up and not down else NEUTRAL
        return political(t, result)

    if has("tariff_relief", t):
        return political(t, UP)
    if has("tariff_negative", t):
        return political(t, DOWN)
    good, bad = has("earnings_good", t), has("earnings_bad", t)
    if good or bad:
        return NEUTRAL if good and bad else UP if good else DOWN

    if has("DEESC", t) and has("MAJOR_ACTOR", t) and not has("DEESC_WEAK", t) and not has("_POL_NEGATED", t):
        return political(t, UP)
    if has("PRESSER", t) and has("MAJOR_ACTOR", t):
        return NEUTRAL

    # Ogólne słowa: tylko jednoznaczna przewaga. Ruch cen ropy, obligacji itp. nie jest sam w sobie wzrostem US100.
    generic = re.sub(
        r"\b(?:oil|crude|brent|yields?|dollar|inflation|cpi|pce|rates?)\b(?:\s+\w+){0,2}?\s+"
        r"(?:rise\w*|rose|rising|higher|surge\w*|jump\w*|gain\w*|climb\w*)", " ", t)
    bear = _count("BEAR", generic) + _count("pl_bear", generic)
    bull = _count("BULL", generic) + _count("pl_bull", generic)
    if bear and not bull:
        return political(t, DOWN)
    if bull and not bear:
        # Samotny ogólny czasownik wzrostu jest zbyt słaby poza rynkiem akcji.
        if re.search(r"\b(?:stocks?|shares|nasdaq|s&p|dow|wall street|equities|nvidia|apple|microsoft|alphabet|amazon|tesla|akcje)\b", t):
            return political(t, UP)
    return NEUTRAL
