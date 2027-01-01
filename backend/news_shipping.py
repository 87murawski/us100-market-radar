"""Incydenty na głównych morskich szlakach dostaw ropy i gazu, ważne dla US100."""
import re

LOCATIONS = {
    "hormuz": r"\bhormuz\b|\bormuz\w*",
    "persian-gulf": r"\bpersian gulf\b|\bgulf of oman\b|\bfujairah\b|\bkharg\b|\bsohar\b|\bkhasab\b|\b(?:off|near|in)\s+oman\b|\boman(?:\x27s)?\s+(?:coast|waters)\b",
    "red-sea": r"\bred sea\b|\bbab[ -]el[ -]mandeb\b|\bgulf of aden\b|\bsuez\b",
}
VESSEL = re.compile(r"\b(?:(?:super)?tankers?|ships?|vessels?|shipping|carriers?|tankow\w*)\b", re.I)
INCIDENT = re.compile(
    r"\b(?:naval mines?|sea mines?|(?:hit|hits|hitting|struck|strikes?|struck by|striking)(?:\s+\w+){0,2}\s+mines?|"
    r"mines? (?:hit|hits|struck)|attack(?:s|ed)?|struck|strikes?|hit by|hits?|missiles?|drones?|"
    r"seiz(?:e|es|ed|ure|ures)|hijack(?:s|ed)?|sank|sunk|sinks?|caught fire|catch(?:es)? fire|"
    r"fire|fires|ablaze|burn(?:s|ing)?|explod(?:e|es|ed)|explosions?|"
    r"halt(?:s|ed)?|suspend(?:s|ed)?|disrupt(?:s|ed|ions?)?|block(?:s|ed)?)\b", re.I)
CLOSURE = re.compile(
    r"\b(?:clos(?:e|es|ed|ing|ure)|block(?:s|ed)?|blockad\w*|shut(?:s|down)?)\b.{0,45}\b(?:hormuz|red sea|suez|bab[ -]el[ -]mandeb)\b|"
    r"\b(?:hormuz|red sea|suez|bab[ -]el[ -]mandeb)\b.{0,30}\b(?:is |was |remains |has been )?(?:closed|blocked|shut)\b", re.I)
EXCLUDE = re.compile(
    r"\b(?:denies|denied|deny|refutes?|false|no (?:ships?|tankers?|vessels?|attack)|not (?:hit|attacked|closed)|"
    r"could|may|might|threat\w*|plans? to|planning to|prepar\w*|drills?|exercises?|"
    r"anniversary|years ago|last year|last week|timeline|explained|explainer|opinion|analysis|"
    r"insurance premiums?|reopen\w*|resum\w*|restor\w*|extinguish\w*)\b", re.I)

def incident(title):
    t = str(title or "").lower().replace("’", "'")
    import news_filter as nf
    from news_consistency import is_promotional
    if not t or is_promotional(t):
        return ""
    raw = nf._strip_source(nf.strip_wire_prefix(str(title or "")))
    t = re.sub(r"\s+", " ", raw.lower().replace("’", "'")).strip()
    loc = next((k for k, p in LOCATIONS.items() if re.search(p, t)), "")
    if not loc or EXCLUDE.search(t):
        return ""
    if nf.ADVICE.search(raw) or re.search(r"\?|how \d+ outlets|\brecap\b", t):
        return ""
    if CLOSURE.search(t):
        return loc
    if not VESSEL.search(t):
        return ""
    # Nie zaliczaj samego podejrzenia podkładania min lub przygotowań.
    if re.search(r"suspected of|planting mines|laying mines|clear(?:s|ed|ing)? .*mines", t):
        return ""
    direct = re.search(
        r"\b(?:(?:oil|lng|gas|commercial|merchant)\s+)?(?:(?:super)?tankers?|ships?|vessels?|carriers?)\b"
        r".{0,75}?\b(?:hit|hits|hitting|struck|strike|striking|attack\w*|seiz\w*|hijack\w*|sank|sunk|"
        r"caught fire|catch(?:es)? fire|on fire|ablaze|burn\w*|explod\w*|damaged)\b|"
        r"\b(?:attacks?|attacked|seiz\w*|hijack\w*|sinks?|sank)\b.{0,45}\b(?:tankers?|ships?|vessels?)\b|"
        r"\b(?:fires?|explosions?|blast)\b.{0,35}\b(?:on|aboard|hits?|rock\w*)\b.{0,25}\b(?:tankers?|ships?|vessels?)\b|"
        r"\b(?:attack|attacks|strike|strikes)\s+(?:on|against)\b.{0,30}\b(?:tankers?|ships?|vessels?)\b|"
        r"\bshipping\b.{0,35}\b(?:halt\w*|suspend\w*|disrupt\w*)\b|"
        r"\b(?:halt\w*|suspend\w*)\b.{0,25}\bshipping\b", t)
    # Tanker w pobliżu kopalni nie jest atakiem na statek.
    return loc if direct else ""


_incident_with_location = incident

def incident(title):
    t = str(title or "").lower().replace("’", "'")
    import news_filter as nf
    from news_consistency import is_promotional
    if not t or is_promotional(t):
        return ""
    raw = nf._strip_source(nf.strip_wire_prefix(str(title or "")))
    t = re.sub(r"\s+", " ", raw.lower().replace("’", "'")).strip()
    if EXCLUDE.search(t) or nf.ADVICE.search(raw):
        return ""
    existing = _incident_with_location(title)
    if existing:
        return existing
    if re.search(r"\?|how \d+ outlets|\b\d+ outlets\b|\brecap\b|what we know|"
                 r"suspected of|planting mines|laying mines|clear(?:s|ed|ing) .*mines|"
                 r"\b(?:exercise|safety|congestion|traffic remains)\b", t):
        return ""

    loc = next((k for k, p in LOCATIONS.items() if re.search(p, t)), "")
    ukmto = bool(re.search(r"\bukmto\b|\buk maritime trade operations\b", t))
    naval_mines = bool(re.search(r"\b(?:naval|sea)\s+mines?\b", t))
    if not loc:
        if ukmto:
            loc = "maritime"
        elif naval_mines and re.search(r"\biran\w*\b|\btehran\b|\birgc\b", t):
            loc = "maritime"
        else:
            return ""

    # Sama informacja brytyjskiej agencji o incydencie morskim jest konkretnym zdarzeniem.
    if ukmto and re.search(r"\b(?:report(?:s|ed)?|advisory|warning)\b.{0,45}\b(?:incident|attack|explosion|projectile)\b|"
                           r"\bincident\s+\d+\s*(?:nm|nautical miles)\b", t):
        return loc

    vessel = r"(?:(?:super)?tankers?|ships?|vessels?|carriers?|vlccs?)"
    event = (r"(?:collid\w*\s+with|hit\w*|struck|strik\w*|attack\w*|seiz\w*|hijack\w*|"
             r"sank|sunk|caught fire|catch(?:es)? fire|on fire|ablaze|burn\w*|"
             r"explod\w*|explosion\w*|blast|damaged|projectile)")
    if re.search(r"\b" + vessel + r"\b.{0,100}\b" + event + r"\b", t):
        return loc
    if re.search(r"\b(?:projectile|missile|drone|explosion|blast)\b.{0,80}\b" + vessel + r"\b", t):
        return loc
    return ""


def summary(loc, title):
    place = {
        "hormuz": "w rejonie Cieśniny Ormuz",
        "persian-gulf": "w rejonie Zatoki Perskiej",
        "red-sea": "na szlaku żeglugowym przez Morze Czerwone",
        "maritime": "na szlaku żeglugowym",
    }[loc]
    t = str(title or "")
    if loc == "persian-gulf" and re.search(r"\b(?:sohar|oman|gulf of oman)\b", t, re.I):
        place = "u wybrzeży Omanu"
    attributed = bool(re.search(r"\b(?:iran\w*|claims?|reportedly|state media|reports?|ukmto)\b", t, re.I))
    prefix = "Według doniesień doszło do incydentu" if attributed else "Doszło do incydentu"
    message = f"{prefix} zagrażającego żegludze {place}."
    if loc == "maritime":
        message = f"{prefix} zagrażającego bezpieczeństwu statków."
    return message + " Ryzyko zakłóceń dostaw i droższej ropy jest niekorzystne dla US100."
