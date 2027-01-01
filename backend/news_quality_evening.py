"""Ogólne reguły wyboru ważnych wiadomości, tłumaczenia i łączenia opisów tych samych tematów."""
from __future__ import annotations

import re
from zoneinfo import ZoneInfo

def rx(p):
    return re.compile(p, re.I)

UP, DOWN, NEUTRAL = "WZROSTOWY", "SPADKOWY", "NEUTRALNY"
LABELS = {UP: "KORZYSTNA", DOWN: "NIEKORZYSTNA", NEUTRAL: "NEUTRALNA"}

def norm(t):
    t = str(t or "").replace("’", "'").replace("‘", "'")
    t = re.sub(r"^\s*(?:(?:financialjuice|breaking|update|snapshot)\s*:\s*)+", "", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()

MEGA = (
    r"nvidia|nvda|apple|aapl|microsoft|msft|alphabet|google|amazon|amzn|meta|tesla|"
    r"broadcom|tsmc|taiwan semiconductor|amd|micron"
)
US_BROAD = rx(
    r"\b(?:wall street|wall st\b|nasdaq|s&p(?: 500)?|dow(?: jones)?|"
    r"(?:us|u\.s\.|american) (?:stock\w*|markets?|futures|equities)|stock futures)\b"
)
MARKET_START = r"(?:(?:us|u\.s\.|american|world|global|stock|equity|tech|ai|index|nasdaq|s&p(?:[- ]500)?|dow(?: jones)?)[, ]+)*"
DOWN_WORDS = (
    r"fall\w*|fell|drop\w*|slid\w*|slip\w*|sink\w*|sank|plung\w*|tumbl\w*|declin\w*|"
    r"lower|los(?:e|es|ing)|slump\w*|stumbl\w*|struggle\w*|retreat\w*|sell[- ]?off|"
    r"weakest|weak|dip\w*|down|falls|shed\w*|extend\w* losses|under pressure|faces? .{0,15}pressure"
)
UP_WORDS = (
    r"ris(?:e|es|en|ing)|rose|gain\w*|jump\w*|rall(?:y|ies|ied|ying)|rebound\w*|"
    r"higher|surg\w*|soar\w*|climb\w*|advanc\w*|recover\w*|up"
)
MARKET_NOUN = r"(?:stocks|stock market|stock futures|futures|nasdaq(?:[- ]100)?|s&p(?: 500)?|dow(?: jones)?|wall street|wall st\.?|equities|markets|stock indices|equity futures)"

def market_move(t):
    """Kierunek wyraźnie opisany jako ruch szerokiego rynku akcji."""
    t = norm(t).lower()
    t = re.sub(r"^(?:global markets|stocks|stock market today)\s*[-:]\s*", "", t)
    # Pierwszy człon nagłówka: Wall Street Ends 2026 Lower...
    m = re.match(
        r"^(?:(?:early|late|premarket|after-hours)\s+)?(?:(?:the)\s+)?"
        r"(?:(?:us|u\.s\.|american|world|global|worldwide)\s+)?"
        + MARKET_NOUN +
        r"(?:(?:\s*,\s*|\s+and\s+)" + MARKET_NOUN + r")?\s+(.*)$", t)
    if m:
        rest = m.group(1)
        rest = re.split(r";|\s+(?:as|after|amid|before|ahead|because|despite|while|on report)\s+", rest, maxsplit=1)[0]
        if re.match(r"(?:strive\w*|try\w*|attempt\w*) to\b", rest):
            return ""
        if re.search(r"\b(?:mixed|little changed|flat|steady)\b", rest):
            return NEUTRAL
        # "bids farewell to 2026 with losses despite annual gains"
        if re.search(r"\bwith (?:\w+ )?losses\b|\bin (?:the )?red\b", rest):
            return DOWN
        if re.search(r"\bwith (?:\w+ )?gains\b|\bin (?:the )?green\b", rest):
            return UP
        clause = re.split(r"\bdespite\b", rest)[0]
        d = re.search(r"\b(?:" + DOWN_WORDS + r")\b", clause)
        u = re.search(r"\b(?:" + UP_WORDS + r")\b", clause)
        if d and u:
            return DOWN if d.start() < u.start() else UP
        if d:
            return DOWN
        if u:
            return UP
    m2 = re.search(
        r"(?:^|[,;:]\s*|\bas\s+|\bwhile\s+|\band\s+)"
        r"(?:(?:us|u\.s\.|american|world|global)\s+)?" + MARKET_NOUN +
        r"\s+(.*)$", t)
    if m2:
        rest = re.split(r"[,;]|\s+(?:as|after|amid|before|ahead|while)\s+", m2.group(1))[0]
        d = re.match(r"(?:(?:are|is|also|further|sharply|turn|turns)\s+)*(?:" + DOWN_WORDS + r")\b", rest)
        u = re.match(r"(?:(?:are|is|also|further|sharply|turn|turns)\s+)*(?:" + UP_WORDS + r")\b", rest)
        if d:
            return DOWN
        if u:
            return UP
        if re.match(r"(?:end|ends|ended|close|closes|closed|finish|finishes)\b.{0,45}\b(?:lower|down|losses)\b", rest):
            return DOWN
        if re.match(r"(?:end|ends|ended|close|closes|closed|finish|finishes)\b.{0,45}\b(?:higher|up|gains)\b", rest):
            return UP
    return ""


PORTFOLIO = rx(
    r"\b13[- ]?f\b|"
    r"\b(?:bought|buys|purchases?|purchased|sells?|sold|acquires?|acquired|dumps?|dumped|"
    r"disposes? of|disposed of|purchases an additional)\s+(?:an?\s+)?(?:additional\s+)?"
    r"(?:[\d,.]+\s*(?:million|thousand|k|m)?\s+)?(?:common\s+)?shares\b.{0,80}\b(?:of|in)\b|"
    r"\b(?:buys|sells|sold|bought|acquires|acquired|dumps|dumped)\s+\$[\d.,]+\s*"
    r"(?:million|billion|thousand|[kmb])?\s+(?:worth\s+)?(?:of\s+|in\s+)?|"
    r"\b(?:trims?|trimmed|reduces?|reduced|cuts?|boosts?|boosted|raises?|raised|increases?|increased|"
    r"grows?|grew|lifts?|lifted|lowers?|lowered|decreases?|decreased|buys?|sells?|sold|acquires?|acquired|"
    r"takes?|took|opens?|opened|initiates?|initiated|builds?|built|exits?|exited|has|holds|owns|reports?|"
    r"discloses?|disclosed)\s+(?:(?:its|his|her|their|a|an|the|new|large|small|major|substantial)\s+)*"
    r"(?:\$[\d.,]+\s*(?:million|billion|thousand|[kmb])?\s+)?(?:stock\s+|share\s+)?"
    r"(?:position|stake|holdings?|investment)\s+(?:in|of)\b|"
    r"\b(?:sells?|sold|buys?|bought)\s+(?:\w+\s+){0,3}(?:stake|holdings)\b|"
    r"\b(?:exits?|exited|exit from|sold out of|sells out of)\b.{0,110}"
    r"(?:\([A-Z]{1,6}\)|following (?:strong |big |solid |record )?gains?|after (?:strong |big )?gains?)|"
    r"\b(?:exits?|exited)\s+(?:its\s+)?(?:position|stake|holdings)\b|"
    r"\b(?:insiders?|director|executive|ceo|cfo)\b.{0,55}\b(?:sells?|sold|buys?|bought)\b.{0,40}\b(?:shares|stock)\b|"
    r"\b(?:form 4|insider (?:buy|buys|buying|sell|selling|sale|sales|trading|transactions?))\b|"
    r"\b(?:gives? away|gave away|gifts?|gifted|donates?|donated)\b.{0,100}\b(?:stocks?|shares)\b|"
    r"\b(?:stocks?|shares)\b.{0,60}\b(?:gift|donation)\b.{0,30}\bfoundation\b|"
    r"\b(?:sprzedał\w*|kupił\w*|zmniejszył\w*|zwiększył\w*)\b.{0,60}\b(?:pakiet akcji|udział w)\b"
)
STRATEGIC = rx(
    r"\b(?:government|white house|u\.s\.|us|treasury|congress)\b.{0,45}\b(?:takes?|took|acquires?|takes a|buys?)\b.{0,30}\b(?:stake|shares)\b|"
    r"\b(?:merger|takeover|hostile bid|acquires? .{0,50}\bfor \$)|"
    r"\bbuyback\b|\brepurchase program\b"
)

ADVICE = rx(
    r"^\s*(?:your|you're|you can|you should|don't|do not|never)\b.*"
    r"\b(?:stocks?|shares|portfolio|invest\w*|etfs?|money|nvidia|apple|microsoft|ai|market)\b|"
    r"\byour\b.{0,35}\b(?:stocks?|shares|portfolio|investments?|401\(?k\)?|ira)\b|"
    r"\b(?:my|our)\s+(?:top|favorite|favourite|biggest|largest|best|next|only)?\s*"
    r"(?:stock|stocks|holding|holdings|pick|picks|investment|investments|bet|bets)\b|"
    r"\bthis\s+(?:stock|etf|fund|company|ai stock|chip stock|investment)\b|"
    r"\b(?:stocks?|etfs?)\s+(?:i'm|i am|i'd|investors are)\s+(?:buying|selling|holding|watching)\b|"
    r"\b(?:bull and bear case|bull case|bear case|technical indicators|technical analysis|death cross|golden cross|key options level|"
    r"support and resistance|pre[- ]?market movers|after[- ]hours movers|stock movers)\b|"
    r"\b(?:sees|expects|predicts|forecasts|targets)\b.{0,70}\b(?:stock|shares|price)\b.{0,30}\$\d|"
    r"\b(?:upgrades?|downgrades?|initiates? coverage|reiterates?)\b.{0,80}\b(?:buy|sell|hold|outperform|overweight|underweight|neutral|rating)\b|"
    r"\b(?:stock|shares)\b.{0,45}\b(?:upgraded|downgraded|price target)\b|"
    r"\b(?:retiring|retirement)\b.{0,80}\b(?:shares|stocks?|invest\w*)\b|"
    r"^\s*(?:video|watch|podcast|quiz|photos)\s*:|"
    r"\bwhat(?:'s| is) moving (?:the )?(?:markets|stocks)\b|"
    r"\bcould face further\b.{0,60}\b(?:declines|gains|losses)\b|"
    r"\b(?:expects|predicts|forecasts)\b.{0,60}\b(?:s&p|nasdaq|dow)\b.{0,40}\b(?:decline|rise|fall|reach|hit)\b|"
    r"\b(?:stock|shares)\s+(?:crushes|crushed|beats|outperforms|tops)\b.{0,80}\b(?:in|this)\s+(?:20\d\d|year)\b|"
    r"\bp/e\b.{0,50}\b(?:this year|fell|rose)\b|"
    r"\bwarning for\s+\w+\s*:|"
    r"\b(?:still|now)\s+(?:a\s+)?(?:safe|cheap|good)\s+(?:stock|buy)\b"
)

FOREIGN_CB = rx(
    r"\b(?:bok|bank of korea|korea's central bank|korean central bank|"
    r"bank of canada|boc|reserve bank of (?:australia|india|new zealand|south africa)|"
    r"rba|rbi|rbnz|swiss national bank|snb|swiss central bank|"
    r"bank of (?:england|israel|thailand|russia|japan|mexico)|"
    r"central bank of (?:turkey|türkiye|brazil|russia|nigeria|egypt|chile|argentina|ireland|iceland|taiwan)|"
    r"(?:turkish|brazilian|mexican|russian|indian|indonesian|nigerian|chilean|swedish|norwegian|"
    r"polish|hungarian|czech|thai|philippine|egyptian|argentin\w*) central bank|"
    r"bank indonesia|banxico|riksbank|norges bank|national bank of poland|nbp|"
    r"european central bank|ecb|people's bank of china|pboc|boj|saudi central bank|sama central bank)\b|"
    r"\b(?:bank korei|banku korei|bank kanady|banku kanady|bank anglii|banku anglii|"
    r"bank japonii|banku japonii|bank centralny turcji)\b"
)
FOREIGN_CB_MONETARY = rx(
    r"\b(?:rates?|inflation|hikes?|cuts?|monetary|policy|economy|economic|gdp|growth|"
    r"yields?|currency|won|yen|dollar|stimulus|lending|bonds?|decision|minutes|hold|holds)\b|"
    r"stóp|stopy|inflacj|podwyż|obniż|polityk"
)
US_POLICY = rx(
    r"\b(?:fed|fomc|federal reserve|powell|warsh)\b|"
    r"\b(?:wall street|wall st\.?|nasdaq|s&p 500)\b|"
    r"\b(?:us|u\.s\.) (?:stocks|stock futures|markets|equities|treasur\w*)\b"
)

COUNTRY = (
    r"canada|canadian|india|indian|japan|japanese|korea|korean|south korea|south korean|"
    r"australia|australian|brazil|brazilian|mexico|mexican|britain|british|uk|"
    r"nigeria|nigerian|indonesia|indonesian|vietnam|vietnamese|thailand|thai|"
    r"chile|chilean|peru|peruvian|argentina|argentine|turkey|turkish|"
    r"germany|german|france|french|italy|italian|spain|spanish|poland|polish|"
    r"sweden|swedish|norway|norwegian|denmark|danish|finland|finnish|"
    r"saudi|saudi arabia|south africa|south african|pakistan|pakistani|bangladesh|"
    r"philippines|philippine|malaysia|malaysian|egypt|egyptian|kenya|kenyan|"
    r"colombia|colombian|new zealand|switzerland|swiss|ireland|irish|portugal|"
    r"kanada|kanady|kanadyjsk\w*|indie|indyjsk\w*|nigeryjsk\w*"
)
FOREIGN_EXPORTS = rx(
    r"^\s*(?:" + COUNTRY + r")(?:'s)?\b.{0,100}"
    r"\b(?:exports?|exporters?|exporting|imports?|importers?|trade deficit|trade surplus|"
    r"farmers?|manufacturers?|smes|small businesses|businesses|farm|wine|seafood|lumber|farming)\b|"
    r"^\s*(?:" + COUNTRY + r")(?:'s)?\b.{0,45}\b(?:eksport\w*|importer\w*|rolni\w*)\b|"
    r"^\s*(?:" + COUNTRY + r")(?:'s)?\b.{0,60}\b(?:vows? to|seeks? to|plans? to)\s+"
    r"(?:raise|express)\s+(?:concerns|objections)\b"
)
NEW_DECISION = rx(
    r"\b(?:imposes?|imposed|announces?|announced|slaps?|slapped|signs?|signed|"
    r"suspends?|suspended|lifts?|lifted|removes?|removed|bans?|banned|"
    r"retaliat\w*|reaches?|reached|agrees?|agreed|stops? exports?|halts? exports?|"
    r"export ban|export curbs?|cuts? off)\b"
)

FOREIGN_MARKET_STORY = rx(
    r"\b(?:saudi|indian|canadian|australian|nigerian|indonesian|brazilian|korean|south korean|"
    r"thai|malaysian|pakistani|turkish|egyptian|mexican|south african|vietnamese)\s+"
    r"(?:stock market|stock exchange|stocks|shares|equities|market)\b|"
    r"\b(?:tasi|tsx|sensex|nifty|kospi|asx)\b"
)

MINOR_COMPANY = rx(
    r"\b(?:seen|expected|poised|likely)\s+(?:keeping|to keep|remaining|to remain)\b.{0,50}\b(?:stocks|shares)\b|"
    r"\bbutterfly effect\b|"
    r"\bwhat changes\b.{0,25}\b(?:today|tomorrow|monday|tuesday|wednesday|thursday|friday|next)\b|"
    r"\bquarterly results give no count\b|"
    r"\b(?:stock|shares)\b.{0,20}\b(?:ties|links)\s+(?:rebounds?|jumps?|falls?)\b"
)

UNRELATED = rx(
    r"\b(?:death bets|terrorism bets|war and death contracts|prediction markets?)\b|"
    r"\b(?:missile stocks?|ammunition stocks?)\s+(?:run|running|ran)\s+low\b|"
    r"\b(?:armed military vehicles seen)\b"
)

def noise_reason(title):
    t = norm(title)
    if not t:
        return ""
    import news_relevance_20270101
    recent_noise = news_relevance_20270101.noise(t)
    if recent_noise:
        return recent_noise

    # Nie zmieniaj konkretnych odczytów makro USA.
    if re.search(r"\bactual\s*[:=]?\s*[+\-]?\d", t, re.I):
        return ""

    if re.search(
        r"\b(?:important|key|top|\d+)\s+(?:facts|things|points)\s+(?:to\s+(?:note|know)|you\s+(?:need|should)\s+to\s*know|you\s+(?:need|should)\s+know)\b|"
        r"\b(?:ważne|kluczowe)\s+fakty,?\s+(?:na\s+które\s+warto|które\s+warto)\b", t, re.I):
        return "porada inwestycyjna, reklama lub komentarz techniczny"

    if re.match(r"^(?:precious metals|gold|silver|copper)(?:\s+(?:and|&)\s+(?:gold|silver|copper))?\s+(?:prices\s+)?"
                r"(?:rally|rallies|rise|rises|jump|jumps|surge|surges|climb|climbs|fall|falls|drop|drops|slide|slides)\b", t, re.I):
        decision = re.search(
            r"\b(?:trump|white house|us|u\.s\.|united states|china|fed)(?:\b|(?<=\.))\s*.{0,80}"
            r"\b(?:impos\w*|announc\w*|slapp?\w*|signs?|signed|tariffs?|sanctions?|cuts?|raises?|ban\w*|export\w*)\b", t, re.I)
        if not decision and not re.search(r"\b(?:wall street|nasdaq|s&p(?: 500)?|us stocks|u\.s\. stocks|strikes?|struck|attacks?|attacked|invades?|invasion|ceasefire)\b", t, re.I):
            return "informacja poboczna bez wyraźnego wpływu na US100"

    if re.search(r"\bcould\s+(?:upend|revolutionize)\s+(?:the\s+)?(?:industry|market|world)\b", t, re.I):
        return "porada inwestycyjna, reklama lub komentarz techniczny"

    # Podsumowania całego roku bez nowego wydarzenia.
    annual_commodity = re.match(
        r"^(?:(?:us|u\.s\.|american|global|spot|international)\s+)?"
        r"(?:natural gas|oil|crude(?: oil)?|brent(?: crude)?|wti(?: crude)?|gas|dollar|"
        r"gold|silver|copper|bitcoin|precious metals|commodities)"
        r"(?:\s+(?:prices|futures(?: prices)?))?\s+"
        r"(?:(?:is|are)\s+set\s+to\s+)?"
        r"(?:rise|rises|rising|rose|rall(?:y|ies|ied)|jump\w*|surg\w*|soar\w*|climb\w*|"
        r"gain\w*|fall\w*|fell|drop\w*|slid\w*|slump\w*|plung\w*|declin\w*)"
        r"\b[^;]{0,65}?\b(?:in|throughout|during)\s+(20\d\d)\b", t, re.I)
    if annual_commodity:
        from datetime import datetime
        year = int(annual_commodity.group(1))
        now = datetime.now(ZoneInfo("Europe/Warsaw"))
        if year <= now.year and not re.search(
            r"\b(?:today|daily|this week|session|will|could|forecast\w*|expect\w*|predict\w*)\b", t, re.I):
            if year < now.year or re.search(
                r"\b(?:best|worst|biggest|largest)\s+(?:year|annual)\b|\b(?:full[- ]year|trading year)\b|\b(?:most|biggest|largest|best|worst)\b.{0,20}\bsince\s+20\d\d\b",
                t, re.I):
                if not re.search(r"\b(?:stocks|wall street|nasdaq|s&p(?: 500)?)\s+(?:fall\w*|fell|plung\w*|drop\w*|ris\w*|rose|rall\w*)\b", t, re.I):
                    return "podsumowanie wcześniejszych danych gospodarczych"
    # Podsumowania całego roku bez nowego wydarzenia.
    import news_cleanup_midday
    annual_rule = news_cleanup_midday.matched(str(title or ""))
    if annual_rule and annual_rule.get("name") == "oil_annual_recap":
        return "podsumowanie wcześniejszych danych gospodarczych"
    if re.match(r"^(?:s&p(?: 500)?|nasdaq(?: 100)?|dow(?: jones)?|wall street|us stocks)\b", t, re.I):
        if re.search(r"\b(?:posts?|posted|records?|recorded|logs?|logged|ends?|ended)\b.{0,35}"
                     r"(?:\bannual\s+(?:gain|gains|loss|losses|return)\b|\b(?:full[- ]year)\b)", t, re.I):
            if not re.search(r"\b(?:today|daily|session|this week)\b", t, re.I):
                return "podsumowanie wcześniejszych danych gospodarczych"

    starts_market = bool(re.match(
        r"^(?:(?:us|u\.s\.|world|global)\s+)?(?:wall street|wall st\.?|nasdaq|s&p|dow|stocks|stock futures|futures|markets)\b", t, re.I))
    broad_move = market_move(t) in (UP, DOWN)

    # Lista akcji polecanych inwestorom, bez nowej wiadomości o spółce.
    if re.search(
        r"\b(?:stocks?|shares)\s+(?:and|&)\s+(?:\d+\s+)?(?:other|more)\s+"
        r"(?:[\w-]+\s+){0,4}(?:stocks?|shares|names|companies|picks)\b|"
        r"\b(?:top|best)\s+(?:\d+\s+)?(?:[\w-]+\s+){0,2}(?:stock picks|stocks for)\b|"
        r"\b(?:stocks?|tech names)\s+to\s+(?:own|hold|watch|consider)\b", t, re.I):
        if not re.search(r"\b(?:earnings|reports?|reported|acquires?|acquisition|plunges?|surges?)\b", t, re.I):
            return "porada inwestycyjna, reklama lub komentarz techniczny"

    if ADVICE.search(t):
        # Rzeczywisty duży ruch indeksu pozostaje ważny, nawet gdy zawiera dopisek.
        if not (starts_market and broad_move and re.search(r"\b[1-9](?:\.\d+)?\s*%", t)
                and not re.search(r"\byour\b|\bmovers\b", t, re.I)):
            return "porada inwestycyjna, reklama lub komentarz techniczny"

    if PORTFOLIO.search(t) and not STRATEGIC.search(t):
        # Zakup strategiczny przez dużą spółkę może mieć znaczenie dla całego sektora.
        corp_invest = re.match(
            r"^(?:the )?(?:nvidia|apple|microsoft|alphabet|google|amazon|meta|tesla|broadcom|tsmc|amd)"
            r"\s+(?:takes|took|acquires|acquired|buys|bought|to take|to acquire|to buy)\b.{0,80}\bstake\b", t, re.I)
        if not corp_invest and not (starts_market and broad_move):
            return "zmiana portfela pojedynczego inwestora lub prywatna transakcja"

    # Artykuł o jednej mniejszej spółce, która tylko porusza się razem z gigantem.
    if not starts_market:
        m = re.search(
            r"^(.{1,80}?)\b(?:stock|shares)\b.{0,60}\b(?:with|alongside|like)\s+(?:" + MEGA + r")\b", t, re.I)
        if m and not re.search(r"\b(?:" + MEGA + r"|stocks|semiconductor|chip|tech)\b", m.group(1), re.I):
            return "notowania pojedynczej spółki porównane z megaspółką"

    if FOREIGN_CB.search(t) and FOREIGN_CB_MONETARY.search(t) and not US_POLICY.search(t):
        major = re.search(
            r"\b(?:ecb|european central bank|boj|bank of japan|pboc|people's bank of china|bank japonii|banku japonii)\b", t, re.I)
        major_event = major and re.search(
            r"\b(?:cuts?|raises?|raised|hikes?|hiked|holds?|held|lowers?|lowered|ends?|ended)\b.{0,25}"
            r"\b(?:interest rates?|rates?|stimulus|yield curve control)\b|"
            r"\b(?:emergency|surprise|unexpected|intervenes|intervention)\b", t, re.I)
        global_shock = re.search(
            r"\b(?:global|world)\s+(?:stocks|stock markets|markets|equities)\s+"
            r"(?:plunge\w*|crash\w*|tumble\w*|slump\w*|surge\w*|soar\w*)\b", t, re.I)
        if not major_event and not global_shock:
            return "polityka pieniężna zagranicznego banku centralnego bez wyraźnego wpływu na US100"

    if FOREIGN_EXPORTS.search(t) and not US_BROAD.search(t):
        # Zachowaj faktyczne decyzje handlowe i ważne wydarzenia w sektorze półprzewodników.
        decision = bool(NEW_DECISION.search(t)) and bool(re.search(
            r"\b(?:tariffs?|duties|sanctions?|ban|bans|restrictions?|curbs?|controls|exports?|trade deal|agreement)\b", t, re.I))
        semiconductor = re.search(r"\b(?:chips?|semiconductors?|rare earths?|nvidia|tsmc|asml)\b", t, re.I)
        reaction_only = re.search(r"\b(?:vows?|seeks?|urges?|asks?|complains?|criticizes?|faces?|struggles?)\b", t, re.I)
        if (not decision or reaction_only) and not semiconductor:
            return "lokalne skutki handlu w innym kraju"

    if FOREIGN_MARKET_STORY.search(t) and not US_BROAD.search(t):
        # Zagraniczny rynek jako temat sam w sobie; nie usuwaj depesz o nowej decyzji USA.
        if not re.match(r"^(?:trump|white house|us|u\.s\.)\b", t, re.I):
            copper = re.search(r"\btariffs?\b", t, re.I) and re.search(r"\b(?:trump|us|u\.s\.)\b", t, re.I)
            if not copper:
                return "lokalny rynek zagraniczny"

    if MINOR_COMPANY.search(t) and not (starts_market and broad_move):
        return "komentarz lub drobna informacja o spółce"

    if UNRELATED.search(t) and not US_BROAD.search(t):
        return "informacja poboczna bez wyraźnego wpływu na US100"

    # Lokalne artykuły objaśniające skutki ceł dla pojedynczych spółek.
    if re.search(r"\b(?:arbitrage trade|lock in the 20\d\d)\b", t, re.I):
        return "komentarz do wcześniejszych wydarzeń"
    if re.search(r"[‘'“\w].*:", t) and re.search(r":\s*(?:why|how)\s+", t, re.I):
        return "artykuł wyjaśniający"
    if re.match(r"^\s*(?:inflation|consumer prices|gdp)\b.{0,50}\bin 20\d\d\b", t, re.I) and re.search(
            r"\b(?:climbed|rose|fell|increased|declined|grew|ended)\b", t, re.I):
        return "podsumowanie wcześniejszych danych gospodarczych"
    if re.search(
        r"\b(?:historical(?:ly)?\s+(?:data|trends?|patterns?|performance|comparison)|history)\s+"
        r"(?:shows?|showed|suggests?|suggested|indicates?|says|tells|reveals?)\b|"
        r"\b(?:dane historyczne pokazują|historia pokazuje|historia mówi)\b", t, re.I):
        return "porada lub porównanie historyczne zamiast nowej wiadomości"
    return ""


TARIFF_PRODUCTS = {
 "copper": rx(r"\b(?:copper|red metal|miedz\w*|miedź)\b"),
 "aluminium": rx(r"\b(?:aluminum|aluminium)\b"),
 "steel": rx(r"\bsteel\b"),
 "semiconductors": rx(r"\b(?:semiconductors?|chips?)\b"),
 "autos": rx(r"\b(?:autos?|automobiles?|cars?|automotive)\b"),
 "pharma": rx(r"\b(?:pharmaceutical\w*|pharma)\b"),
 "lumber": rx(r"\b(?:lumber|timber)\b"),
}
OIL_UP = rx(
 r"\b(?:oil(?: prices?| futures)?|crude(?: oil)?(?: prices?| futures)?|brent|wti|energy prices)\b"
 r".{0,35}\b(?:ris(?:e|es|ing)|rose|surg\w*|soar\w*|jump\w*|climb\w*|higher|up|rall\w*|gains?|spike\w*|adds?)\b|"
 r"\b(?:higher|rising|soaring|surging|costlier|expensive)\s+(?:oil|crude)(?: prices?)?\b|"
 r"\b(?:sends?|pushes?|drives?)\s+(?:oil|crude)(?: prices?)?\s+(?:higher|up)\b|"
 r"\boil (?:prices? )?and copper (?:jump|surge|rise|climb)\b|"
 r"\boil (?:shock|surge|spike)\b|"
 r"\b(?:oil prices?|oil)\s*[,]\s*.{0,20}\bsurge\b"
)
GEO_RISK = rx(r"\b(?:iran\w*|hormuz|middle east|houth\w*|geopolit\w*|war)\b")

def reactions(title):
 """Tematy opisów reakcji rynku. Osobne, konkretne wydarzenia nie są tu łączone."""
 import news_events as ne
 import news_shipping
 t = norm(title).lower()
 t = re.sub(r"^global markets\s*[-:]\s*", "", t)
 if not t:
  return set(), ""
 if re.search(r"\bactual\s*[:=]?\s*[+\-]?\d", t):
  return set(), ""
 if news_shipping.incident(t):
  return set(), ""
 # Nowe, konkretne zdarzenia pozostają osobne.
 if re.search(
   r"\b(?:strikes? on|struck|airstrikes?|launches? (?:an? )?(?:attack|strike)|"
   r"invad\w*|invasion|cuba\w*|taiwan|ceasefire|peace deal|truce|reopen\w*|"
   r"closed? the strait|closes? strait|blockade)\b", t):
  # Spekulacje o uderzeniach na Iran to ten sam temat obaw, nie nowy atak.
  speculative = re.search(
   r"\b(?:fears?|worries|concerns?|consider\w*|weigh\w*|threat\w*|possible|could|may)\b", t)
  if not (speculative and "iran" in t and not re.search(r"\b(?:cuba|taiwan|ceasefire|truce)\b", t)):
   return set(), ""
 if re.search(r"\b(?:treasury yields?|bond yields?|\d+[- ]year .{0,15}yield)\b", t) and re.match(
     r"^(?:\d+[- ]year|treasury|us treasury|bond)", t):
  return set(), ""
 if re.search(r"\b(?:export (?:curbs?|controls|restrictions)|chip curbs?|hack\w*|breach)\b", t):
  return set(), ""
 if re.match(r"^(?:the )?(?:fed|federal reserve|fomc)\b", t):
  return set(), ""
 if re.search(r"\b(?:fed|fomc|federal reserve)\s+(?:cuts?|raises?|holds?|hikes?|announces?)\b", t):
  return set(), ""

 move = market_move(t)
 out = set()
 if re.search(r"\btariffs?\b", t):
  kind = ne.tariff_kind(t)
  # Zmiana kierunku polityki celnej jest nową wiadomością.
  if kind in ("relief", "request", "retaliate"):
   return set(), move
  ps = [k for k, p in TARIFF_PRODUCTS.items() if p.search(t)]
  actor = "foreign" if re.match(r"^(?:china|chinese|canada|canadian|mexico|eu|european union)\b", t) else "us"
  for p in ps:
   out.add(f"tariff|{actor}|{p}|impose")
  if not ps:
   # Ogólne cła: dopasowanie tylko do innych ogólnych opisów rynku.
   if move or re.match(r"^(?:oil|crude|copper|metals?)\b", t) or re.search(r"\boil and copper\b", t):
    out.add(f"tariff|{actor}|general|impose")
  elif actor == "us":
   pass

 oil = bool(OIL_UP.search(t))
 if oil and (GEO_RISK.search(t) or move or re.search(r"\b(?:stocks|wall street|markets|investors?)\b", t) or re.search(r"\btariffs?\b", t)):
  out.add("oil|up|geopolitical")
 elif re.search(r"\b(?:oil|crude)\b", t) and move == DOWN and GEO_RISK.search(t):
  out.add("oil|up|geopolitical")
 elif re.search(r"\boil (?:worries|fears|risk)\b", t) and move == DOWN:
  out.add("oil|up|geopolitical")

 # Ogólne rynkowe podsumowania dnia, bez wskazania zupełnie nowego wydarzenia.
 if move == DOWN:
  yearend = re.search(r"\b(?:20\d\d|year[- ]end|final trading|last day|new year'?s eve|santa rally)\b", t)
  if yearend or re.search(r"\b(?:ai jitters|ai worries|ai worry|tech (?:stocks )?drops?)\b", t):
   out.add("market|down|session")
 # Ogólny opis rynku bez nowego wydarzenia: obawy o handel, cła lub wojnę.
 if move in (UP, DOWN) and re.search(
     r"\b(?:trade|war|geopolitical|tariff|inflation)(?:\s*(?:,|and|&)\s*(?:trade|war|geopolitical|tariff|inflation))*\s+"
     r"(?:worries|fears|concerns|tensions|uncertainty)\b", t):
  generic_only = re.sub(
   r"\b(?:us|u\.s\.|american|equity|futures|stocks?|stock|market|markets|wall street|wall st|nasdaq|s&p|500|dow|jones|"
   r"fall|falls|fell|decline|declines|declined|drop|drops|dropped|slip|slips|slipped|lower|down|rise|rises|"
   r"rally|rallies|higher|gain|gains|rebound|rebounds|mixed|pre[- ]?bell|premarket|opening|open|opens|"
   r"amid|on|over|as|after|due|to|trade|war|geopolitical|tariff|tariffs|inflation|worries|fears|concerns|"
   r"tensions|uncertainty|grow|grows|growing|renewed|new|the|and|oil|early|in|trading)\b", "", t, flags=re.I)
  generic_only=re.sub(r"[\W_]+","",generic_only)
  if not generic_only:
   if re.search(r"\b(?:trade|tariff|tariffs)\b",t) and move==DOWN:
    out.add("tariff|us|general|impose")
   if re.search(r"\bwar\b",t) and move==DOWN:
    out.add("oil|up|geopolitical")
   out.add("market|down|session" if move==DOWN else "market|up|session")
 if re.search(r"\b(?:santa rally)\b", t) and re.search(r"\b(?:r\.?i\.?p\.?|killed|dead|vanishes|under threat)\b", t):
  move = DOWN
  out.add("market|down|session")
  if re.search(r"\bcopper\b", t) and "tariff" in t:
   out.add("tariff|us|copper|impose")
 if move == UP and re.search(r"\b(?:20\d\d|year[- ]end|shortened week)\b", t):
  out.add("market|up|session")
 return out, move


def same_reaction(a, b):
 import news_events as ne
 if not isinstance(a, dict) or not isinstance(b, dict):
  return False
 if any(ne.special(n) or n.get("macro_actual") for n in (a, b)):
  return False
 ta, tb = ne.title(a), ne.title(b)
 ka, da = reactions(ta)
 kb, db = reactions(tb)
 if not ka or not kb:
  return False
 # Odbicie rynku i spadek to różne informacje.
 if {da, db} == {UP, DOWN}:
  return False

 time_a, time_b = ne._time(a), ne._time(b)
 if time_a is None or time_b is None:
  return False
 if abs((time_a-time_b).total_seconds()) > 18*3600:
  return False
 warsaw = ZoneInfo("Europe/Warsaw")
 if time_a.astimezone(warsaw).date() != time_b.astimezone(warsaw).date():
  return False

 # Różne konkretne stawki nowych ceł mogą oznaczać zaostrzenie.
 pct_tariff = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*(?:(?:new|import|us|u\.s\.)\s+)*tariffs?|"
                         r"tariffs?\s+(?:of|at)\s+(\d+(?:\.\d+)?)\s*%|"
                         r"(\d+(?:\.\d+)?)\s*%\s+tariff")
 def rates(t):
  return {x for m in pct_tariff.findall(t.lower()) for x in m if x}
 ra, rb = rates(ta), rates(tb)
 if ra and rb and ra.isdisjoint(rb):
  return False

 # Nie łącz decyzji dotyczących różnych konkretnych surowców przez niejednoznaczny opis.
 pa = {k.split("|")[2] for k in ka if k.startswith("tariff|")}
 pb = {k.split("|")[2] for k in kb if k.startswith("tariff|")}
 specific_a, specific_b = pa-{"general"}, pb-{"general"}
 if specific_a and specific_b and specific_a.isdisjoint(specific_b):
  return False

 common = ka & kb
 # Wspólna obecność ogólnego opisu sesji nie łączy dwóch różnych, konkretnych przyczyn.
 causes_a = {k for k in ka if not k.startswith("market|")}
 causes_b = {k for k in kb if not k.startswith("market|")}
 cause_common = causes_a & causes_b
 if cause_common:
  return True

 # Ogólne "nowe cła" w rynkowym podsumowaniu mogą powtarzać konkretną decyzję.
 if causes_a & {"tariff|us|general|impose"} and specific_b and re.search(r"\bus\b|\bu\.s\.|\btrump\b|\bnew\b", ta, re.I):
  return True
 if causes_b & {"tariff|us|general|impose"} and specific_a and re.search(r"\bus\b|\bu\.s\.|\btrump\b|\bnew\b", tb, re.I):
  return True

 if common:
  # Jeden z nagłówków jest tylko ogólnym opisem sesji albo opisuje kilka przyczyn.
  if not causes_a or not causes_b:
   return True
  # Wielotematyczne podsumowanie końca roku nie wymaga osobnej pozycji.
  if (re.search(r"\bsanta rally\b", ta, re.I) or re.search(r"\bsanta rally\b", tb, re.I)):
   return True
 return False


def dedupe_reactions(items):
 import news_events as ne
 import news_filter as nf

 def priority(i):
  n = items[i]
  t = ne.title(n)
  ks, move = reactions(t)
  direct_tariff = bool(re.search(r"\b(?:imposes?|imposed|puts?|announces?|to impose|slaps?)\b.{0,50}\btariffs?\b", t, re.I))
  tariff_rate = bool(re.search(r"\d+(?:\.\d+)?\s*%\s+tariff", t, re.I))
  try:
   agg = nf.is_aggregator(n)
  except Exception:
   agg = False
  tm = ne._time(n)
  # Preferuj konkretną decyzję z jej wartością, potem wiarygodne źródło i dobre tłumaczenie.
  return (
   int(direct_tariff and tariff_rate),
   int(n.get("ai") == "gemini"),
   int(not agg),
   int(bool(move in (UP, DOWN))),
   int(n.get("impact") or 0),
   -(tm.timestamp() if tm else 0),
  )

 eligible = [i for i,n in enumerate(items) if isinstance(n,dict) and not ne.special(n)
             and not n.get("macro_actual") and reactions(ne.title(n))[0]]
 kept = []
 removed = set()
 for i in sorted(eligible, key=priority, reverse=True):
  if any(same_reaction(items[i], items[j]) for j in kept):
   removed.add(i)
   ne._remember(items[i])
  else:
   kept.append(i)
 return [n for i,n in enumerate(items) if i not in removed]


CONTINUED = rx(r"\bcontinu(?:ed|ing|ous)[\s-]+(?:(?:us|u\.s\.)\s+)?(?:jobless[\s-]+|unemployment[\s-]+)?claims\b|\b(?:jobless|unemployment)[\s-]+claims[\s,:()-]+continu(?:ed|ing)\b")

def prepare(text):
 """Doprecyzuj angielskie wyrażenia finansowe przed tłumaczeniem maszynowym."""
 if not isinstance(text,str) or not text:
  return text
 s=text
 import news_durable
 s=news_durable.prepare_translation(s)
 if CONTINUED.search(s) and not re.search(r"\binitial\b",s,re.I):
  s=CONTINUED.sub("people continuing to receive unemployment benefits",s)
 # Akcje konkretnej spółki nie są zapasami magazynowymi.
 s=re.sub(r"\b(Nvidia|Apple|Microsoft|Alphabet|Google|Amazon|Meta|Tesla|Broadcom|AMD|Micron|Nvidia's|NRG)(?:'s)?\s+stock\b",
          lambda m: "shares of "+m.group(1).removesuffix("'s"),s,flags=re.I)
 # Fundusz sprzedał akcje spółki.
 m=re.match(r"^(.+?)\s+(?:has\s+)?exited\s+(.+?\([A-Z]{1,6}\))(.*)$",s,re.I)
 if m and not re.search(r"\b(?:ceo|cfo|chief|president|director|executive|founder)\b",m.group(1),re.I):
  s=f"{m.group(1)} sold all its shares in {m.group(2)}{m.group(3)}"
 s=re.sub(r"\bAnthropic(?:'s|’s)\s+(incidents?|models?|breach)\b",r"\1 at Anthropic",s,flags=re.I)
 s=re.sub(r"\b(Google|Nvidia|Microsoft|Apple),\s*Anthropic\s+incidents\b",r"incidents at \1 and Anthropic",s,flags=re.I)
 return s


def polish(original,text):
 if not isinstance(text,str) or not text:
  return text
 o=norm(original)
 s=text

 if re.search(r"\bmilitary strikes?\b",o,re.I):
  for prep,wrong,right in [
    ("uderzeniach", "militarne|militarną|militarny", "militarnych"),
    ("uderzeniami","militarne|militarny","militarnymi"),
    ("uderzenia","militarnymi|militarnych","militarne"),
  ]:
   s=re.sub(r"\b"+prep+r"\s+(?:"+wrong+r")\b",prep+" "+right,s,flags=re.I)

 if CONTINUED.search(o) and not re.search(r"\binitial\b",o,re.I):
  label="Osoby nadal pobierające zasiłek dla bezrobotnych"
  if not re.search(r"nadal pobierając",s,re.I):
   p=re.compile(
    r"\b(?:(?:wnioski|wniosków|wnioskach|liczba wniosków)\s+o\s+(?:zasiłek|zasiłki|świadczenia)"
    r"(?:\s+dla\s+bezrobotnych|\s+z\s+tytułu\s+bezrobocia)?|"
    r"(?:kontynuowane|ciągłe|dalsze|przedłużone|długotrwałe)\s+(?:wnioski|roszczenia)"
    r"(?:\s+(?:o|dotyczące)\s+(?:zasiłek|zasiłki|świadczenia))?(?:\s+dla\s+bezrobotnych)?"
    r")(?:\s*\(USA\))?",re.I)
   if p.search(s):
    first=[True]
    def rep(m):
     if not first[0]: return m.group(0)
     first[0]=False
     return label + (" (USA)" if re.search(r"\b(?:us|usa|u\.s\.)\b",o,re.I) else "")
    s=p.sub(rep,s)

 # Akcje versus zapasy, także dla pojedynczych spółek.
 equity=re.search(r"\b(?:"+MEGA+r")\s+(?:stock|stocks)\b",o,re.I) or re.search(r"\b[A-Z]{2,5}\s+[Ss]tocks?\b",o)
 broad_equity=re.search(
   r"\b(?:your|own|buy|sell|buying|selling|holding)\b.{0,35}\bstocks?\b|"
   r"\b(?:safe|cheap|growth|value|dividend|favorite|favourite|individual|single|one)[’'\"”]?\s+stocks?\b",o,re.I)
 commodity=re.search(
   r"\b(?:oil|crude|gas|gasoline|fuel|distillate|copper|wheat|corn|food|missile|ammunition|weapons?)\s+stocks?\b|"
   r"\b(?:inventor\w*|stockpil\w*|warehouse\w*|eia)\b",o,re.I)
 if (equity or broad_equity) and not commodity:
  forms={"zapas":"akcje","zapasy":"akcje","zapasów":"akcji","zapasom":"akcjom",
         "zapasami":"akcjami","zapasach":"akcjach"}
  # Tylko kontekst, w którym angielski tytuł dotyczy notowań spółki.
  context=re.search(
    r"\b(?:[A-Z][A-Za-z0-9&.-]*|[A-Z]{2,5})(?:'s)?\s+[Ss]tocks?\s+"
    r"(?:(?:now|also|sharply|further|still)\s+)?(?:falls?|fell|drops?|dropped|rises?|rose|"
    r"surges?|surged|jumps?|jumped|slumps?|plunges?|slides?|slid|rallies|rallied|gains?|"
    r"climbs?|sinks?|tumbles?|rebounds?|is|was|hits?|closes?)\b",o)
  if context or broad_equity or equity:
   def change(m):
    w=m.group(0)
    out=forms[w.lower()]
    return out[:1].upper()+out[1:] if w[:1].isupper() else out
   s=re.sub(r"\b(?:zapas(?:y|ów|om|ami|ach)?)\b",change,s,flags=re.I)

 # Opis ruchu jednej spółki: uproszczona konstrukcja, której tłumacz często nie rozpoznaje.
 m=re.fullmatch(
   r"(?:your\s+)?(?:['\"‘“][^'\"’”]{1,25}['\"’”]\s+)?"
   r"([A-Z][A-Za-z0-9&.-]*)\s+(?:stock|shares)\s+(?:now\s+)?"
   r"(falls?|fell|drops?|dropped|slumps?|plunges?|slides?|sinks?|tumbles?|"
   r"rises?|rose|jumps?|surges?|soars?|rallies|rebounds?|climbs?)"
   r"(?:\s+(with|alongside)\s+(Nvidia|Apple|Microsoft|Alphabet|Google|Amazon|Meta|Tesla|Broadcom|AMD|Micron))?[.!]?",
   o,re.I)
 if m:
  company,verb,prep,other=m.groups()
  down=bool(re.match(r"fall|fell|drop|slump|plung|slid|sink|tumbl",verb,re.I))
  cases={"nvidia":"Nvidią","apple":"Apple","microsoft":"Microsoftem","alphabet":"Alphabetem",
         "google":"Google","amazon":"Amazonem","meta":"Metą","tesla":"Teslą",
         "broadcom":"Broadcomem","amd":"AMD","micron":"Micronem"}
  s="Akcje "+company+(" spadają" if down else " rosną")
  if other:
   s+=" razem z "+cases[other.lower()]

 # Fundusz sprzedał akcje, a nie pracownik odszedł z firmy.
 m=re.match(r"^(.+?)\s+(?:has\s+)?exited\s+(.+?)\s+\(([A-Z]{1,6})\)(.*)$",o,re.I)
 if m and PORTFOLIO.search(o) and not re.search(
     r"\b(?:ceo|cfo|chief|president|director|executive|founder)\b",m.group(1),re.I):
  investor,company,ticker,tail=m.groups()
  names={"TSM":"TSMC","NVDA":"Nvidii","AAPL":"Apple","MSFT":"Microsoftu","TSLA":"Tesli",
         "AMZN":"Amazonu","META":"Mety","GOOGL":"Alphabetu","GOOG":"Alphabetu","AMD":"AMD",
         "AVGO":"Broadcomu"}
  if ticker in names:
   s=f"{investor}: sprzedaż wszystkich akcji "+names[ticker]+(" (TSM)" if ticker=="TSM" else "")
  else:
   clean=re.sub(r"\s+(?:Inc\.?|Corp\.?|Corporation|Limited|Ltd\.?|plc)$","",company,flags=re.I)
   s=f"{investor}: sprzedaż wszystkich akcji spółki {clean} ({ticker})"
  if re.search(r"\b(?:following|after)\b.{0,20}\b(?:gains?|rally|rise|surge)\b",tail,re.I):
   s+=" po "+("dużym wzroście ich ceny" if re.search(r"strong|big|sharp|huge|solid",tail,re.I) else "wzroście ich ceny")

 # Poprawki ogólnej, nienaturalnej polszczyzny.
 s=re.sub(r"\bMakroekonomiczne obawy geopolityczne pogarszają końcowy bilans roczny giełdy\.?",
          "Obawy geopolityczne pogarszają nastroje na giełdzie pod koniec roku.",s)
 s=re.sub(r"\bprzedłużają rajd\b","kontynuują wzrosty",s,flags=re.I)
 s=re.sub(r"\bprzedłuża rajd\b","kontynuuje wzrosty",s,flags=re.I)
 s=re.sub(r",?\s+w miarę jak wojna handlowa zmienia rynki",
          ", ponieważ wojna handlowa zmienia rynki",s,flags=re.I)
 # Nie tłumacz ceł na miedź jako ceł na produkty rafinacji ropy.
 if re.search(r"\bcopper\b",o,re.I) and re.search(r"\brefined(?: copper| product)?\b",o,re.I):
  s=re.sub(r"\b(?:produkty rafinowane|rafinowane produkty|produkt rafinowany|rafinowany produkt)\b",
           "rafinowaną miedź",s,flags=re.I)
  s=re.sub(r"\b(?:produktów rafinowanych|rafinowanych produktów)\b","rafinowanej miedzi",s,flags=re.I)
 import news_durable
 s=news_durable.fix_translation(original,s)
 return s


def direction_info(title):
 """Zwraca kierunek i krótkie wyjaśnienie dla jednoznacznych nagłówków."""
 t=norm(title)
 if not t or re.search(r"\bactual\s*[:=]?\s*[+\-]?\d",t,re.I):
  return "",""
 import news_cleanup_midday as nc
 specific=nc.matched(str(title or ""))
 if specific and specific.get("name") in {
  "strike_deal_failed","strike_deal_positive","oil_annual_recap",
  "period_posted_weak", "period_ended_on_losing_streak", "events_send_us_equities_lower", "news_jolts_us_markets", "megacap_dominance_weakens", "mixed_crypto_equity_recap", "period_finish_weak_or_down","period_finish_high","market_losing_streak","equity_down_from_peak","inflation_not_cooling_fed_pressure","tariff_criticism_foreign_government","oil_futures_rise_us100","oil_futures_fall_us100","tariff_limited_or_unclear_scope"}:
  return specific["direction"],nc.SUMMARIES[specific["name"]]
 if re.search(
   r"\b(?:fed|federal reserve|fomc)\b.{0,100}\b(?:as a risk|as risks|as a threat|as threats)\b|"
   r"\b(?:fed|federal reserve|fomc)\b.{0,45}\b(?:warns?|warned)\b.{0,60}\b(?:risks?|downturn|recession|slowdown)\b",
   t,re.I) and not re.search(r"\b(?:downplays?|dismiss\w*|no longer|not a risk)\b",t,re.I):
  if market_move(t) != UP:
   return DOWN,"Fed wskazuje ryzyko dla gospodarki, co jest niekorzystne dla US100."
 # Nagłówek zbiorczy z dwukropkiem może opisywać tylko jedną grupę spółek.
 if re.match(r"^(?:(?:us|u\.s\.)\s+)?(?:markets?|stocks?|stock market)(?: today)?\s*:",t,re.I):
  if not re.search(r"\bsanta rally\b",t,re.I):
   return "",""
 if re.search(r"\b(?:eyes|eye|seeks?|hopes?|looks? for|strives?|tries|trying)\b",t,re.I):
  return "",""
 move=market_move(t)
 if move == DOWN and re.match(
   r"^(?:(?:global markets|stocks)\s*[-:]\s*)?(?:(?:us|u\.s\.|american|world|global)\s+)?"
   +MARKET_NOUN+r"\b",t,re.I):
  if re.search(r"\b(?:could|may|might|expected|forecast|predict\w*)\b|\?",t,re.I):
   return "",""
  return DOWN,"Spadek szerokiego rynku akcji jest niekorzystny dla US100."
 if move == UP and re.match(
   r"^(?:(?:us|u\.s\.|american|world|global)\s+)?"+MARKET_NOUN+r"\b",t,re.I):
  if not re.search(r"\b(?:could|may|might|expected|forecast|predict\w*|strive\w*|try\w*)\b|\?",t,re.I):
   return UP,"Wzrost szerokiego rynku akcji jest korzystny dla US100."
 if re.search(r"\bfaces?\s+(?:year[- ]end\s+)?pressure\b",t,re.I) and re.search(r"\bwall street\b",t,re.I):
  if not re.search(r"\bmixed\b",t,re.I):
   return DOWN,"Presja na szeroki rynek akcji jest niekorzystna dla US100."
 if OIL_UP.search(t) and re.match(r"^(?:(?:global markets)[-:]\s*)?(?:oil|crude|brent|wti|soaring crude|rising oil)",t,re.I):
  if move == UP:
   return "",""
  if GEO_RISK.search(t) or re.search(r"\btariffs?\b",t,re.I):
   if not re.search(r"\b(?:may|could|might)\b",t,re.I):
    return DOWN,"Droższa ropa zwiększa ryzyko inflacji i jest niekorzystna dla US100."
 return "",""


def correct(n):
 import news_events as ne
 if not isinstance(n,dict) or ne.special(n) or n.get("macro_actual"):
  return n
 if n.get("market_contradiction") or (n.get("no_push") and n.get("correction_note")):
  return n
 t=ne.title(n)
 d,summary=direction_info(t)
 if not d:
  return n
 import news_cleanup_midday as nc
 existing=nc.matched(t)
 if existing and existing.get("direction") != d:
  # Wcześniejsze szczegółowe reguły pozostają nadrzędne, gdy ostrzegają przed niejednoznacznością.
  if existing.get("direction") == NEUTRAL:
   return n
 old=n.get("direction")
 import summary_consistency
 s=str(n.get("summary_pl") or "")
 n["direction"]=d
 n["sentiment_pl"]=LABELS[d]
 generic=bool(re.match(
   r"(?:Istotna wiadomość rynkowa|Wiadomość rynkowa|Informacja makroekonomiczna|Ogólny opis ruchu rynku)",s))
 if existing and existing.get("name") in {
   "strike_deal_failed","strike_deal_positive","oil_annual_recap",
   "period_posted_weak", "period_ended_on_losing_streak", "events_send_us_equities_lower", "news_jolts_us_markets", "megacap_dominance_weakens", "mixed_crypto_equity_recap", "period_finish_weak_or_down","period_finish_high","market_losing_streak","equity_down_from_peak","inflation_not_cooling_fed_pressure","tariff_criticism_foreign_government","oil_futures_rise_us100","oil_futures_fall_us100","tariff_limited_or_unclear_scope"}:
  if s in ("Wiadomość jest korzystna dla US100.","Wiadomość jest niekorzystna dla US100."):
   generic=True
 if old != d or not s or generic or summary_consistency.conflict(n):
  n["summary_pl"]=summary
 return n


from functools import lru_cache as _lru_cache

_reactions_uncached = reactions

@_lru_cache(maxsize=4096)
def _reaction_cache(title):
 keys, move = _reactions_uncached(title)
 return frozenset(keys), move

def reactions(title):
 keys, move = _reaction_cache(str(title or ""))
 return set(keys), move


def phone_suppressions(candidates, current, now):
 """Przekaż telefonowi wszystkie znane odrzucone nagłówki i powtórzenia."""
 import news_events as ne
 out={}
 visible=set()
 for n in current or []:
  if isinstance(n,dict):
   visible.add(ne.title(n).lower().strip())
 for n in candidates or []:
  if not isinstance(n,dict) or ne.special(n):
   continue
  c=dict(n)
  if not c.get("title_original") and c.get("title"):
   c["title_original"]=c["title"]
  t=ne.title(c)
  if not t or t.lower().strip() in visible:
   continue
  tm=ne._time(c)
  if tm is None:
   tm=ne._time({"_published":c.get("published")})
   if tm is not None:
    c["_published"]=tm
  if tm is not None and (now-tm).total_seconds()>36*3600:
   continue
  hide=bool(noise_reason(t)) or ne.is_noise(c)
  if not hide and not c.get("macro_actual") and tm is not None:
   import news_filter
   known=news_filter.classify(t)
   macro=news_filter.parse_macro_actual(t)
   if not known.get("keep") and not (macro and int(macro.get("impact") or 0)>=3):
    hide=True
  if not hide:
   import news_group_periods
   for shown in current or []:
    if isinstance(shown,dict) and (same_reaction(c,shown) or news_group_periods.same(c,shown)):
     hide=True
     break

  # Serwer już ocenił tę depeszę i nie opublikował jej w bieżącej liście.
  # Po okresie przejściowym telefon nie przywraca jej jako starej lub nieprzetłumaczonej.
  if not hide and tm is not None and current and (now-tm).total_seconds() >= 60*60:
   hide=True

  # Wiadomości wcześniej sprawdzone przez serwer, których nie opublikował.
  # Nowe depesze, których serwer jeszcze nie widział, nadal mogą dotrzeć bezpośrednio z telefonu.
  if not hide and not c.get("macro_actual") and tm is not None:
   import news_filter
   import impact_scale
   macro=news_filter.parse_macro_actual(t)
   if not macro or int(macro.get("impact") or 0)<3:
    cfit=news_filter.classify(t)
    if not cfit.get("keep"):
     # Zablokuj tylko znany szum; nie blokuj nieznanych depesz telefonicznych.
     reason=str(cfit.get("reason") or "")
     hide=any(k in reason for k in (
       "szum", "porada", "drobn", "lokalny rynek", "mniejsz", "wyjaśniający"))
    if not hide and tm is not None:
     base,why=impact_scale.base_score(c)
     age=(now-tm).total_seconds()
     # Starsze, słabe komentarze i opisy rynku nie wracają na telefon po 15 minutach.
     if age>=30*60 and base<=2:
      hide=True
     if not hide and age>=30*60 and not macro:
      import sys
      update_radar=sys.modules.get("__main__")
      if not hasattr(update_radar,"same_event"):
       update_radar=sys.modules.get("update_radar")
      if update_radar is None:
       import update_radar
      for shown in current or []:
       if not isinstance(shown,dict) or ne.special(shown) or shown.get("macro_actual"):
        continue
       st=ne._time(shown)
       if st is None or abs((tm-st).total_seconds())>12*3600:
        continue
       stitle=ne.title(shown)
       same_fed=("minutes" in t.lower() or "minutes" in stitle.lower())
       if same_fed and re.search(r"\b(?:fed|federal reserve|fomc)\b",t,re.I) and re.search(r"\b(?:fed|federal reserve|fomc)\b",stitle,re.I):
        if re.search(r"\b(?:hikes?|hawkish)\b",t,re.I) and re.search(r"\b(?:hikes?|hawkish)\b",stitle,re.I):
         if not re.search(r"\b(?:emergency|cuts? rates|cuts? interest)\b",t,re.I):
          hide=True
          break
       if update_radar.same_event(t,stitle):
        hide=True
        break
  if hide and tm is not None:
   out[t]=tm.isoformat()
 return out
