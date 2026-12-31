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

STABLE = {"cyber_sector_after_incident", "requested_sanctions_relief", "product_opinion_neutral"}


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
    generic = bool(re.match(r"(?:Ogólny opis ruchu rynku|Istotna wiadomość rynkowa|Wiadomość rynkowa|Opis z chwili publikacji)", summary))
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
    # Końcówki „FCX, N” i podobne to ucięte listy instrumentów dodane przez agregator.
    if re.search(r"\s[—–-]\s+[A-Z]{1,5}(?:,\s*[A-Z]{0,5})+\s*$", o):
        s = re.sub(r"\s+[—–-]\s+[A-Z]{1,5}(?:,\s*[A-Z]{0,5})+\s*$", "", s)
    return s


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
        hide = is_forum(n)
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
