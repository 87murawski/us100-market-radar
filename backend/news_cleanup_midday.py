"""Usuwanie wpisów forumowych, stałe oceny i poprawki polskich tłumaczeń."""
from __future__ import annotations
import re

LABELS = {"WZROSTOWY": "KORZYSTNA", "SPADKOWY": "NIEKORZYSTNA", "NEUTRALNY": "NEUTRALNA"}

FORUM_SOURCE = re.compile(
    r"(?:^|[/·|]\s*)(?:reddit|stocktwits|moomoo\s+(?:community|forum)|yahoo\s+answers|quora|4chan)(?:\s|$)|"
    r"\b(?:reddit\.com|stocktwits\.com)\b", re.I)
FORUM_URL = re.compile(
    r"(?:^|[/.])(?:reddit\.com|stocktwits\.com)/|"
    r"(?:moomoo|futunn|futu)\.com/(?:[a-z-]+/)?(?:community|post|posts|feed|feeds|sns)/|"
    r"tradingview\.com/(?:chart/[^/]+/[^/]+|ideas/)[^ ]*|"
    r"/(?:forums?|community/posts|forum-posts)/", re.I)
PAIRED_TICKER = re.compile(r"\$[^$\n]{1,70}\([A-Z0-9.-]{1,15}\)\s*\$", re.I)
GROUPED_TICKERS = re.compile(r"^\s*(?:\$[A-Za-z][A-Za-z0-9.]{0,14}\s*){3,}")
INFORMAL = re.compile(
    r"\b(?:seriously[,!]?\s+(?:bro|dude|guys)|come\s+on[,!]?\s+(?:bro|dude|guys)|"
    r"lmao+|lmfao+|wtf|ffs|to\s+the\s+moon+|diamond\s+hands|paper\s+hands|"
    r"why\s+do(?:es)?\s+you\s+(?:just\s+)?(?:drop|fall|dump)|"
    r"am\s+i\s+(?:cooked|screwed)|my\s+(?:yolo|stonks)|stonks|"
    r"poważnie[,!]?\s+bracie|no\s+dalej[,!]?\s+bracie)\b|"
    r"(?:^|[.!?]\s+)(?:bro|dude)[,!.?\s]", re.I)
PERSONAL = re.compile(
    r"^\s*(?:\$[^$]{1,80}\$\s*)+.*?\b(?:why\s+(?:do|does|is|are|did)|please|help|should\s+i|"
    r"i\s+(?:bought|lost|sold|hate)|my\s+(?:shares|portfolio|money)|lol|omg|"
    r"dlaczego|proszę|kupiłem|straciłem)\b", re.I)


def is_forum(n: dict) -> bool:
    if not isinstance(n, dict):
        return False
    source = str(n.get("source") or "").strip()
    url = str(n.get("url") or n.get("link") or "")
    if FORUM_SOURCE.search(source):
        return True
    # Nie odrzucaj zwykłych materiałów TradingView tylko na podstawie szkicu adresu.
    if url and re.search(
            r"(?:^|[/.])reddit\.com/|(?:^|[/.])stocktwits\.com/(?!news-articles/)|"
            r"(?:moomoo|futunn|futu)\.com/(?:[a-z-]+/)?(?:community|post|posts|feed|feeds|sns)/|"
            r"/(?:forums?|community/posts|forum-posts)/", url, re.I):
        return True
    for key in ("title_original", "title", "title_pl"):
        t = str(n.get(key) or "")
        if not t:
            continue
        if INFORMAL.search(t) or PERSONAL.search(t):
            return True
        # Moomoo otacza nazwy instrumentów znakami dolara. Zwykłe odnośniki finansowe
        # na końcu depeszy, np. "$GOOGL $ANT", nie są same w sobie wpisem forumowym.
        if PAIRED_TICKERS_START(t):
            return True
    return False


def PAIRED_TICKERS_START(t: str) -> bool:
    return bool(re.match(r"\s*\$[^$\n]{1,70}\([A-Z0-9.-]{1,15}\)\s*\$", t, re.I))


def matched(t: str):
    import shared_news_score as ss
    t = str(t or "").replace("’", "'")
    for r in ss.DATA.get("direction_overrides") or []:
        if r.get("start") and not re.search(r["start"], t, re.I):
            continue
        if not all(re.search(p, t, re.I) for p in r.get("require") or []):
            continue
        if any(re.search(p, t, re.I) for p in r.get("exclude") or []):
            continue
        if any(ss.has(k, t) for k in r.get("exclude_patterns") or [] if k in ss.R):
            continue
        if r.get("direction") in LABELS:
            return r
    return None


SUMMARIES = {
 "agreement_under_strain_20270102": "Zagrożenie dla istniejącego porozumienia zwiększa niepewność na rynkach, co jest niekorzystne dla US100.",
 "technology_export_restricted_20270102": "Ograniczenia dostępu do technologii zwiększają niepewność dla spółek technologicznych, co jest niekorzystne dla US100.",
 "announced_major_military_attack_20270102": "Eskalacja konfliktu zbrojnego zwiększa obawy inwestorów, co jest niekorzystne dla US100.",
 "ceasefire_broken": "Naruszenie lub zerwanie zawieszenia broni zwiększa ryzyko dla rynków i jest niekorzystne dla US100.",
 "ceasefire_existing_status": "Informacja o trwającym zawieszeniu broni nie jest nową deeskalacją i nie wskazuje kierunku dla US100.",
 "foreign_local_macro": "Dane gospodarcze spoza USA mają niewielkie znaczenie dla US100 i nie wskazują kierunku dla indeksu.",
 "macro_forecast_mixed": "To oczekiwania przed publikacją danych, a nie nowy odczyt; kierunek dla US100 pozostaje niepewny.",
 "period_posted_weak": "Słaby wynik rynku lub ważnej spółki w zakończonym okresie jest niekorzystny dla US100.",
 "period_ended_on_losing_streak": "Seria spadków na rynku akcji jest niekorzystna dla US100.",
 "events_send_us_equities_lower": "Spadek amerykańskich akcji i indeksów jest niekorzystny dla US100.",
 "news_jolts_us_markets": "Wiadomość pogorszyła nastroje inwestorów, co jest niekorzystne dla US100.",
 "megacap_dominance_weakens": "Słabnąca pozycja ważnej spółki technologicznej jest niekorzystna dla US100.",
 "mixed_crypto_equity_recap": "Różnokierunkowe wyniki różnych rynków są podsumowaniem bez jednoznacznego wpływu na US100.",
 "period_finish_weak_or_down": "Słabe zakończenie okresu na rynku akcji jest niekorzystne dla US100.",
 "period_finish_high": "Dobre zakończenie okresu na rynku akcji jest korzystne dla US100.",
 "market_losing_streak": "Seria spadków na rynku akcji jest niekorzystna dla US100.",
 "equity_down_from_peak": "Duży spadek akcji ważnej spółki od historycznego maksimum jest niekorzystny dla US100.",
 "inflation_not_cooling_fed_pressure": "Utrzymująca się inflacja zwiększa presję na Fed, co jest niekorzystne dla US100.",
 "tariff_criticism_foreign_government": "Komentarz krytykujący cła nie zmienia dotychczasowej polityki celnej i sam nie wskazuje kierunku dla US100.",
 "strike_deal_failed": "Trudności z zawarciem porozumienia zwiększają niepewność i są niekorzystne dla US100.",
 "strike_deal_positive": "Porozumienie między państwami może poprawić nastroje dla US100.",
 "oil_annual_recap": "Podsumowanie wcześniejszej zmiany cen ropy nie wskazuje obecnego kierunku US100.",
 "oil_futures_rise_us100": "Wzrost cen ropy zwiększa ryzyko inflacji i jest niekorzystny dla US100.",
 "oil_futures_fall_us100": "Tańsza ropa może ograniczyć presję inflacyjną, co jest korzystne dla US100.",
 "tariff_limited_or_unclear_scope": "Zmiana zakresu lub treści informacji o cłach nie wskazuje jednoznacznego kierunku dla US100.",
 "global_or_secondary_equity_decline": "Spadek lub osłabienie szerokiego rynku akcji jest niekorzystne dla US100.",
 "foreign_year_end_recap": "Podsumowanie rocznego wyniku zagranicznej giełdy nie wskazuje kierunku dla US100.",
 "cyber_sector_after_incident": "Incydenty dotyczące bezpieczeństwa są niekorzystne dla US100, nawet jeśli rosną akcje wąskiego sektora cyberbezpieczeństwa.",
 "requested_sanctions_relief": "To oczekiwanie lub apel o zniesienie sankcji, a nie decyzja; wiadomość nie wskazuje jednoznacznego kierunku dla US100.",
 "broad_market_slip_weaken": "Spadek szerokiego rynku akcji lub kontraktów jest niekorzystny dla US100.",
 "failed_santa_rally": "Zatrzymanie świątecznego rajdu w obliczu ceł, wojny i decyzji Fed jest niekorzystne dla US100.",
 "product_opinion_neutral": "To opinia o możliwości konkurowania modelu AI; nie wskazuje jednoznacznego kierunku dla US100.",
 "tariff_request_neutral": "Apel o zmianę ceł nie jest decyzją; kierunek dla US100 pozostaje niepewny.",
 "single_stock_reversal_then": "Podsumowanie wcześniejszych, przeciwnych ruchów jednej spółki; nie wskazuje obecnego kierunku US100.",
 "foreign_market_beats_wall_street": "Lepszy wynik zagranicznego rynku nie wskazuje jednoznacznego kierunku dla US100.",
 "unconfirmed_market_rebound_attempt": "Próba odbicia nie potwierdza zmiany kierunku dla US100.",
 "oil_rebound_geopolitical_risk": "Wzrost cen ropy w związku z napięciem geopolitycznym jest niekorzystny dla US100.",
 "commodity_tariff_local_gains": "Nowe cła na surowce są niekorzystne dla US100, nawet jeśli rosną ceny surowca lub niektórych spółek.",
}

STABLE = {"agreement_under_strain_20270102", "technology_export_restricted_20270102", "announced_major_military_attack_20270102", "ceasefire_broken", "ceasefire_existing_status", "foreign_local_macro", "macro_forecast_mixed", "period_posted_weak", "period_ended_on_losing_streak", "events_send_us_equities_lower", "news_jolts_us_markets", "megacap_dominance_weakens", "mixed_crypto_equity_recap", "period_finish_weak_or_down", "period_finish_high", "market_losing_streak", "equity_down_from_peak", "inflation_not_cooling_fed_pressure", "tariff_criticism_foreign_government", "strike_deal_failed", "strike_deal_positive", "oil_annual_recap", "oil_futures_rise_us100", "oil_futures_fall_us100", "tariff_limited_or_unclear_scope", "global_or_secondary_equity_decline", "foreign_year_end_recap", "cyber_sector_after_incident", "requested_sanctions_relief", "product_opinion_neutral"}


def apply_direction(n: dict, *, quality: bool = False) -> bool:
    if not isinstance(n, dict) or n.get("synthetic") or n.get("macro_actual"):
        return False
    if str(n.get("id") or "").startswith("cal_rem_"):
        return False
    if n.get("stale_duplicate_push") or (n.get("no_push") and n.get("correction_note")):
        return False
    t = str(n.get("title_original") or n.get("title") or n.get("title_pl") or "")
    r = matched(t)
    if not r or r.get("name") not in SUMMARIES:
        return False
    name, d = r["name"], r["direction"]
    if name not in STABLE:
        # Pozostałe reguły ujednolicają publikację, ale pozostawiają dotychczasowe
        # oznaczenia sprzeczności szerokiego rynku z bieżącym ruchem.
        if n.get("market_contradiction"):
            return False
        if quality:
            return False
    else:
        n.pop("market_contradiction", None)

    import summary_consistency
    changed = n.get("direction") != d
    n["direction"] = d
    n["sentiment_pl"] = LABELS[d]
    summary = str(n.get("summary_pl") or "")
    effects = summary_consistency.assertions(summary)
    generic = bool(re.match(r"(?:Ogólny opis ruchu rynku|Istotna wiadomość rynkowa|Wiadomość rynkowa|Opis z chwili publikacji|Informacja makroekonomiczna)", summary))
    consistent = effects == {d}
    if consistent and not summary_consistency.conflict(n):
        return name in STABLE
    if changed or not summary or summary_consistency.conflict(n) or (effects and effects != {d}):
        n["summary_pl"] = SUMMARIES[name]
    elif name in STABLE and generic:
        n["summary_pl"] = SUMMARIES[name]
    return name in STABLE


def polish(original: str, text: str) -> str:
    if not isinstance(text, str) or not text:
        return text
    o = str(original or "")
    s = text
    s = re.sub(r"\bniepeurmość\b", "niepewność", s)
    if re.search(r"\bIRGC\b", o):
        s = re.sub(r"\bKGhIR\b", "IRGC", s)
    if re.search(r"\banthropic\b", o, re.I):
        # Nazwa firmy bywała tłumaczona jako przymiotnik „antropiczny”.
        s = re.sub(r"\bGoogle\s+(?:i|,|oraz)\s+(?:incydenty\s+)?antropiczn\w*",
                   "incydenty w Google i Anthropic", s, flags=re.I)
        s = re.sub(r"\bGoogle\s+(?:i|,)\s+firma\s+Anthropic\b", "Google i Anthropic", s)
        inc = re.compile(r"\b(incydent(?:y|u|ów|om|ami|ach|em|owi)?|atak\w*|wyciek\w*|włamani\w*|model\w*|problem\w*)\s+antropiczn\w*", re.I)
        s = inc.sub(lambda m: m.group(1) + " w firmie Anthropic"
                    if m.group(1).lower().startswith(("incydent","wyciek","włama","problem"))
                    else m.group(1) + " firmy Anthropic", s)
        s = re.sub(r"\bantropiczn(?:y|a|e|ych|ym|ymi|ego|ej|ą|emu)\b", "firmy Anthropic", s, flags=re.I)
        s = re.sub(r"\bantropic\b", "Anthropic", s, flags=re.I)
        s = re.sub(r"^incydenty w Google i Anthropic", "Incydenty w Google i Anthropic", s)
        s = re.sub(r"\b(gdy|kiedy|ponieważ|bo)\s+incydenty w Google i Anthropic\b",
                   r"\1 incydenty w Google i Anthropic", s)

    s = re.sub(r"\bz\s+otwart(?:ą|ymi)\s+wag(?:ą|ami)\b",
               lambda m: "z otwartymi wagami", s, flags=re.I)
    s = re.sub(r"\bmodel(\w*)\s+z\s+otwartymi\s+wagami\b", r"model\1 o otwartych wagach", s, flags=re.I)
    s = re.sub(r"\bropy\s+(drożeje|tanieje|rośnie|spada|zyskuje|traci)\b", r"ropa \1", s)
    s = re.sub(r"\bspółek\s+dużych\s+spółek\b", "dużych spółek", s, flags=re.I)
    s = re.sub(r"\bakcji\s+spółek\s+dużych\s+spółek\b", "akcji dużych spółek", s)
    s = re.sub(r"kosztem Nvidias", "kosztem Nvidii", s)
    s = re.sub(r"\bETF Nvidii i Chipa\b", "ETF-u Nvidii i sektora chipów", s)
    s = re.sub(r"\bETF-u Nvidii i Chipa\b", "ETF-u Nvidii i sektora chipów", s)
    if re.search(r"willing and serious", o, re.I):
        s = re.sub(r"jeśli USA będą poważne", "jeśli USA są gotowe i poważnie podchodzą do rozmów", s)
    s = fix_stock_translation(o, s)
    import news_quality_evening
    s = news_quality_evening.polish(o, s)
    # Końcówki „FCX, N” i podobne to ucięte listy instrumentów dodane przez agregator.
    if re.search(r"\s[—–-]\s+[A-Z]{1,5}(?:,\s*[A-Z]{0,5})+\s*$", o):
        s = re.sub(r"\s+[—–-]\s+[A-Z]{1,5}(?:,\s*[A-Z]{0,5})+\s*$", "", s)
    return s


# Rozróżnienie akcji spółek od fizycznych zapasów surowców.
_EQUITY_MOVE = (
    r"(?:surg(?:e|es|ed|ing)|soar(?:s|ed|ing)?|rall(?:y|ies|ied|ying)|jump(?:s|ed|ing)?|"
    r"fall(?:s|ing)?|fell|drop(?:s|ped|ping)?|slump(?:s|ed|ing)?|plung(?:e|es|ed|ing)|"
    r"tumbl(?:e|es|ed|ing)|rebound(?:s|ed|ing)?|struggl(?:e|es|ed|ing)|slid(?:e|es|ing)|"
    r"clos(?:e|es|ed|ing)|end(?:s|ed|ing)?|r(?:ise|ises|ose|ising)|gain(?:s|ed|ing)?|"
    r"lower|higher|lowered|sell[- ]?off|climb(?:s|ed|ing)?)"
)
_SECTORS = [
    (r"copper", r"miedzi", "spółek miedziowych"),
    (r"(?:chip|semiconductor)", r"(?:chipów|półprzewodników)", "producentów chipów"),
    (r"rare[ -]earth", r"metali ziem rzadkich", "spółek z sektora metali ziem rzadkich"),
    (r"(?:tech|technology)", r"technologiczn\w*", "spółek technologicznych"),
]
_PL_SECTOR_ADJ = {
    "indyjskie": "indyjskich", "indyjskich": "indyjskich",
    "chińskie": "chińskich", "chińskich": "chińskich",
    "amerykańskie": "amerykańskich", "amerykańskich": "amerykańskich",
    "kanadyjskie": "kanadyjskich", "kanadyjskich": "kanadyjskich",
    "europejskie": "europejskich", "europejskich": "europejskich",
    "azjatyckie": "azjatyckich", "azjatyckich": "azjatyckich",
    "japońskie": "japońskich", "japońskich": "japońskich",
    "australijskie": "australijskich", "australijskich": "australijskich",
    "globalne": "globalnych", "globalnych": "globalnych",
}
_SHARE_CASES = {
    "zapasy": "akcje", "zapasów": "akcji", "zapasom": "akcjom",
    "zapasami": "akcjami", "zapasach": "akcjach", "zapas": "akcje",
}
_INVENTORY = re.compile(
    r"\b(?:inventor\w*|warehous\w*|lme|shfe|comex|eia|barrels?|tonnes?|tons?|"
    r"stockpil\w*|reserves?|storage|supplies|supply|missiles?|ammunition|weapons?)\b", re.I)


def _case(src, dst):
    return dst[:1].upper() + dst[1:] if src[:1].isupper() else dst


def fix_stock_translation(o, s):
    if not o or not s:
        return s
    o = str(o).replace("’", "'")
    for en, pl, company in (
        ("iran", "Iranu", "Iranu"),
        ("cuba", "Kuby", "Kuby"),
        ("china", "Chin", "Chin"),
        ("russia", "Rosji", "Rosji"),
    ):
        if re.search(r"\b" + en + r"\s+(?:worries|fears|concerns)\b", o, re.I) and not re.search(
                r"\b" + en + r"(?:'s)?\s+(?:says|said|has|express\w*)\b", o, re.I):
            prep = "w sprawie " + pl
            forms = {
                "obawy": "obawy " + prep, "obaw": "obaw " + prep,
                "obawom": "obaw " + prep, "obawami": "obawami " + prep,
                "obawa": "obawa " + prep,
            }
            def repl(m):
                word = m.group(1).lower()
                out = forms[word]
                return _case(m.group(1), out)
            s = re.sub(r"\b(obawy|obaw|obawami|obawa)[\s\u00a0]+" + pl + r"\b", repl, s, flags=re.I)

    if re.search(r"\bBOK\b", o) and re.search(r"\b(?:rates?|inflation|hike|cut|policy|monetary|won)\b", o, re.I):
        s = re.sub(r"^BOK\b", "Bank Korei (BOK)", s) if "Bank Korei" not in s and "Banku Korei" not in s else s

    if re.search(r"\bcontinu(?:ed|ing|ous)\s+(?:jobless\s+|unemployment\s+)?claims\b", o, re.I) and not re.search(r"\binitial\b", o, re.I):
        s = s.replace("Wnioski o zasiłek dla bezrobotnych (USA)", "Osoby nadal pobierające zasiłek dla bezrobotnych (USA)")

    if not re.search(r"(?:s)?zapas", s, re.I) and not re.search(r"\bzapas", s, re.I):
        return s
    if _INVENTORY.search(o):
        return s

    for en, pl, company in _SECTORS:
        if not re.search(r"\b" + en + r"\s+stocks\b", o, re.I):
            continue
        equity = re.search(
            r"\b" + en + r"\s+stocks\s+(?:(?:continue|continued|also|mostly|sharply)\s+)?"
            r"(?:surg\w*|soar\w*|rall\w*|jump\w*|fell|fall\w*|plung\w*|tumbl\w*|"
            r"rebound\w*|struggl\w*|slump\w*|rally|sell\s+off|slid\w*|ris(?:e|es|ing)|rose|"
            r"gain\w*|drop\w*|lower|higher|climb\w*)\b|"
            r"\b(?:surge|rally|sell[- ]?off|gains?|losses|drop|fall)\s+in\s+(?:\w+\s+)?" + en + r"\s+stocks\b|"
            r"\b" + en + r"\s+stocks\b", o, re.I)
        if not equity:
            continue
        # Unikaj fizycznych zapasów miedzi, jeśli nagłówek dotyczy samego metalu.
        if en == "copper" and re.search(r"\bcopper\s+prices?\b", o, re.I) and not re.search(
                r"\b(?:shares|stock futures|pre[- ]?market|investors|wall street)\b", o, re.I):
            continue
        if en == "copper" and re.search(r"\blifts?\s+(?:metal|copper)\s+prices\b", o, re.I):
            continue

        adj = "|".join(sorted(_PL_SECTOR_ADJ, key=len, reverse=True))
        pattern = re.compile(
            r"\b(?:(?P<adj>" + adj + r")[\s\u00a0]+)?(?P<stock>zapasy|zapasów|zapasom|zapasami|zapasach)"
            r"[\s\u00a0]+(?:" + pl + r")\b", re.I)
        def replace_sector(m):
            word = _SHARE_CASES[m.group("stock").lower()]
            a = m.group("adj")
            if a:
                # "spółek miedziowych" -> "indyjskich spółek miedziowych"
                return _case(m.group(0), word + " " + _PL_SECTOR_ADJ[a.lower()] + " " + company)
            return _case(m.group(0), word + " " + company)
        s = pattern.sub(replace_sector, s)

    if re.search(r"(?:^|[,;:]\s*|\b(?:as|and|while|but|after|amid)\s+)(?:(?:us|u\.s\.|american|global|world|european|asian)\s+)?stocks\s+"
                 + _EQUITY_MOVE + r"\b", o, re.I):
        def bare(m):
            return _case(m.group(0), "akcje")
        commodity = re.search(r"\b(?:oil|crude|gas|gasoline|fuel|distillate|copper|wheat|corn|food)\s+stocks\b", o, re.I)
        if not commodity:
          s = re.sub(
            r"(?<![\w])zapasy(?=[\s\u00a0]+(?:borykają|zmagają|spadają|rosną|tracą|zyskują|obniżają|odbijają|"
            r"słabną|kończą|zamykają|spadły|wzrosły|straciły|zyskały|mają\s+trudności)\b)",
            bare, s, flags=re.I)
        s = re.sub(r"\bakcje\s+borykają\s+się\s+z\s+trudnościami\b", "akcje mają trudności", s, flags=re.I)
    return s


FOREIGN_YEAR_RECAP = re.compile(
    r"^\s*(?:(?:financialjuice|breaking|update)\s*:\s*)*"
    r"(?:canada|canadian|india|indian|japan|japanese|korea|korean|australia|australian|"
    r"brazil|brazilian|mexico|mexican|britain|british|ftse(?:\s+100)?|nikkei(?:\s+225)?|"
    r"kospi|tsx|sensex|nifty|hang\s+seng|dax|stoxx(?:\s+600)?)"
    r"\s+(?:(?:stock|equity|share)\s+)?(?:futures|stocks|shares|equities|markets?)\s+"
    r"(?:(?:end|ended|close|closed|are|is|remain|remains|open|opens)\s+)?"
    r"(?:flat|unchanged|steady|little changed)\b.*\bannual\s+(?:gain|gains|loss|losses|rise|return)\b"
    r"|^\s*kontrakty\s+futures\s+na\s+kanadyjskie\s+akcje\s+bez\s+zmian\b.*\bzamykają\s+rok\b",
    re.I)


def is_foreign_year_recap(n):
    if not isinstance(n, dict):
        return False
    t = str(n.get("title_original") or n.get("title") or n.get("title_pl") or "").replace("’", "'")
    if not FOREIGN_YEAR_RECAP.search(t):
        return False
    # Zachowaj wiadomość, która opisuje również ważne zdarzenie dla rynku USA.
    return not re.search(
        r"\b(?:wall\s+street|nasdaq|s&p(?:\s*500)?|fed|federal\s+reserve|us|u\.s\.|usa|"
        r"american|trump|tariffs?|war|crash\w*|plung\w*|nvidia|amerykańsk\w*|cła|ceł)\b", t, re.I)



def sanction_group(t: str) -> str:
    t = str(t or "").replace("’", "'").lower()
    if not re.search(r"\bsanctions?\b|\bsankcj\w*", t):
        return ""
    if re.match(r"\s*(?:wall street|nasdaq|s&p|dow|stocks|stock futures|us stocks|futures)\b", t):
        return ""
    if re.search(r"\b(?:refuses?|refused|rejects?|rejected|will not|won't|denies|odmawia\w*)\b", t):
        stage = "refused"
    elif re.search(r"\b(?:expects?|expected|says|said|must|should|urges?|asks?|calls?|hopes?|wants?|seeks?|requests?|demands?|may|might|could|would|oczekuj\w*|twierdzi|apeluj\w*|domaga\w*|chce|liczy)\b", t):
        stage = "expected"
    else:
        stage = "decision"
    lift = re.search(
        r"\b(?:lift\w*|remov\w*|eas\w*|end\w*|repeal\w*)\b.{0,45}\bsanctions?\b|"
        r"\bsanctions?\b.{0,35}\b(?:lifted|removed|eased)\b|"
        r"\b(?:znieś\w*|znieść|znos\w*|znies\w*|uchyl\w*)\b.{0,45}\bsankcj\w*", t)
    if not lift:
        return ""
    countries = [
        ("turkey", r"\b(?:turkey|türkiye|turkiye|turkish|ankara|erdogan|turcj\w*|turcja|tureck\w*)\b"),
        ("iran", r"\b(?:iran\w*|iranian)\b"),
        ("russia", r"\b(?:russia|russian|rosj\w*|moskw\w*)\b"),
        ("china", r"\b(?:china|chinese|chin\w*)\b"),
        ("cuba", r"\b(?:cuba|cuban|kub\w*)\b"),
        ("venezuela", r"\b(?:venezuela\w*|wenezuel\w*)\b"),
        ("india", r"\b(?:india|indian|indie|indii)\b"),
        ("north korea", r"\bnorth korea\w*"),
    ]
    # Rosyjskie pochodzenie uzbrojenia nie oznacza, że chodzi o sankcje na Rosję.
    cleaned = re.sub(r"\b(?:russian[ -]made|rosyjsk\w*)\s+s[ -]?400\w*", "s-400", t)
    found = [k for k, p in countries if re.search(p, cleaned)]
    if len(found) != 1:
        return ""
    return "sanctions-relief|" + found[0] + "|" + stage


def stored_phone_suppressions(stored, current, now):
    """Ukryj na telefonie także wcześniej zapisane wpisy, których nie ma już w kanałach RSS."""
    import news_events as ne
    out = {}
    visible = [n for n in current or [] if isinstance(n, dict)]
    titles = {ne.title(n) for n in visible}
    for n in stored or []:
        if not isinstance(n, dict) or ne.special(n):
            continue
        t = ne.title(n)
        tm = ne._time(n)
        if not t or t in titles or tm is None:
            continue
        age = (now - tm).total_seconds()
        if age > 24 * 3600:
            continue
        hide = is_forum(n) or is_foreign_year_recap(n)
        group = sanction_group(t)
        if group and not hide:
            for shown in visible:
                st = ne._time(shown)
                if group == sanction_group(ne.title(shown)) and st is not None and abs((tm-st).total_seconds()) <= 24*3600:
                    hide = True
                    break
        if hide:
            out[t] = tm.isoformat()
    return out
