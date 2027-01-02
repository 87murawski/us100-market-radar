"""Korekty kierunku, wagi potwierdzonych ataków i drugorzędnych artykułów."""
from __future__ import annotations
import re

def clean(t):
    t = str(t or "").replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", re.sub(
        r"^\s*(?:(?:financialjuice|reuters|bloomberg|ap|breaking|update|live)\s*:\s*)+",
        "", t, flags=re.I)).strip()

AGREEMENT = r"(?:cease[ -]?fires?|truces?|peace (?:deals?|agreements?)|trade (?:deals?|agreements?))"
CHIP = r"(?:chips?|semiconductors?|gpus?|chipmaking|rare earths?|rare-earth)"
MEGA = r"(?:nvidia|nvda|apple|aapl|microsoft|msft|alphabet|google|amazon|amzn|meta|tesla|broadcom|tsmc|amd|micron)"

def directional_issue(title):
    t = clean(title)
    import shared_news_score as ss
    for r in ss.DATA.get("direction_overrides") or []:
        if r.get("name") not in (
            "agreement_under_strain_20270102", "technology_export_restricted_20270102"
        ):
            continue
        if (all(re.search(p, t, re.I) for p in r.get("require") or [])
                and not any(re.search(p, t, re.I) for p in r.get("exclude") or [])):
            if any(ss.has(k, t) for k in r.get("exclude_patterns") or [] if k in ss.R):
                continue
            return r["name"]
    return ""

ACTOR = (r"(?:u\.s\.|us|united states|america|american forces|u\.s\. military|us military|"
         r"trump|pentagon|white house|israel|israeli military|idf|iran|iranian forces|"
         r"russia|china|ukraine|north korea)")
TARGET = r"(?:iran\w*|tehran|israel\w*|taiwan|china|chinese|russia\w*|ukraine|u\.s\.|us forces|american forces|houthi\w*|yemen)"
SPEAKER = (r"(?:(?:president\s+)?(?:donald\s+)?trump|the\s+pentagon|pentagon|the\s+white house|white house|"
           r"u\.s\.|us|united states|centcom|u\.s\. central command|us central command|"
           r"israel|israeli military|idf|iran|tehran|russia|kremlin|ukraine|china|"
           r"biden|president\s+\w+|netanyahu|putin|xi)")

REPORTED = re.compile(
    r"^" + SPEAKER + r"(?:\s+(?:says|said|confirms|confirmed|announces|announced)(?:\s+that)?|\s*:)\s+"
    r"(?:(?:the\s+)?)" + ACTOR +
    r"(?:\s+(?:and|&)\s+(?:the\s+)?" + ACTOR + r")*\s+"
    r"(?:(?:has|have|had|just|now|officially|again|also)\s+)*"
    r"(?:(?:launch(?:es|ed)?|conduct(?:s|ed)?|carr(?:y|ies|ied)\s+out|begin(?:s)?|began|begun|"
    r"start(?:s|ed)?|resume(?:s|d)?)\s+"
    r"(?:(?:a|an|the|new|fresh|major|massive|joint|further|another|wave|series|of|renewed|large-scale|military|combat|aerial|missile)\s+){0,5}"
    r"(?:air\s?strikes?|strikes?|attacks?|operations?|campaign|bombing)|"
    r"(?:struck|bombed|attacked|invaded))"
    r"\b.{0,100}", re.I)

DIRECT_JOINT = re.compile(
    r"^(?:the\s+)?" + ACTOR + r"\s+(?:and|&)\s+(?:the\s+)?" + ACTOR +
    r"\s+(?:(?:has|have|just|now)\s+)*"
    r"(?:launch(?:es|ed)?|conduct(?:s|ed)?|begin|began|start(?:s|ed)?|resume(?:s|d)?)\s+"
    r"(?:(?:a|an|new|fresh|major|massive|joint|further|renewed|military|combat)\s+){0,5}"
    r"(?:air\s?strikes?|strikes?|attacks?|operations?|campaign)\b.{0,100}", re.I)

WAR_EXCLUDE = re.compile(
    r"\?|\b(?:not|never|no|denies|denied|deny|denying|false|could|might|may|will|would|"
    r"plans?|planned|planning|consider\w*|weigh\w*|threaten\w*|if|unless|whether|"
    r"last year|years ago|anniversary|timeline|exercise|drill)\b", re.I)

DIRECT_ESCALATION = re.compile(
    r"^(?:the\s+)?" + ACTOR +
    r"(?:\s*(?:,|and|&)\s*" + ACTOR + r"){0,3}\s+"
    r"(?:(?:has|have|had|just|now|officially|again|also)\s+)*"
    r"(?:"
    r"(?:launch(?:es|ed)?|conduct(?:s|ed)?|carr(?:y|ies|ied)\s+out|begin|begins|began|begun|"
    r"start(?:s|ed)?|resume(?:s|d)?|fire(?:s|d)?)\s+"
    r"(?:(?:a|an|the|new|fresh|major|massive|joint|further|another|wave|series|waves|of|renewed|"
    r"large-scale|military|combat|aerial|missile|missiles|and|drone|drones|air)\s+){0,8}"
    r"(?:air\s?strikes?|strikes?|attacks?|operations?|campaign|bombing)|"
    r"(?:drop(?:s|ped)?|use(?:s|d)?|fire(?:s|d)?)\s+"
    r"(?:(?:its|their|the|a|an|biggest|largest|most|powerful|non-nuclear|conventional|massive|"
    r"first|bunker-busting|nuclear)\s+){0,5}"
    r"(?:'mother\s+of\s+all\s+bombs'|\"mother\s+of\s+all\s+bombs\"|mother\s+of\s+all\s+bombs|"
    r"bombs?|missiles?)"
    r")"
    r"\s+(?:(?:in|on|at|against|across|into)\s+)?"
    r"(?:(?:the|escalating|ongoing|widening|irgc-held|southern|northern|western|eastern|central)\s+){0,3}"
    + TARGET + r"\b", re.I)

def announced_attack(title):
    t = clean(title).lower()
    if not t or WAR_EXCLUDE.search(re.split(r"\s+(?:after|amid)\s+", t, maxsplit=1)[0]):
        return False
    direct = DIRECT_ESCALATION.search(t)
    if direct:
        matched = direct.group(0)
        # Spadek cen lub inne użycia "drops" nie opisują ataku wojskowego.
        if re.search(r"\b(?:drops?|dropped)\b", matched) and not re.search(
                r"\b(?:biggest|largest|powerful|non-nuclear|massive|mother of all bombs|bunker|nuclear)\b", matched):
            return False
        return True
    for p in (REPORTED, DIRECT_JOINT):
        m = p.search(t)
        if not m:
            continue
        # Target must occur in the actual action, not only in the speaker.
        action = m.group(0)
        split = re.split(r"\b(?:says|said|confirms|confirmed|announces|announced)\b|:", action, maxsplit=1)
        if p is REPORTED:
            action = split[-1]
        verb = re.search(r"\b(?:launch\w*|conduct\w*|carr\w*|begin|began|begun|start\w*|resume\w*|struck|bombed|attacked|invaded)\b", action)
        if verb:
            action = action[verb.end():]
        action = re.split(r"\s+(?:after|as|amid|following)\s+", action, maxsplit=1)[0]
        if re.search(r"\b" + TARGET + r"\b", action):
            return True
    return False

def noise(title):
    t = clean(title)
    # Hipotetyczne wyceny dawnych lub obecnych produktów.
    if re.search(r"\b(?:would|could)\s+(?:now\s+)?be\s+(?:worth|(?:valued at|\$|€|£))|"
                 r"\b(?:worth today|today's value)\b", t, re.I):
        if re.search(r"\b(?:" + MEGA + r"|stocks?|shares|invest\w*)\b", t, re.I):
            return "hipotetyczna wycena bez nowego wydarzenia"
    if re.search(r"\bwould be\s+(?:at least\s+|about\s+|more than\s+)?\$", t, re.I):
        return "hipotetyczna wycena bez nowego wydarzenia"

    # Tytuł działu bez czasownika opisującego nowe wydarzenie.
    m = re.match(r"^(?:the\s+)?" + MEGA + r"(?:'s)?\s+(?:stock|shares)\b(.{0,120}?)"
                 r"\b(?:after|before|ahead of|following|during)\s+(?:the\s+)?.+$", t, re.I)
    if m and not re.search(
        r"\b(?:fall\w*|fell|drop\w*|slid\w*|slip\w*|sink\w*|sank|plung\w*|tumbl\w*|"
        r"declin\w*|lower|los\w*|slump\w*|down|ris\w*|rose|gain\w*|jump\w*|rall\w*|"
        r"rebound\w*|higher|surg\w*|soar\w*|climb\w*|up|halt\w*|crash\w*|"
        r"buy\w*|sell\w*|split\w*)\b|\d+(?:\.\d+)?\s*%", m.group(1), re.I):
        return "artykuł o spółce bez nowego wydarzenia"

    # Drugoplanowe informacje o współpracy firmy ze śledczymi.
    if re.search(r"\b(?:cooperat(?:es|ing|ed)|assist(?:s|ing|ed)?|respond(?:s|ed|ing))\s+"
                 r"(?:(?:with|in|to)\s+)?(?:(?:a|an|the|authorities'?|police|federal)\s+)*"
                 r"(?:probe|investigation|inquir(?:y|ies)|authorities|investigators)\b", t, re.I):
        if re.search(r"\b(?:" + MEGA + r"|foxconn|tsmc)\b", t, re.I):
            return "dalszy przebieg śledztwa dotyczącego spółki"
    return ""

def correct(n):
    if not isinstance(n, dict) or n.get("synthetic") or n.get("macro_actual"):
        return n
    t = str(n.get("title_original") or n.get("title") or "")
    forced = bool(n.get("market_contradiction") or n.get("stale_duplicate_push")
                  or (n.get("no_push") and n.get("correction_note")))
    issue = directional_issue(t)
    if issue and not forced:
        n["direction"] = "SPADKOWY"
        n["sentiment_pl"] = "NIEKORZYSTNA"
        if re.search(r"\b(?:restrict\w*|limit\w*|curb\w*|ban\w*|block\w*|tighten\w*|export controls?)\b", t, re.I) and re.search(CHIP, t, re.I):
            n["summary_pl"] = ("Ograniczenia dostępu do technologii zwiększają niepewność dla spółek technologicznych, "
                               "co jest niekorzystne dla US100.")
            if re.search(r"\btruce\b|\btrade deal\b", t, re.I):
                n["summary_pl"] += " Rośnie też ryzyko nasilenia sporu handlowego."
        else:
            n["summary_pl"] = ("Zagrożenie dla istniejącego porozumienia zwiększa niepewność na rynkach, "
                               "co jest niekorzystne dla US100.")

    pl = n.get("title_pl")
    if isinstance(pl, str) and pl:
        # Nazwa wydawcy poprzedzająca właściwą depeszę nie jest częścią wiadomości.
        m = re.match(r"^\s*([A-Z][\w&-]*(?:\s+[A-Z][\w&-]*){0,3}\s+(?:News|Times|Post))\s*(?:\.{1,2}\s*|\s*:\s+|\s+\|\s*)(.+)$", t)
        if m:
            publisher = m.group(1).strip()
            rest = m.group(2).strip()
            # Nie usuwaj treści, gdy wydawca jest pominięty w tłumaczeniu w inny sposób.
            pm = re.match(r"^\s*" + re.escape(publisher) + r"\s*(?:\.{1,2}\s*|\s*:\s*|\s+\|\s*)(.+)$", pl, re.I)
            if pm and rest:
                pl = pm.group(1).strip()

        # Zachowaj informację, że wydarzenie zagraża istniejącemu porozumieniu.
        risk = re.search(
            r"[,;]\s*(?:put(?:s|ting)?|plac(?:e|es|ing))\s+(?:the\s+)?"
            r"(trade truce|cease[ -]?fire|truce|peace deal|trade deal)\s+at risk[.!]?$", clean(t), re.I)
        if risk:
            kind = risk.group(1).lower()
            if "trade" in kind:
                present = re.search(r"rozejm\w*\s+handlow|pokoj\w*\s+handlow|zawieszeni\w*.{0,15}handlow|porozumieni\w*\s+handlow", pl, re.I)
                suffix = "rozejm handlowy jest zagrożony"
            elif kind == "truce":
                present = re.search(r"rozejm|zawieszeni\w* broni", pl, re.I)
                suffix = "rozejm jest zagrożony"
            else:
                present = re.search(r"rozejm|zawieszeni\w* broni|porozumieni\w* pokoj", pl, re.I)
                suffix = "zawieszenie broni jest zagrożone"
            if not present:
                pl = pl.rstrip(" .;") + "; " + suffix
        n["title_pl"] = pl
    return n
