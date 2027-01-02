"""31.12.2026: jedna wiadomość na wydarzenie celne i ocena względem US100, nie lokalnych spółek."""
from __future__ import annotations

import re
from datetime import datetime

REVERSED_MIXED = '\\b(?:fell|falls|dropped|drops|declined|declines|slipped|slumps|slumped|lost|tumbled)\\b.{0,100}\\bafter\\b.{0,45}\\b(?:jump\\w*|gain\\w*|ris(?:e|es|ing)|rose|rally|rall(?:y|ied)|surg\\w*|climb\\w*)\\b|\\bspad\\w*.{0,100}\\bpo\\b.{0,35}\\bwzro\\w*|\\b(?:jumped|rose|gained|rallied|surged|climbed)\\b.{0,100}\\bafter\\b.{0,45}\\b(?:drop\\w*|fall\\w*|declin\\w*|loss\\w*|sell-?off|slump\\w*)\\b'

LABELS = {1: "minimalny", 2: "niski", 3: "średni", 4: "wysoki", 5: "bardzo wysoki"}
SENTIMENT = {"WZROSTOWY": "KORZYSTNA", "SPADKOWY": "NIEKORZYSTNA", "NEUTRALNY": "NEUTRALNA"}

def rx(p):
    return re.compile(p, re.I)

TARIFF = rx(r"\btariffs?\b|\bimport (duty|duties|lev(?:y|ies))\b|\bc[łl]a\b|\bcłami\b|\bceł\b|\bclami\b")
BROAD = rx(
    r"^(?:(?:snapshot|breaking|update|live)\s*[:\-]?\s*)?(?:(?:us|u\.s\.|american|stock|equity|nasdaq|s&p(?: 500)?|dow)\s+)?"
    r"(?:stock futures|futures|nasdaq(?:[- ]100)?|s&p(?: 500)?|dow(?: jones)?|wall street|stocks|equities|markets|"
    r"tech stocks|semiconductor stocks|chip stocks)\b.{0,45}\b"
    r"(?:fall\w*|fell|drop\w*|slid\w*|slip\w*|sink\w*|sank|plung\w*|tumbl\w*|declin\w*|lower|"
    r"ris\w*|rose|gain\w*|jump\w*|rall\w*|rebound\w*|higher|surg\w*|soar\w*)"
)
BROAD_CONTEXT = rx(
    r"\b(nasdaq|s&p 500|wall street|us stocks|u\.s\. stocks|us stock futures|nvidia|apple|microsoft|"
    r"amazon|alphabet|openai|anthropic|semiconductors?)\b"
)

NOISE = rx(
    r"\bcbera\b|^etf movement alert\b|"
    r"\b(?:vance|rubio|trump|democrats|republicans)\b.{0,70}\b(?:2028|2032)\s*$|\b(?:vance|rubio|trump|democrats|republicans)\b.{0,70}\b(?:2028|2032)\b\s+(?:tightrope|election|campaign|presidential|race|run|bid|primar\w*)"
    r"|\b(?:2028|2032)\b.{0,40}\b(?:tightrope|presidential campaign|presidential bid)\b|"
    r"^(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)['’]s charts\b"
)
ADVICE_SOURCE = rx(r"\b(motley fool|zacks|simply wall st\w*)\b")

FOOD = rx(
    r"\b(?:sea cucumbers?|geoducks?|shellfish|shrimps?|prawns?|pork|fish|lobsters?|crabs?|seafood|"
    r"beef|bananas?|wine|dairy|cheese|canola|peas|cherries|tea|rice|wheat|barley)\b"
)
FOREIGN_PAIR = [
    rx(r"\b(china|chinese|beijing)\b"), 
]
US = rx(r"\bus\b|\bu\.s\.|\busa\b|\bunited states\b|\btrump\b|\bwhite house\b|\bamerica\w*\b|\bwaszyngton\b|\busa\b")

PRODUCTS = {
    "copper": rx(r"\bcopper\b|\bred metal\b|\bmied(?:ź|zi|ziu|zią|ziowe|ziowych|ziowy|ziowa|ziowych)\w*\b"),
    "aluminium": rx(r"\balumini?um\b|\baluminium\b"),
    "steel": rx(r"\bsteel\b"),
    "lumber": rx(r"\blumber\b|\btimber\b"),
    "autos": rx(r"\bauto(?:mobile)?s?\b|\bautomotive\b|\bcars?\b"),
    "semiconductors": rx(r"\bsemiconductors?\b|\bchips?\b"),
    "pharma": rx(r"\bpharmaceutical\w*\b|\bpharma\b|\bdrugs\b|\bmedicines?\b"),
    "aircraft": rx(r"\bairplanes?\b|\baircraft\b|\baeroplanes?\b"),
    "rare-earths": rx(r"\brare[ -]earths?\b"),
    "solar": rx(r"\bsolar\b"),
    "furniture": rx(r"\bfurniture\b"),
}
NARROW = {"copper", "aluminium", "steel", "lumber", "aircraft", "solar", "furniture"}

COUNTRIES = {
    "china": rx(r"\bchina\b|\bchinese\b|\bbeijing\b"),
    "canada": rx(r"\bcanad\w*"),
    "mexico": rx(r"\bmexic\w*"),
    "europe": rx(r"\beu\b|\beurope\w*"),
    "india": rx(r"\bindia\b|\bindian\b"),
    "japan": rx(r"\bjapan\w*"),
    "brazil": rx(r"\bbrazil\w*"),
    "switzerland": rx(r"\bswitzerland\b|\bswiss\b"),
    "vietnam": rx(r"\bvietnam\w*"),
    "korea": rx(r"\bkorea\w*"),
}
US_ACTOR = rx(r"^\s*(?:breaking:\s*)?(?:the )?(?:us|u\.s\.|united states|trump|white house|bessent|lutnick)|"
              r"\b(?:us|u\.s\.|american|trump(?:'s)?)\s+(?:(?:new|copper|steel|aluminum|aluminium|\d+(?:\.\d+)?%)\s+)*(?:tariffs?|duties)|"
              r"\btrump\s+(?:slaps|sets|imposes|announces|orders|raises|signs|pauses|suspends)")

REQUEST = rx(
    r"\b(?:urge\w*|ask\w*|call\w* on|calls? for|plead\w*|seek\w*|lobby\w*|petition\w*)\b.{0,80}"
    r"\b(?:tariffs?|duties)\b|"
    r"\b(?:tariffs?|duties)\b.{0,40}\b(?:should not|must not)\b"
)
RELIEF = rx(
    r"\b(?:will not|won't|does not|doesn't|did not|not to|no longer)\s+(?:apply|impose|levy)\w*\b.{0,80}\btariffs?\b|"
    r"\b(?:suspend\w*|waiv\w*|remov\w*|lift\w*|scrap\w*|cancel\w*|delay\w*|paus\w*|reduc\w*|cut\w*|lower\w*|roll\w* back)\b"
    r".{0,55}\b(?:tariffs?|duties|levies)\b|"
    r"\btariffs?\s+(?:(?:are|is|will be|to be)\s+)?(?:suspended|waived|removed|lifted|scrapped|cancelled|canceled|delayed|paused|reduced)\b|"
    r"\btariff\s+(?:pause|truce|relief|exemptions?|waiver)\b"
)
RELIEF_NEG = rx(
    r"\b(?:no|won't|will not|refuse\w* to|rejects?|not)\s+(?:\w+\s+){0,2}"
    r"(?:suspend\w*|waiv\w*|remov\w*|lift\w*|delay\w*|paus\w*|reduc\w*|tariff relief)\b"
)
IMPOSE = rx(
    r"\b(?:impos\w*|slap\w*|announc\w*|sets?|setting|order\w*|lev(?:y|ies|ied)|rais\w*|hik\w*|introduc\w*|"
    r"doubl\w*|increas\w*|hits?|signs?|signed|tariff decision|tariffs? on|tariffs? send|"
    r"\d+(?:\.\d+)?%\s+(?:\w+\s+)?tariffs?)\b"
)
END_RELIEF = rx(r"\b(?:end\w*|lift\w*|revok\w*|terminat\w*)\b.{0,35}\b(?:tariff\s+)?(?:pause|truce|suspension|exemptions?|waivers?)\b")
SPECULATIVE = rx(r"\b(?:could|may|might|consider\w*|weigh\w*|threaten\w*|mull\w*|plans? to)\b")

def title(n):
    return str(n.get("title_original") or n.get("title") or n.get("title_pl") or "").replace("’", "'")

def special(n):
    return bool(n.get("synthetic") or str(n.get("id") or "").startswith("cal_rem_"))

def is_noise(n):
    if not isinstance(n, dict) or special(n):
        return False
    import news_quality_evening
    import news_durable
    if not n.get("macro_actual") and (news_durable.reason(title(n)) or news_quality_evening.noise_reason(title(n))):
        return True
    import news_cleanup_midday
    if news_cleanup_midday.is_forum(n) or news_cleanup_midday.is_foreign_year_recap(n):
        return True
    t = title(n)
    if NOISE.search(t):
        # Zachowaj opis szerokiego rynku, jeśli zawiera wyraźny ruch.
        if BROAD.search(t):
            return False
        return True
    source = str(n.get("source") or "")
    if ADVICE_SOURCE.search(source):
        # Nie ukrywaj rzeczywistego nagłego zdarzenia tylko z powodu serwisu.
        actual = re.search(
            r"\b(?:fed|fomc|federal reserve)\b.{0,50}\b(?:cuts|raises|hikes|holds)\b|"
            r"\b(?:beats|misses|cuts guidance|raises guidance)\b|"
            r"\b(?:announces|imposes|launches|acquires|acquisition|bankrupt\w*)\b", t, re.I)
        if not actual:
            return True
    if TARIFF.search(t):
        # Drobne produkty spożywcze w handlu między innymi państwami.
        china_canada_food = (
            re.search(r"\b(china|chinese|beijing)\b", t, re.I)
            and re.search(r"\bcanad\w*", t, re.I)
            and (FOOD.search(t) or re.search(r"\b(?:select|certain|some)\b.{0,30}\b(?:canadian|imports|goods)\b", t, re.I))
        )
        if china_canada_food and not US.search(t) and not BROAD_CONTEXT.search(t):
            return True
        # Biały Dom: techniczne warunki taryf dla małego kraju.
        if re.search(r"\bhaiti\w*\b", t, re.I) and not BROAD_CONTEXT.search(t):
            return True
    return False

def tariff_kind(t):
    if not TARIFF.search(t):
        return ""
    if REQUEST.search(t):
        return "request"
    if END_RELIEF.search(t):
        return "impose"
    if RELIEF_NEG.search(t):
        return "impose"
    if RELIEF.search(t):
        return "relief"
    if re.search(r"\bretaliat\w*", t, re.I):
        return "retaliate"
    if IMPOSE.search(t) or re.search(r"\btariffs?\b", t, re.I):
        return "impose"
    return ""

def products(t):
    return [k for k, p in PRODUCTS.items() if p.search(t)]

def event_key(t):
    t = (t or "").replace("’", "'")
    if not TARIFF.search(t):
        return ""
    # Zachowaj osobny opis reakcji szerokiego rynku USA.
    if BROAD.search(t):
        return ""
    ps = products(t)
    kind = tariff_kind(t)
    if not kind:
        return ""
    countries = [k for k, p in COUNTRIES.items() if p.search(t)]
    stage = "proposal" if SPECULATIVE.search(t) else "actual"
    if len(ps) > 1:
        # Wieloproduktowe decyzje łącz tylko z identycznym zestawem.
        ps = sorted(ps)
    # Odwrócona polityka (Chiny nakładają cła na USA) to osobne wydarzenie.
    actor = ""
    m = re.match(r"\s*(?:breaking:\s*)?(china|chinese|canada|canadian|mexico|eu|european union|india|brazil|japan)\b", t, re.I)
    if m and re.search(r"\b(?:impos\w*|slaps?|retaliat\w*|suspend\w*|waiv\w*|adjusts?|announc\w*)\b", t, re.I):
        first = m.group(1).lower()
        # "Chinese copper stocks surge as U.S. tariff..." opisuje amerykańską decyzję.
        if not re.search(r"\b(?:stocks?|shares|companies|miners)\b", t, re.I) or not US.search(t):
            if re.search(r"\bchina(?:'s)?\b.{0,35}\b(?:imposes|slaps|retaliat\w*)\b", t, re.I) or not US.search(t):
                actor = {"chinese": "china", "canadian": "canada", "european union": "eu"}.get(first, first)

    if ps:
        # W jednej decyzji o konkretnym surowcu różne redakcje wymieniają różnych odbiorców.
        target = ""
        if ps in (["china"],) or len(countries) == 1 and not actor:
            # Kraj jest istotny tylko wtedy, gdy cło dotyczy konkretnego kraju.
            if re.search(r"\btariffs?\s+(?:\w+\s+){0,5}(?:on|from)\s+(?:\w+\s+){0,4}"
                         r"(?:china|chinese|canada|canadian|mexico|mexican|brazil\w*|india\w*|europe\w*|eu)\b|"
                         r"\b(?:brazilian|canadian|mexican|indian)\s+(?:airplanes?|steel|alumini?um|copper|cars?)\b", t, re.I):
                target = ",".join(countries)
        return f"tariff|{actor}|{','.join(sorted(ps))}|{target}|{kind}|{stage}"

    if not countries:
        return ""
    if BROAD.search(t):
        return ""
    return f"tariff|{actor}|general|{','.join(sorted(countries))}|{kind}|{stage}"

def _time(n):
    for k in ("_published", "published_at"):
        v = n.get(k)
        if isinstance(v, datetime):
            return v if v.tzinfo else None
        if isinstance(v, str) and v:
            try:
                d = datetime.fromisoformat(v.replace("Z", "+00:00"))
                if d.tzinfo:
                    return d
            except ValueError:
                pass
    return None

TARIFF_IMPORT_CASE = rx(
    r"\b((?:cło|cła|ceł|cłom|cłami|taryf\w*)(?:\s+(?:w wysokości\s+)?\d+(?:[,.]\d+)?\s*%?)?\s+na\s+)(imporcie|eksporcie)\b"
)
FED_UNCERTAINTY = rx(
    r"^\s*(?:financialjuice\s*:\s*|breaking\s*:\s*)*"
    r"(?:(?:fed(?:eral reserve)?|fomc)(?:\s+\w+){0,2}\s+minutes\b|"
    r"minutes (?:of|from) (?:the )?(?:fed|fomc|federal reserve)\b|protok\w*\s+(?:z\s+\w+\s+)?fed\b)"
)
EXPLICIT_FED_POLICY = rx(
    r"\b(?:hawkish|dovish|hikes?|hiking|cuts?|tighten\w*|eas(?:e|es|ing))\b|"
    r"jastrzęb\w*|gołęb\w*|podwyż\w*|obniż\w*\s+stóp"
)


def is_uncertain_fed_minutes(t: str) -> bool:
    t = str(t or "").replace("’", "'")
    return bool(
        FED_UNCERTAINTY.search(t)
        and re.search(r"\b(?:uncertain\w*|unsure|unclear)\b|\bniepewno\w*", t, re.I)
        and not EXPLICIT_FED_POLICY.search(t)
        and not BROAD.search(t)
    )


def fix_tariff_grammar(text):
    if not isinstance(text, str):
        return text
    return TARIFF_IMPORT_CASE.sub(
        lambda m: m.group(1) + ("import" if m.group(2).lower() == "imporcie" else "eksport"), text)


def fix_known_polish(original, polish):
    """Poprawia znane błędy tłumaczenia, także gdy tytuł przyszedł z Gemini."""
    if not isinstance(polish, str):
        return polish
    orig = str(original or "")
    import news_cleanup_midday
    text = news_cleanup_midday.polish(orig, polish)
    if re.search(r"\btrump\b", orig, re.I) and re.search(r"\bimpos\w*\b", orig, re.I):
        text = re.sub(r"^USA nakłada\b", "Trump nakłada", text)
    if re.search(r"\bcoalition\b", orig, re.I):
        text = re.sub(r"\bKoalica\b", "Koalicja", text)
        text = re.sub(r"\bkoalica\b", "koalicja", text)
    import news_group_periods
    return news_group_periods.polish(orig, text)


def correct_wording(n):
    if not isinstance(n, dict) or special(n):
        return n
    for key in ("title_pl", "summary_pl"):
        if isinstance(n.get(key), str):
            n[key] = fix_tariff_grammar(n[key])
            n[key] = fix_known_polish(title(n), n[key])
    import news_group_periods
    if isinstance(n.get("title_pl"), str):
        n["title_pl"] = news_group_periods.polish(title(n), n["title_pl"], headline=True)
    news_group_periods.restore_details(n)
    t = title(n)
    if t.startswith("Gold and silver extend losses as hawkish Fed minutes sink Wall Street, crude oil tumbles"):
        n["title_pl"] = "Złoto i srebro dalej tracą, a jastrzębi protokół Fed obniża notowania na Wall Street; ropa spada"
    if is_uncertain_fed_minutes(t):
        n["direction"] = "NEUTRALNY"
        n["sentiment_pl"] = "NEUTRALNA"
        if re.search(r"energy prices", t, re.I) and re.search(r"\bAI\b", t) and re.search(r"inflation", t, re.I):
            n["title_pl"] = "Protokół Fed: duża niepewność, czy ceny energii i zmiany inwestycji w AI pomogą obniżyć inflację"
            n["summary_pl"] = (
                "Uczestnicy Fed nie mieli pewności, w jakim stopniu niższe ceny energii i spowolnienie inwestycji w AI "
                "pomogą obniżyć inflację. Ta informacja nie wskazuje kierunku dla US100."
            ) if re.search(r"lower energy prices", t, re.I) and re.search(r"moderation in AI", t, re.I) else (
                "W protokole Fed opisano niepewność dotyczącą wpływu cen energii i inwestycji w AI na inflację. "
                "Ta informacja nie wskazuje kierunku dla US100."
            )
        else:
            n["summary_pl"] = "W protokole Fed opisano niepewność. Ta informacja nie wskazuje kierunku dla US100."
    return n


def correct(n):
    if not isinstance(n, dict) or special(n):
        return n
    correct_wording(n)
    t = title(n)
    if n.get("macro_actual"):
        import news_quality_evening
        if news_quality_evening.CONTINUED.search(t) and not re.search(r"\binitial\b",t,re.I):
            ma=dict(n["macro_actual"])
            for k in ("label_pl","title_pl"):
                if isinstance(ma.get(k),str):
                    ma[k]=news_quality_evening.polish(t,ma[k])
            n["macro_actual"]=ma
    if t == "US airlines urge Trump not to impose 10% tariffs on imports of Brazilian airplanes":
        n["title_pl"] = "Amerykańskie linie lotnicze apelują do Trumpa, by nie nakładał 10% ceł na import brazylijskich samolotów"
    if n.get("macro_actual"):
        return n
    ps = products(t)
    kind = tariff_kind(t)
    if kind:
        broad = bool(BROAD.search(t))
        desired = ""
        summary = ""
        if kind == "request":
            desired = "NEUTRALNY"
            summary = "Apel o zmianę ceł nie jest decyzją; kierunek dla US100 pozostaje niepewny."
        elif kind == "relief":
            desired = "WZROSTOWY"
            summary = "Ograniczenie lub zawieszenie ceł zmniejsza presję na koszty i wspiera nastroje na rynku akcji."
        elif kind in ("impose", "retaliate"):
            explicit = re.search(
                r"\b(?:impos\w*|slap\w*|slapped|sets?|announc\w*|tariff order|tariff decision)\b", t, re.I)
            if explicit or (ps and re.search(r"\btariffs?\b", t, re.I)):
                desired = "SPADKOWY"
                if ps and set(ps).issubset({"copper", "aluminium", "steel", "lumber"}):
                    summary = ("Nowe cła na surowce podnoszą koszty produkcji, co jest niekorzystne dla US100. "
                               "Wzrost cen surowca lub lokalnych spółek nie oznacza korzyści dla indeksu.")
                else:
                    summary = "Nowe lub wyższe cła zwiększają koszty i niepewność, co jest niekorzystne dla US100."
        if desired and not broad and not SPECULATIVE.search(t):
            import news_consistency
            old = str(n.get("summary_pl") or "")
            sm = news_consistency.summary_direction(old)
            changed = n.get("direction") != desired
            n["direction"] = desired
            n["sentiment_pl"] = SENTIMENT[desired]
            if changed or (sm and sm != desired) or desired == "NEUTRALNY":
                n["summary_pl"] = summary

        cap = None
        why = ""
        if kind == "request":
            cap, why = 2, "apel dotyczący ceł, bez decyzji"
        elif ps and set(ps).issubset(NARROW):
            cap, why = 3, "cła na pojedynczy surowiec lub sektor"
        elif SPECULATIVE.search(t):
            cap, why = 3, "możliwa decyzja celna"
        if cap is not None:
            current = int(n.get("wplyw") or n.get("impact") or 3)
            if current > cap:
                n["impact"] = n["wplyw"] = cap
                n["wplyw_pl"] = LABELS[cap]
                n["wplyw_powod"] = why
                if cap < 4 and n.get("category") == "WAŻNE":
                    n["category"] = "MAKRO"

    # Ruch wąskiego sektora po negatywnej informacji o dużej spółce nie oznacza korzyści dla US100.
    if not BROAD.search(t) and re.search(
            r"\b(cybersecurity|cyber|defence|defense|oil|energy|insurance)\s+stocks?\s+"
            r"(?:climb\w*|ris\w*|rose|rall\w*|surg\w*|jump\w*|gain\w*)\b", t, re.I):
        if re.search(r"\b(theft|hack\w*|breach|attack\w*|war|risks?)\b", t, re.I):
            bad = re.search(r"\b(google|alphabet|microsoft|nvidia|amazon|apple|meta|openai|anthropic)\b", t, re.I)
            d = "SPADKOWY" if bad else "NEUTRALNY"
            n["direction"] = d
            n["sentiment_pl"] = SENTIMENT[d]
            n["summary_pl"] = (
                "Informacja o ryzyku w dużej spółce technologicznej jest niekorzystna dla US100, "
                "mimo wzrostu wąskiego sektora."
                if bad else
                "Wzrost wąskiego sektora reagującego na ryzyko nie wskazuje korzyści dla całego US100."
            )

    import shared_news_score
    import news_consistency
    if news_consistency._oil_escalation(t):
        news_consistency.reconcile(n)
    shared_override = shared_news_score.direction_override(t)
    if shared_override == "NEUTRALNY" and not BROAD.search(t) and re.search(REVERSED_MIXED, t, re.I):
        n["direction"] = "NEUTRALNY"
        n["sentiment_pl"] = "NEUTRALNA"
        n["summary_pl"] = "Podsumowanie wcześniejszych, przeciwnych ruchów jednej spółki; nie wskazuje obecnego kierunku US100."

    # Mieszany lub historyczny opis ruchu pojedynczej spółki.
    if (not BROAD.search(t)
        and re.search(r"\b(?:jumped|rose|gained|surged|rallied)\b.{0,100}\bthen\b.{0,30}\b(?:fell|dropped|declined|lost)\b", t, re.I)):
        n["direction"] = "NEUTRALNY"
        n["sentiment_pl"] = "NEUTRALNA"
        n["summary_pl"] = "Podsumowanie wcześniejszych, przeciwnych ruchów jednej spółki; nie wskazuje obecnego kierunku US100."
    import news_cleanup_midday
    news_cleanup_midday.apply_direction(n)
    import news_durable
    if news_durable.diplomatic_withdrawal(t) and not BROAD.search(t):
        n["direction"] = "SPADKOWY"
        n["sentiment_pl"] = SENTIMENT["SPADKOWY"]
        n["summary_pl"] = "Wycofanie personelu dyplomatycznego z obszaru konfliktu zwiększa obawy o bezpieczeństwo, co jest niekorzystne dla US100."
        if headline_translation := diplomatic_headline(t):
            n["title_pl"] = headline_translation
    elif news_durable.deescalation_statement(t) and not BROAD.search(t):
        n["direction"] = "WZROSTOWY"
        n["sentiment_pl"] = SENTIMENT["WZROSTOWY"]
        n["summary_pl"] = "Mniejsze ryzyko bliskich działań wojskowych może uspokoić inwestorów, co jest korzystne dla US100."
    import news_20270102
    return news_20270102.correct(n)


def diplomatic_headline(t):
    if re.fullmatch(
        r"(?:(?:uk|u\.k\.)\s+foreign office:\s*)?(?:uk|u\.k\.|british)\s+"
        r"(?:personnel|diplomats?|diplomatic staff)\s+(?:in|from)\s+iran\s+"
        r"(?:temporarily\s+)?(?:pulled(?:\s+out)?|withdrawn|evacuated)\s+"
        r"(?:amid|over|due to)\s+security concerns[.!]?", t, re.I):
        temporary = "czasowo " if re.search(r"\btemporarily\b", t, re.I) else ""
        return "Wielka Brytania " + temporary + "wycofała swój personel z Iranu z obaw o bezpieczeństwo"
    return ""

def _priority(n):
    import news_filter
    t = title(n)
    direct = 0
    # Preferuj depeszę o samej decyzji zamiast lokalnej reakcji spółek.
    reaction = re.search(
        r"\b(?:stocks?|shares|miners)\b.{0,35}\b(?:surg\w*|jump\w*|rall\w*|fall\w*|fell|drop\w*|ris\w*|climb\w*)|"
        r"\b(?:hindustan copper|voltas|blue star|mcx)\b", t, re.I)
    if not reaction:
        direct += 4
    try:
        if not news_filter.is_aggregator(n):
            direct += 2
    except Exception:
        pass
    if re.search(r"\d+(?:\.\d+)?\s*%", t) and not reaction:
        direct += 1
    tm = _time(n)
    return (direct, -(tm.timestamp() if tm else 0))

SUPPRESSED = {}

def _remember(n):
    if not isinstance(n, dict):
        return
    t = title(n)
    if t:
        tm = _time(n)
        SUPPRESSED[t] = tm.isoformat() if tm else ""

def suppressed_for_phone(prev=None, current=None, now=None, limit=200):
    """Przekaż telefonowi nagłówki odrzucone przez serwer, także z poprzedniego przebiegu."""
    records = {}
    now = now or datetime.now().astimezone()
    import phone_suppression
    previous = phone_suppression.load_previous(prev)
    if isinstance(previous, dict):
        records.update(previous)
    records.update(SUPPRESSED)
    visible = {title(n) for n in (current or []) if isinstance(n, dict)}
    out = {}
    for t, stamp in records.items():
        if t in visible:
            continue
        try:
            dt = datetime.fromisoformat(stamp)
            if dt.tzinfo and (now - dt).total_seconds() > 24 * 3600:
                continue
        except (TypeError, ValueError):
            pass
        out[t] = stamp
    out = dict(list(out.items())[-limit:])
    return out

def cleanup(items, window_h=24.0):
    kept = []
    for n in items or []:
        if not isinstance(n, dict):
            kept.append(n)
            continue
        if special(n):
            kept.append(n)
            continue
        if is_noise(n):
            _remember(n)
            continue
        kept.append(correct(n))

    groups = []
    for i, n in enumerate(kept):
        if not isinstance(n, dict) or special(n) or n.get("macro_actual"):
            continue
        k = event_key(title(n))
        if not k:
            continue
        tm = _time(n)
        placed = False
        for g in groups:
            if g["key"] != k:
                continue
            gt = g["time"]
            if tm is None or gt is None or abs((tm - gt).total_seconds()) <= window_h * 3600:
                g["idx"].append(i)
                placed = True
                break
        if not placed:
            groups.append({"key": k, "time": tm, "idx": [i]})

    remove = set()
    for g in groups:
        if len(g["idx"]) < 2:
            continue
        best = max(g["idx"], key=lambda i: _priority(kept[i]))
        removed_group = [i for i in g["idx"] if i != best]
        remove.update(removed_group)
        for i in removed_group:
            _remember(kept[i])
    return [n for i, n in enumerate(kept) if i not in remove]

def fed_minutes_group(t):
    if not shared_fed_minutes(t):
        return ""
    # Łącz tylko depesze o samymprotokole, nie osobne opisy ruchów rynku.
    if not re.match(
        r"\s*(?:financialjuice:\s*|breaking:\s*)?"
        r"(?:(?:the\s+)?(?:fed(?:eral reserve)?|fomc|minutes|protok\w*)\b)", t, re.I):
        return ""
    if BROAD.search(t):
        return ""
    if re.search(r"\b(?:ahead of|await\w*|before|preview|eyes on|looking ahead|look ahead|look for clues)\b", t, re.I):
        return "fed-minutes-preview"
    return "fed-minutes"


def shared_fed_minutes(t):
    import shared_news_score
    return shared_news_score.has("fed_minutes", shared_news_score.normalize(t))


_cleanup_tariffs = cleanup

def cleanup(items, window_h=24.0):
    filtered = []
    for n in items or []:
        if isinstance(n, dict) and not special(n):
            t = title(n)
            # Komentarze w formie pytania nie są nową depeszą.
            question = "?" in t and not n.get("macro_actual") and int(n.get("impact") or 0) <= 2
            if question:
                _remember(n)
                continue
        filtered.append(n)
    result = _cleanup_tariffs(filtered, window_h=window_h)
    groups = []
    for i, n in enumerate(result):
        if not isinstance(n, dict) or special(n) or n.get("macro_actual"):
            continue
        k = fed_minutes_group(title(n))
        if not k:
            continue
        tm = _time(n)
        for g in groups:
            if g[0] == k and (tm is None or g[1] is None or abs((tm-g[1]).total_seconds()) <= window_h*3600):
                g[2].append(i)
                break
        else:
            groups.append((k, tm, [i]))

    import news_filter
    remove = set()
    for _, _, idx in groups:
        if len(idx) < 2:
            continue
        def priority(i):
            n = result[i]
            t = title(n)
            policy = bool(re.search(r"\b(?:rate hikes?|rate cuts?|hikes?|cuts? rates|hawkish|dovish)\b", t, re.I))
            directional = n.get("direction") in ("SPADKOWY", "WZROSTOWY")
            tm = _time(n)
            return (
                int(n.get("impact") or 0),
                int(policy),
                int(directional),
                int(not news_filter.is_aggregator(n)),
                -(tm.timestamp() if tm else 0),
            )
        best = max(idx, key=priority)
        for i in idx:
            if i != best:
                remove.add(i)
                _remember(result[i])
    return [n for i, n in enumerate(result) if i not in remove]

def _shipping(n):
    if not isinstance(n, dict) or special(n) or n.get("macro_actual"):
        return ""
    import news_shipping
    t = title(n)
    if BROAD.search(t):
        return ""
    return news_shipping.incident(t)


_cleanup_before_shipping = cleanup

def cleanup(items, window_h=24.0):
    result = _cleanup_before_shipping(items, window_h=window_h)
    import news_shipping
    import news_filter
    groups = []
    for i, n in enumerate(result):
        loc = _shipping(n)
        if not loc:
            continue
        t = title(n)
        original_loc = loc
        if loc in ("hormuz", "persian-gulf", "maritime"):
            loc = "gulf:" + ("mines" if re.search(r"\bmines?\b", t, re.I) else "other")
        n["direction"] = "SPADKOWY"
        n["sentiment_pl"] = "NIEKORZYSTNA"
        n["summary_pl"] = news_shipping.summary(original_loc, t)
        tm = _time(n)
        for g in groups:
            if g[0] == loc and tm is not None and g[1] is not None and abs((tm-g[1]).total_seconds()) <= min(window_h, 18.0 if loc.startswith("gulf:") else 12.0)*3600:
                g[2].append(i)
                break
        else:
            groups.append((loc, tm, [i]))
    remove = set()
    for _, _, idx in groups:
        if len(idx) < 2:
            continue
        def priority(i):
            n = result[i]
            tm = _time(n)
            t = title(n)
            vague = bool(re.search(r"report of incident|\bmissing\b", t, re.I))
            recap = bool(re.search(r"\b(?:over (?:the )?(?:past|last)|so far|in recent days)\b", t, re.I))
            gulf = _shipping(n) in ("hormuz", "persian-gulf", "maritime")
            if not gulf:
                return (int(not news_filter.is_aggregator(n)), tm.timestamp() if tm else 0)
            return (
                int(not recap),
                int(not vague),
                int(not news_filter.is_aggregator(n)),
                -tm.timestamp() if tm else 0,
            )
        best = max(idx, key=priority)
        for i in idx:
            if i != best:
                remove.add(i)
                _remember(result[i])
    return [n for i, n in enumerate(result) if i not in remove]


def anthropic_debut_story(t):
    """Dwie redakcje opisują ten sam pierwszy dzień Anthropic w Nasdaq-100."""
    t = str(t or "").replace("’", "'")
    if not re.search(r"\banthropic\b", t, re.I):
        return False
    if not re.search(r"nasdaq-?100", t, re.I):
        return False
    has_jump = bool(re.search(r"\b13\s*%", t))
    has_drop = bool(re.search(r"\b4[.,]2\s*%", t))
    return has_jump and has_drop


_cleanup_before_anthropic = cleanup


def cleanup(items, window_h=24.0):
    result = _cleanup_before_anthropic(items, window_h=window_h)
    idx = []
    for i, n in enumerate(result):
        if not isinstance(n, dict) or special(n):
            continue
        if anthropic_debut_story(title(n)) or anthropic_debut_story(n.get("title_pl") or ""):
            idx.append(i)
    if len(idx) < 2:
        return result

    def priority(i):
        n = result[i]
        pl = str(n.get("title_pl") or "").lower()
        clearer = int("wzros" in pl and "następnie" in pl)
        tm = _time(n)
        return (clearer, -(tm.timestamp() if tm else 0))

    best = max(idx, key=priority)
    remove = set()
    for i in idx:
        if i != best:
            remove.add(i)
            _remember(result[i])
    return [n for i, n in enumerate(result) if i not in remove]


_cleanup_before_sanctions = cleanup

def cleanup(items, window_h=24.0):
    result = _cleanup_before_sanctions(items, window_h=window_h)
    import news_cleanup_midday
    groups = []
    remove = set()
    for i, n in enumerate(result):
        if not isinstance(n, dict) or special(n) or n.get("macro_actual"):
            continue
        k = news_cleanup_midday.sanction_group(title(n))
        if not k:
            continue
        tm = _time(n)
        for g in groups:
            if g[0] == k and (tm is None or g[1] is None or abs((tm - g[1]).total_seconds()) <= window_h * 3600):
                # Zachowaj pierwszą wiadomość o tym samym wydarzeniu.
                remove.add(i) if (tm is None or g[1] is None or tm >= g[1]) else None
                if i not in remove:
                    previous = g[2]
                    remove.add(previous)
                    g[1], g[2] = tm, i
                break
        else:
            groups.append([k, tm, i])
    for i in remove:
        _remember(result[i])
    return [n for i, n in enumerate(result) if i not in remove]


_cleanup_before_evening = cleanup

def cleanup(items, window_h=24.0):
    import news_quality_evening
    result = _cleanup_before_evening(items, window_h=window_h)
    for n in result:
        if isinstance(n, dict):
            news_quality_evening.correct(n)
            if not special(n):
                import news_20270102
                news_20270102.correct(n)
    return news_quality_evening.dedupe_reactions(result)


_cleanup_before_periods = cleanup

def cleanup(items, window_h=24.0):
    import news_group_periods
    result = _cleanup_before_periods(items, window_h=window_h)
    result = news_group_periods.dedupe(result)
    for n in result:
        if isinstance(n, dict) and not special(n):
            for key in ("title_pl", "summary_pl"):
                if isinstance(n.get(key), str):
                    n[key] = news_group_periods.polish(title(n), n[key], headline=(key == "title_pl"))
    return result


_cleanup_before_durable = cleanup

def cleanup(items, window_h=24.0):
    result = _cleanup_before_durable(items, window_h=window_h)
    import news_durable
    # Czas życia publikacji jest sprawdzany w przebiegu aktualizacji, który zna jego czas.
    out = []
    for n in result:
        if isinstance(n, dict) and not special(n):
            t = title(n)
            for key in ("title_pl", "summary_pl"):
                if isinstance(n.get(key), str):
                    n[key] = news_durable.fix_translation(t, n[key], headline=(key == "title_pl"))
            if (news_durable.unclear_translation(n) and int(n.get("impact") or 0) < 4
                    and not news_durable.hard_event(t)):
                _remember(n)
                continue
        out.append(n)
    return out
