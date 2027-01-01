"""Spójność kierunku wiadomości, jej podsumowania i etykiety odczuć."""
from __future__ import annotations

import re
import news_filter as nf

DOWN = re.compile(
    r"(?:wywier\w*|wywoł\w*|tworz\w*|zwiększ\w*|oznacz\w*|powoduj\w*|generuj\w*).{0,35}"
    r"(?:presj\w*\s+spadkow\w*|presj\w*\s+na\s+(?:wyceny|akcje|indeks|nasdaq))|"
    r"(?:siln\w*|duż\w*|wyraźn\w*|rosnąc\w*|negatywn\w*)\s+presj\w*\s+spadkow\w*|"
    r"negatywnie\s+wpływa\w*|niekorzystn\w*\s+dla\s+(?:us100|nasdaq\w*|akcji|indeksu|rynku|inwestorów)|"
    r"uderza\w*\s+w\s+(?:wyceny|akcje|indeks|nasdaq)|"
    r"obniża\w*\s+(?:wyceny|nastroje)|osłabia\w*\s+(?:sentyment|nastroje)|"
    r"pogarsza\w*\s+nastroje|zwiększ\w*\s+ryzyko\s+głębszej\s+korekty|"
    r"zagraża\w*\s+wzrostom|ciąży\w*\s+(?:na\s+)?(?:akcj\w*|indeks\w*|nasdaq\w*)",
    re.I)
UP = re.compile(
    r"(?:wywier\w*|tworz\w*|oznacz\w*).{0,35}presj\w*\s+wzrostow\w*|"
    r"(?:siln\w*|duż\w*)\s+presj\w*\s+wzrostow\w*|"
    r"pozytywnie\s+wpływa\w*|korzystn\w*\s+dla\s+(?:us100|nasdaq\w*|akcji|indeksu|rynku|inwestorów)|"
    r"wspiera\w*\s+(?:wzrosty|akcje|indeks|nasdaq|wyceny)|poprawia\w*\s+nastroje|"
    r"sprzyja\w*\s+(?:poprawie\s+nastrojów|wzrostom|akcjom)",
    re.I)

HAWKISH = re.compile(
    r"\b(?:fed|fomc|federal reserve)\b.{0,100}(?:"
    r"(?:lean\w*|bias\w*|inclin\w*|open)\s+(?:to|toward|towards)\s+(?:more|further|additional)?\s*(?:rate\s+)?hikes?|"
    r"(?:see|sees|expect\w*|signal\w*|support\w*|favor\w*|favour\w*|back\w*|consider\w*)\s+"
    r"(?:more|further|additional|another|a|an)?\s*(?:\d+[- ]basis[- ]point\s+)?(?:rate\s+)?hikes?|"
    r"hawkish)|"
    r"\bhawkish\s+(?:fed|fomc)\b|"
    r"\b(?:fed|fomc)\b.{0,80}heightened inflation concern",
    re.I)

FALLING_YIELDS = re.compile(
    r"^(?:(?:us|u\.s\.)\s+)?(?:(?:\d+-year)\s+)?(?:treasury|bond|treasuries)\s+(?:bond\s+)?yields?\s+"
    r"(?:(?:inch|edge|tick|move|drift)\s+)?(?:lower|fall\w*|fell|drop\w*|declin\w*|eas\w*|slip\w*|dip\w*|retreat\w*)\b",
    re.I)

STRUCTURED = re.compile(
    r"\bstructured\s+(?:notes?|products?)\b|"
    r"\bnotes?\s+(?:offer\w*|paying|pay|linked)\b.{0,80}\b(?:return|yield|coupon|%)|"
    r"\b(?:autos?callable|autocallable)\b|"
    r"\b(?:buy|sell)\s+(?:the\s+)?(?:new\s+)?(?:certificate|certificates)\b",
    re.I)


def is_promotional(title: str) -> bool:
    return bool(STRUCTURED.search(title or ""))


def summary_direction(summary: str) -> str:
    s = summary or ""
    down, up = bool(DOWN.search(s)), bool(UP.search(s))
    if down and not up:
        return "SPADKOWY"
    if up and not down:
        return "WZROSTOWY"
    return ""


def headline_direction(title: str) -> str:
    t = (title or "").replace("’", "'")
    import shared_news_score
    shared = shared_news_score.macro_direction(t)
    if shared:
        return shared_news_score.direction(t)
    if FALLING_YIELDS.search(t):
        # Niewielki spadek rentowności sam w sobie nie daje kierunku dla US100.
        return "NEUTRALNY"
    if HAWKISH.search(t) and not re.search(
            r"\b(?:no|not|unlikely|less likely|fewer|pause|end|stop)\b.{0,25}\bhik|rate cuts?\b", t, re.I):
        return "SPADKOWY"
    try:
        p = nf.macro_pressure_direction(t)
        if p:
            return p
    except Exception:
        pass
    # Wyraźny ruch szerokiego rynku na początku nagłówka.
    m = re.match(
        r"^(?:us\s+|u\.s\.\s+)?(?:wall street|nasdaq(?:\s+100)?|s&p\s*500|dow(?:\s+jones)?|stocks|stock futures|"
        r"equities|markets)\s+(?:shares\s+)?(\w+)", t, re.I)
    if m:
        word = m.group(1).lower()
        if re.match(r"fall|fell|drop|declin|slip|slid|sink|sank|plung|tumbl|los|lower", word):
            return "SPADKOWY"
        if re.match(r"ris|rose|gain|jump|rall|rebound|higher|surg|soar", word):
            return "WZROSTOWY"
    return ""


def clean_artifacts(text: str, original: str = "") -> str:
    if not isinstance(text, str) or not text:
        return text
    s = text.replace("\u200b", "").replace("\ufeff", "")
    import news_cleanup_midday
    s = news_cleanup_midday.polish(original, s)
    fixes = {
        r"\bIncyle\b": "Incydenty",
        r"\bincyle\b": "incydenty",
        r"\bsegmętach\b": "segmentach",
        r"\bDo Jones\b": "Dow Jones",
        r"\bDowa Jonesa\b": "Dow Jones",
        r"\bPilott?age\b": "Pilotaż",
    }
    for a, b in fixes.items():
        s = re.sub(a, b, s)
    if re.search(r"inflation progress\s+(?:has\s+)?stall|progress.{0,50}inflation.{0,30}stall", original or "", re.I):
        s = re.sub(r"w miarę zatrzymywania się inflacji", ", ponieważ postępy w walce z inflacją wyhamowały", s, flags=re.I)
        s = re.sub(r"w miarę jak inflacja się zatrzymuje", ", ponieważ postępy w walce z inflacją wyhamowały", s, flags=re.I)
    s = re.sub(r"(?<!,)\s+w miarę jak\b", ", w miarę jak", s)
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r"\bKilkoro uczestników\b", "Kilku uczestników", s)
    s = re.sub(r"\bkilkoro uczestników\b", "kilku uczestników", s)
    return s


def _oil_escalation(title: str) -> bool:
    import shared_news_score
    for rule in shared_news_score.DATA.get("direction_overrides") or []:
        if rule.get("name") != "oil_jump_on_geopolitical_strikes":
            continue
        t = str(title or "").replace("’", "'")
        return (bool(re.search(rule["start"], t, re.I))
                and all(re.search(p, t, re.I) for p in rule.get("require") or [])
                and not any(re.search(p, t, re.I) for p in rule.get("exclude") or []))
    return False


def reconcile(n: dict) -> bool:
    """Uzgadnia etykietę z treścią. Zwraca True, jeśli coś zmieniono."""
    if not isinstance(n, dict):
        return False
    before = (n.get("direction"), n.get("sentiment_pl"), n.get("summary_pl"), n.get("title_pl"))
    original = str(n.get("title_original") or "")
    for k in ("title_pl", "summary_pl"):
        if isinstance(n.get(k), str):
            n[k] = clean_artifacts(n[k], original)
            if k == "title_pl" and n[k]:
                n[k] = n[k].rstrip().rstrip(":").rstrip()

    d = str(n.get("direction") or "").upper()
    if d not in ("WZROSTOWY", "SPADKOWY", "NEUTRALNY"):
        d = "NEUTRALNY"

    import shared_news_score
    import news_cleanup_midday
    import copy
    probe = n
    if news_cleanup_midday.apply_direction(probe):
        return before != (n.get("direction"), n.get("sentiment_pl"), n.get("summary_pl"), n.get("title_pl"))
    d = str(n.get("direction") or "").upper()
    if d not in ("WZROSTOWY", "SPADKOWY", "NEUTRALNY"):
        d = "NEUTRALNY"
    geopolitical_oil = (
        not n.get("synthetic")
        and bool(original)
        and shared_news_score.direction_override(original) == "SPADKOWY"
        and _oil_escalation(original)
        and not n.get("market_contradiction")
        and not n.get("stale_duplicate_push")
        and not (n.get("no_push") and n.get("correction_note"))
    )
    if geopolitical_oil:
        n["direction"] = "SPADKOWY"
        n["sentiment_pl"] = "NIEKORZYSTNA"
        sm = summary_direction(str(n.get("summary_pl") or ""))
        if sm != "SPADKOWY":
            n["summary_pl"] = ("Gwałtowny wzrost cen ropy w związku z napięciem geopolitycznym "
                               "zwiększa ryzyko inflacji i jest niekorzystny dla US100.")
        return before != (n.get("direction"), n.get("sentiment_pl"), n.get("summary_pl"), n.get("title_pl"))

    if not n.get("synthetic"):
        summary = str(n.get("summary_pl") or "")
        sm = summary_direction(summary)
        forced_neutral = bool(n.get("market_contradiction") or n.get("stale_duplicate_push") or n.get("no_push") and n.get("correction_note"))
        hd = headline_direction(original)
        if FALLING_YIELDS.search(original) and not forced_neutral:
            # Nie przypisuj spadku indeksu wiadomości o niewielkim spadku rentowności.
            if d == "SPADKOWY" or d == "WZROSTOWY":
                d = sm or "NEUTRALNY"
        if forced_neutral:
            d = "NEUTRALNY"
            if sm:
                n["summary_pl"] = "Opis z chwili publikacji; wiadomość nie wskazuje obecnego kierunku rynku."
        elif hd:
            # Gdy nagłówek jest jednoznaczny, podsumowanie nie może mu przeczyć.
            if sm and sm != hd:
                d = hd
                n["summary_pl"] = (
                    "Treść wiadomości jest niekorzystna dla US100." if hd == "SPADKOWY"
                    else "Treść wiadomości jest korzystna dla US100.")
            elif d == "NEUTRALNY" or HAWKISH.search(original):
                if hd != "NEUTRALNY":
                    d = hd
            if sm and d != sm and not hd:
                d = sm
        elif sm:
            if d == "NEUTRALNY":
                d = sm
            elif d != sm:
                # Przeciwne informacje: usuń niepotwierdzoną interpretację z podsumowania.
                n["summary_pl"] = "Ocena informacji dla US100 jest niejednoznaczna."
                d = "NEUTRALNY"
    n["direction"] = d
    n["sentiment_pl"] = {"WZROSTOWY": "KORZYSTNA", "SPADKOWY": "NIEKORZYSTNA", "NEUTRALNY": "NEUTRALNA"}[d]
    after = (n.get("direction"), n.get("sentiment_pl"), n.get("summary_pl"), n.get("title_pl"))
    return before != after


def is_consistent(n: dict) -> bool:
    d = n.get("direction")
    expected = {"WZROSTOWY": "KORZYSTNA", "SPADKOWY": "NIEKORZYSTNA", "NEUTRALNY": "NEUTRALNA"}.get(d)
    if expected is None or n.get("sentiment_pl") != expected:
        return False
    sm = summary_direction(str(n.get("summary_pl") or ""))
    return not sm or sm == d
