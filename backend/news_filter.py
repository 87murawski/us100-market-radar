# -*- coding: utf-8 -*-
"""
Wersja 1.9: filtr istotności wiadomości dla US100 (deeskalacja, rozmowy pokojowe, konferencje, odczyty makro USA z depesz).

Zostawia tylko wydarzenia, które realnie mogą poruszyć Nasdaq 100:
Fed i stopy, ważne dane makro USA, geopolityka/wojna, cła i ograniczenia eksportu,
szoki naftowe, megaspółki Nasdaq, półprzewodniki/AI oraz wyraźne ruchy kontraktów na indeksy USA.
Odrzuca porady, opinie, listy, pytania, prognozy, pojedyncze spółki spoza czołówki Nasdaq 100
oraz lokalne informacje z zagranicznych rynków.

Ta sama logika jest w aplikacji: NewsRelevance.kt.
"""
from __future__ import annotations

import re

MIN_SHOW_IMPACT = 3
EMPTY_NEWS_PL = "Brak nowych ważnych wydarzeń dla US100."


def _rx(p):
    return re.compile(p, re.I)


# --- porady, opinie, listy, pytania, prognozy ---------------------------------
ADVICE = _rx(
    r"(\?\s*$|^\s*(should|is|are|will|can|could|did|do|does|why|how|what|where|which|would|want)\b|"
    r"should (you|i|investors)|here'?s (why|how|what)|\bprediction\b|\bforecast|\boutlook|"
    r"stocks? to (buy|watch|own)|\b(?!20\d{2}\b)\d+ (\w+ ){0,3}stocks\b|stock picks?|top picks|picks (and|for)|price targets?|"
    r"history (says|shows|on)|motley fool|\bzacks\b|simply wall|analysts? (say|think|believe|see|expect)|"
    r"wall street pro|expects? \d+%|could (double|surge|soar|rally|gain|be)|\bin \d+ years\b|by (the end of )?20(2[7-9]|3\d)|"
    r"what to know|what (it|this) means|things to (know|watch)|\bscenarios?\b|games out|op-ed|commentary|opinion:|"
    r"reasons (to|why)|better buy|\ba buy\b|investment opportunity|according to (wall street|history)|"
    r"week ahead|need to know|year in review|\badvice\b|\bmy answer\b|here.s the catch|would recommend|"
    r"\bexplainer\b|raises fresh|concerns$|what happens|what comes next|what to watch|\bdividend|\betfs?\b.*\b(buy|hedge)|"
    r"since (the )?dot-com|from (its )?peak|over (the past )?\d+ months|this wall street|top market calls|"
    r"biggest (stock )?winner|stock winner|could boost|could change|redraw|real story behind|how one trader|"
    r"\bper [A-Z]|warns? .{0,30}need|questions whether|what you should|"
    r"santa claus rally or|holiday hype|bull market faces|bull market under pressure|christmas rally shares|"
    r"made all its|while most investors slept|uncomfortable trait|pattern seen in|could another|experts see|"
    r"\bwarning about\b|\$\d+ billion warning|heading into 2027|in 2027|for 2027|2027 trades|next year|"
    r"key facts:|weekly recap|press digest|file photo|top stories this morning|morning business report|"
    r"analysis-|\banalysis:|three things|what beijing|how has cuba responded|would china|polymarket|"
    r"why tech stocks were already|on the brink|shape the final trading week|raises fresh|what washington wants|"
    r"echoes of|strategist sees|jefferies says|mizuho|cramer|dan niles|kiyosaki|buffett)")

# --- lokalne rynki zagraniczne -------------------------------------------------
FOREIGN_MARKET = _rx(
    r"(\blocal stocks\b|hong kong|indonesia|singapore stock market|gulf markets|mideast stocks|middle east stocks|"
    r"asian stocks|asia stocks|asian shares|asia shares|european shares|european markets|europe.s open|"
    r"\bkospi\b|\bnifty\b|\bsensex\b|\bnikkei\b|shanghai|taiwan index|philippines|manila|\bdax\b|\bftse\b|"
    r"japan.s|japanese stocks|china stocks|chinese stocks|india.s|indian stocks|\bbse\b|emerging-market stocks|"
    r"emerging market stocks|world shares|global stocks|global equity|south korea|\basx\b|tsx\b)")
US_INDEX = _rx(
    r"(stock futures|equity futures|index futures|futures|nasdaq|s&p|\bspx\b|\bdow\b|wall street|u\.?s\.? stocks|us stocks|"
    r"american stocks|\bqqq\b|\bspy\b)")
US_FUTURES_MOVE = _rx(
    r"((stock|equity|index|nasdaq( 100)?|s&p( 500)?|dow( jones)?|u\.?s\.?) futures|futures|nasdaq( 100)?|s&p 500|dow jones|wall street|"
    r"u\.?s\.? stocks|us stocks|american stocks)\b.{0,60}\b(fall|falls|fell|drop|drops|slip|slips|dip|dips|slide|slid|sink|sank|plunge|"
    r"tumble|decline|lower|rise|rises|rose|gain|gains|jump|rally|rebound|higher|climb|falter|weigh)|"
    r"\b(fall|falls|drop|drops|slip|slips|dip|dips|slide|sink|plunge|rise|rises|gain|gains|jump|rally)\b.{0,40}(futures|nasdaq|s&p|wall street)")

# --- tematy rynkowe --------------------------------------------------------------
FED = _rx(r"(\bfed\b|federal reserve|\bfomc\b|\bpowell\b|\bwarsh\b|fed chair|rate (cut|hike)s?|interest rates?|fed minutes)")
FED_DECISION = _rx(r"(fed (cuts|hikes|raises|lowers|holds)|fomc (decision|statement)|rate (cut|hike) (decision|announced)|emergency (rate|meeting)|basis points?|\bbps\b)")
FOREIGN_CB = _rx(r"(\brbi\b|\becb\b|bank of japan|\bboj\b|bank of england|people.s bank|pboc|reserve bank|japan.s inflation|yen)")
MACRO = _rx(
    r"(\bcpi\b|consumer price|\bpce\b|payrolls?|jobs report|nonfarm|unemployment rate|jobless claims|\bgdp\b|\bpmi\b|"
    r"retail sales|ism\b|consumer confidence|inflation (data|report|gauge|reading)|core inflation)")
MACRO_SURPRISE = _rx(r"(surprise|hotter|cooler|unexpected|shock|jumps?|soars?|plunges?|much (higher|lower) than)")
GEO_EVENT = _rx(
    r"(\bstrikes?\b|\bstruck\b|\battacks?\b|attacked|\bwar\b|invasion|invades?|missiles?|airstrikes?|military action|"
    r"retaliat\w*|escalat\w*|blockade|nuclear)")
GEO_MAJOR_PLACE = _rx(
    r"(\bcuba|havana|iran|israel|taiwan|china|chinese|russia|ukraine|north korea|venezuela|saudi|houthi|middle east|"
    r"persian gulf|strait of hormuz|greenland|\bu\.?s\.?\b|\bus\b|trump|pentagon)")
GEO_REACTION = _rx(
    r"(accuses?|rejects?|responds?|response|condemns?|denounc\w*|says military ready|airspace|closes? .{0,20}airspace|"
    r"skies over|sovereignty|international law|urges? peace|hold sway|killed|dies|soldiers|terrorist)")
POLICY = _rx(
    r"(tariffs?|export (curbs?|controls?|restrictions?|bans?|bill)|chip (curbs?|export|ban|restrictions?|bill|war)|"
    r"\bcurbs?\b|trade war|trade deal|trade truce|sanctions?|export bill|chip bill|licenses? barred|blacklist)")
OIL = _rx(r"(\boil\b|crude|brent|\bwti\b|opec)")
OIL_SHOCK = _rx(r"(jump|jumps|surge|surges|spike|spikes|soar|soars|plunge|plunges|shock|skyrocket|tumble|crash|\bup \d|\bdown \d|\d+%|\$\d+ a barrel)")
MEGA = _rx(
    r"(\bnvidia\b|\bnvda\b|\bapple\b|\baapl\b|\bmicrosoft\b|\bmsft\b|\balphabet\b|\bgoogle\b|\bamazon\b|\bmeta\b|facebook|"
    r"\btesla\b|\btsla\b|\bbroadcom\b|\bavgo\b|\bamd\b|\bmicron\b|\bnetflix\b|\bcostco\b|\bpalantir\b|magnificent (seven|7)|megacaps?|mega-caps?|big tech)")
AI_LEADERS = _rx(
    r"\b(nvidia|nvda|apple|aapl|microsoft|msft|alphabet|google|amazon|amzn|meta|tesla|tsla|spacex|spcx|openai|anthropic|claude|grok)\b")
MAJOR_OUTLET = _rx(
    r"\b(nyt|new york times|wsj|wall street journal|bloomberg|reuters|financial times|ft|the information)\b")
SEMIS = _rx(r"(semiconductors?|chip ?(makers?|stocks|shares)|chips?\b|\basml\b|\btsmc\b|\bintel\b|chip sector|ai stocks|ai chip)")
MOVE = _rx(
    r"(\bfall|\bfell|\bdrop|slump|\bsink|sank|plunge|tumble|\bslide|slid|sliding|selloff|sell-off|sell off|lower|losses|rout\b|crash|"
    r"rally|rallies|\bsurge|\bjump|\bgains?\b|\brise|\brose|record high|rebound|slip|dip|decline|soar|climb|weigh|hit|hits)")
MEGA_EVENT = _rx(
    r"(earnings|results|guidance|outlook cut|revenue|profit|forecast cuts?|warns|warning|recall|antitrust|lawsuit|probe|investigation|"
    r"charges?|charged|export|ban|banned|restrict\w*|tariffs?|deal|acquires?|acquisition|merger|layoffs?|cuts \d|ceo|resigns?|steps down|"
    r"beats?|miss(es)?|shares|stock|cut(s|ting)? off|cuts? access|block(s|ed)?|breach|hack\w*|leak\w*|covert\w*|secret\w*|subpoena)")
PCT = _rx(r"(\d+(?:\.\d+)?)\s?%")

BEAR = _rx(
    r"(\bfall|\bfell|\bdrop|slump|\bsink|sank|plunge|tumble|\bslide|slid|sliding|selloff|sell-off|sell off|lower|losses|rout\b|crash|"
    r"slip|slips|dip|dips|decline|falter|weigh|unsettle|jitters|worries|fears?\b|tariffs?|curbs?\b|restrictions?|hotter|hawkish|"
    r"strikes?\b|struck|attacks?\b|escalat|blockade|rattles?|saps?|sour)")
BULL = _rx(
    r"(rally|rallies|\bsurge|\bjump|\bgains?\b|\brise|\brose|rising|higher|record high|all-time high|\bbeats?\b|cool(s|ing)?\b|dovish|"
    r"rate cuts?|cuts rates|rebound|bounce|climb|ceasefire|truce|deal reached|optimism|settle[sd]? higher)")
EQUITY_DOWN = _rx(r"(futures|stocks|shares|nasdaq|s&p|dow|equit\w*)\b[^.;]{0,40}\b(fall|fell|drop|slip|dip|slide|sink|plunge|tumble|decline|lower|falter|lose|losses)")
EQUITY_UP = _rx(r"(futures|stocks|shares|nasdaq|s&p|dow|equit\w*)\b[^.;]{0,40}\b(rise|rose|gain|jump|rally|rebound|higher|climb|surge|soar)")

# --- wersja 1.9: depesze (FinancialJuice) ---------------------------------------
DATA_PRINT = _rx(r"\bactual\b.{0,40}\b(forecast|previous|prior)\b|\bactual\b\s*[-+]?\d")
US_MARK = _rx(r"(^|\b)(us|u\.s\.|united states|american)\b|\bfed\b|federal reserve|fomc|powell|warsh")
FOREIGN_ECON = _rx(
    r"(\buk\b|u\.k\.|britain|british|euro ?zone|euro area|\beu\b|german|germany|france|french|ital(y|ian)|spain|spanish|"
    r"japan|japanese|canada|canadian|australia|australian|china|chinese|swiss|switzerland|\bsnb\b|\brbnz\b|\brba\b|\bboc\b|"
    r"\bboe\b|\becb\b|\bboj\b|pboc|new zealand|sweden|norway|korea|india|brazil|mexico|turkey|russia|russian)")
MAJOR_US_PRINT = _rx(
    r"(\bcpi\b|consumer price|\bpce\b|payrolls?|nonfarm|non-farm|\bnfp\b|unemployment rate|jobless claims|initial claims|"
    r"\bgdp\b|retail sales|\bism\b|\bpmi\b|chicago pmi|crude oil inventories|eia crude|oil inventories|gasoline inventories|"
    r"pending home sales|existing home sales|new home sales|case-shiller|empire state|philly fed|"
    r"consumer confidence|consumer sentiment|jolts|durable goods|ppi\b|producer price|"
    r"fomc|fed (rate )?decision|rate decision)")
FJ_PRODUCT = _rx(
    r"(interest rate probabil|implied volatil|correlation matrix|currency strength|fjelite|economic outlook -|"
    r"\bauction\b.*\b(bond|note|bill|treasury|bund|gilt|jgb)|\b(bond|note|bill|treasury)s? auction)")
DEESC = _rx(
    r"(want(s)? peace|peace talks|peace deal|peace agreement|peace plan|cease-?fire|\btruce\b|de-?escalat\w*|"
    r"ready to talk|engage in talks|talks with (cuba|iran|china|russia|ukraine)|spoke with (cuba|iran|china|russia)|"
    r"talking to (cuban|iranian|chinese|russian)|negotiations? (will )?begin|tariff pause|pause[sd]? (on )?(the )?tariffs?|"
    r"suspend(s|ed)? (the )?tariffs?|tariffs? (paused|suspended|delayed)|trade truce|deal reached)")
DEESC_WEAK = _rx(r"(urges? peace|calls? on|preserve international peace|no extraordinary)")
PRESSER = _rx(r"(press conference|news conference|news briefing|press briefing|to speak at|remarks at)")
MAJOR_ACTOR = _rx(
    r"(trump|white house|\bcuba|cuban|havana|rubio|pentagon|china|chinese|iran|russia|ukraine|israel|taiwan|"
    r"\bfed\b|federal reserve|powell|warsh|\bu\.?s\.?\b|\bus\b)")


def _pcts(t):
    out = []
    for m in PCT.finditer(t):
        try:
            out.append(float(m.group(1)))
        except ValueError:
            pass
    return out


def strip_wire_prefix(title: str) -> str:
    """Usuwa przedrostek depeszy 'FinancialJuice: ' z tytułu."""
    return re.sub(r"^\s*financialjuice\s*:\s*", "", title or "", flags=re.I).strip()


def _strip_source(title: str) -> str:
    t = (title or "").strip()
    t = re.sub(r"\s*\|[^|]{0,60}$", "", t)
    t = re.sub(r"\s+[-–]\s+[^-–]{2,60}$", "", t)
    return t.strip()


INDEX_PCT = _rx(
    r"(nasdaq( 100)?|s&p( 500)?|dow( jones)?|futures|stocks)\b[^.;]{0,25}?(\d+(?:\.\d+)?)\s?%|"
    r"(\d+(?:\.\d+)?)\s?%[^.;]{0,15}?\b(nasdaq|s&p|dow)")
COMPANY_SUBJECT = _rx(r"^\s*[A-Z][\w.&'-]+( [A-Z][\w.&'-]+)? (shares|stock)\b")
SIDE_ASSET = _rx(r"^\s*(gold|bitcoin|btc|crypto|dollar|oil|brent|crude|the dollar|ethereum)")
MINOR_GEO = _rx(
    r"(study says|review details|shortcomings|weapons stocks|kills two|killed|dies|soldiers|airspace|skies over|"
    r"nuclear activities|atomic energy|hold sway|recap|suspicious trading|differences between|real estate|modest|taco|"
    r"bitcoin|btc\b|polymarket|defence stocks|defense stocks|airline stocks)")
NON_EVENT = _rx(
    r"(santa claus|anxious|clippers|ballmer|potato|holiday retail|tax cuts|leverage|pasadena|economists|"
    r"\b2027\b|in focus|could back|speculate|retail traders|reshuffles|euv capacity|cargo thieves|deepseek|"
    r"own nvidia|watch export|hottest stock|covid-19 darling|accounting risk|file photo|press digest|key facts|"
    r"weekly recap|\bgold\b.{0,30}(fed|rate)|fed.{0,40}\bgold\b|forget |new worry|dominate|investors eye|minutes dominate)")
MEGA_MINOR = _rx(r"(rises 0\.\d%|falls 0\.\d%|up 0\.\d%|down 0\.\d%|\(dec \d|reshuffle|organization|euv|capacity)")


def _index_pct(t: str) -> float:
    best = 0.0
    for m in INDEX_PCT.finditer(t):
        for g in (m.group(5), m.group(6)):
            if g:
                try:
                    best = max(best, float(g))
                except ValueError:
                    pass
    return best


# --- wersja 1.11: szum bez wpływu na US100 -------------------------------------
NOISE_111 = _rx(
    r"(fed bids for|\bfed bids\b|effective fed funds|secured overnight financing|\bsofr\b|"
    r"\b(ceo|chief executive|cfo|director|insider|executive)\b.{0,40}\b(sold|sells|sale of|bought)\b.{0,30}(stock|shares)|"
    r"sold \$[\d.,]+ (million|billion) of stock|"
    r"hasn.t used up its market risk|inflation dilemma|\bi.m a cpa\b|"
    r"crypto stocks|bitcoin drops|"
    r"space sector|rocket lab|intuitive machines|"
    r"stock market news for [a-z]{3} \d|"
    r"\((jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2}\)\s*$|"
    r"equal-weight etf|healthcare stocks have history|"
    r"\bstocks for investors\b|\b\d+ (us |u\.s\. )?.{0,40}stocks (for|to) (investors|buy|watch)|"
    r"\b(ceo|chief executive)\b.{0,50}\bgifts?\b.{0,30}shares)")

# ważne depesze geopolityczne, których nie wolno zgubić ani scalić z porannym atakiem
GEO_KEEP_111 = _rx(
    r"(severs? diplomatic|cuts? diplomatic ties|diplomatic ties|breaks? (off )?diplomatic|"
    r"constructive dialogue|open to .{0,20}dialogue|willing to .{0,30}dialogue|"
    r"more (us |u\.s\. |american )?strikes|not finished|phase one starts|"
    r"orders us diplomats|expel\w* .{0,20}diplomats)")
GEO_POSITIVE_111 = _rx(r"(constructive dialogue|dialogue with (the )?us|want(s)? peace|peace talks|cease-?fire|de-?escalat)")
GEO_NEGATIVE_111 = _rx(r"(severs? diplomatic|cuts? diplomatic ties|diplomatic ties|more (us |u\.s\. |american )?strikes|not finished|phase one starts|orders us diplomats)")

FALLING_111 = _rx(r"(under pressure|\bfall|\bfell|\bdrop|\bslip|\bdip|\bslide|\bsink|plunge|tumble|decline|lower|losses|sell-?off|selloff|slump|falter|weigh)")
RISING_111 = _rx(r"(\brise|\brose|\bgain|\bjump|rally|rebound|higher|surge|soar|climb)")


def is_geo_keep(title: str) -> bool:
    t = (title or "").lower()
    return bool(GEO_KEEP_111.search(t)) and bool(re.search(r"cuba|cuban|havana|iran|israel|taiwan|china|russia|ukraine|trump|u\.?s\.?", t))



_NUM_UNIT_RE = re.compile(r"([-+]?\d+(?:[.,]\d+)?)\s*(%|k|m|b)?", re.I)
_ACTUAL_RE = re.compile(r"\bactual\s*[:=]?\s*([-+]?\d+(?:[.,]\d+)?\s*(?:%|k|m|b)?)", re.I)
_FORECAST_RE = re.compile(r"\b(?:forecast|est\.?|consensus)\s*[:=]?\s*([-+]?\d+(?:[.,]\d+)?\s*(?:%|k|m|b)?)", re.I)
_PREVIOUS_RE = re.compile(r"\b(?:previous|prior)\s*[:=]?\s*([-+]?\d+(?:[.,]\d+)?\s*(?:%|k|m|b)?)", re.I)

_MACRO_PL_NAMES = [
    (r"chicago pmi", "Chicago PMI"),
    (r"crude oil inventories|eia crude", "Zapasy ropy w USA (EIA)"),
    (r"gasoline inventories", "Zapasy benzyny w USA (EIA)"),
    ('\\bcontinu(?:ed|ing|ous)\\s+(?:jobless\\s+|unemployment\\s+)?claims\\b', "Osoby nadal pobierające zasiłek dla bezrobotnych (USA)"),
    (r"initial jobless claims|jobless claims|unemployment claims", "Wnioski o zasiłek dla bezrobotnych (USA)"),
    (r"nonfarm payrolls|non-farm payrolls|\bnfp\b", "Raport z rynku pracy USA (NFP)"),
    (r"unemployment rate", "Stopa bezrobocia w USA"),
    (r"core cpi", "Inflacja bazowa CPI w USA"),
    (r"\bcpi\b|consumer price", "Inflacja CPI w USA"),
    (r"core pce", "Inflacja bazowa PCE w USA"),
    (r"\bpce\b", "Inflacja PCE w USA"),
    (r"core ppi", "Inflacja bazowa PPI w USA"),
    (r"\bppi\b|producer price", "Inflacja PPI w USA"),
    (r"ism manufacturing", "ISM przemysł USA"),
    (r"ism services|ism non-manufacturing", "ISM usługi USA"),
    (r"retail sales", "Sprzedaż detaliczna w USA"),
    (r"\bgdp\b", "PKB USA"),
    (r"pending home sales", "Sprzedaż domów w toku (USA)"),
    (r"existing home sales", "Sprzedaż domów na rynku wtórnym (USA)"),
    (r"new home sales", "Sprzedaż nowych domów (USA)"),
    (r"consumer confidence", "Zaufanie konsumentów w USA"),
    (r"consumer sentiment|michigan", "Nastroje konsumentów w USA (UoM)"),
    (r"jolts", "Wolne miejsca pracy JOLTS (USA)"),
    (r"durable goods", "Zamówienia na dobra trwałe (USA)"),
    (r"philly fed", "Indeks Philly Fed (USA)"),
    (r"empire state", "Indeks NY Empire State (USA)"),
    (r"\bpmi\b", "PMI USA"),
]


def _parse_val_unit(s: str) -> tuple[float | None, str]:
    m = _NUM_UNIT_RE.search(s or "")
    if not m:
        return None, ""
    try:
        v = float(m.group(1).replace(",", "."))
    except ValueError:
        return None, ""
    return v, (m.group(2) or "").upper()


def _pl_val(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").strip()).replace(".", ",")


MINOR_MACRO_DATA = _rx(
    r"(\bcushing\w*|"
    r"\b(gasoline|diesel|distillates?|distillate fuel|heating oil|natural gas|nat ?gas|lng|refined products?|refinery)\b"
    r".{0,45}\b(inventor\w*|stocks?|storage|utili[sz]ation)\b|"
    r"zapas\w* (benzyny|destylat\w*|gazu|oleju opałowego)|"
    r"\bsofr\b|secured overnight financing|"
    r"effective (fed(eral)? funds|federal funds)|\beffr\b|efektywn\w* stop\w*|"
    r"\bfed\b.{0,50}\b(bills?|t-bills?)\b|"
    r"\b(fed|ny fed|new york fed|federal reserve)\b.{0,45}\b(reverse repo|repo operations?|bill purchases?)\b|"
    r"\bbill (purchases?|operations?|offer\w*)\b)")
HEADLINE_CRUDE = _rx(r"(\beia\b.{0,30}\bcrude\b|\bcrude oil inventories\b|\bus crude (oil )?(inventories|stocks?)\b|\beia oil inventories\b)")
FED_ROUTINE = _rx(r"(\bsofr\b|secured overnight financing|effective (fed(eral)? funds)|\beffr\b|\bfed\b.{0,50}\b(bills?|t-bills?)\b)")


def is_minor_macro(title: str) -> bool:
    t = (title or "").lower()
    if not MINOR_MACRO_DATA.search(t):
        return False
    data = bool(DATA_PRINT.search(t)) or bool(FED_ROUTINE.search(t)) or bool(re.search(r"\bfed\b|\bcushing\b|w cushingu", t))
    if not data:
        return False
    if not DATA_PRINT.search(t) and re.search(r"\b(nasdaq|s&p 500|wall street|us stocks)\b", t):
        return False
    return True


def missing_value(v) -> bool:
    return str(v if v is not None else "").strip().lower() in (
        "", "-", "--", "---", "–", "—", "n/a", "na", "none", "null", "?", "brak")


def remove_missing_forecast(text: str) -> str:
    if not text:
        return text
    missing = r"(?:--|[-–—?]|n/a|brak)"
    # usuń brakującą prognozę, ale zachowaj prawdziwe wartości, także ujemne
    s = re.sub(r",\s*prognoza\s*:?\s*" + missing + r"(?=\s*(?:[,);.]|$))", "", text, flags=re.I)
    s = re.sub(r"\bprognoza\s*:?\s*" + missing + r"\s*,\s*", "", s, flags=re.I)
    s = re.sub(r"\s*\(\s*prognoza\s*:?\s*" + missing + r"\s*\)", "", s, flags=re.I)
    s = re.sub(r"\s*[;,]?\s*\bprognoza\s*:?\s*" + missing + r"(?=\s*(?:[;.)]|$))", "", s, flags=re.I)
    return s.replace("(,", "(").strip()


def parse_macro_actual(title: str) -> dict | None:
    """Parsuje odczyty makro z depesz FinancialJuice: 'Actual X (Forecast Y, Previous Z)'.
    Zwraca słownik z oceną zaskoczenia, wpływem (3 lub 4), kierunkiem i czystym tytułem PL, albo None."""
    raw = strip_wire_prefix(title)
    if not raw:
        return None
    t = raw.lower()
    ma = _ACTUAL_RE.search(raw)
    if not ma:
        return None
    minor = is_minor_macro(raw)
    us_like = minor or bool(US_MARK.search(t)) or bool(re.search(r"chicago pmi|eia crude|philly fed|empire state|ism |jolts|nonfarm|non-farm", t))
    if not us_like:
        return None
    if FOREIGN_ECON.search(t) and not US_MARK.search(t):
        return None
    if not minor and not (MAJOR_US_PRINT.search(t) or MACRO.search(t)):
        return None

    actual_str = ma.group(1).strip()
    mf = _FORECAST_RE.search(raw)
    mp = _PREVIOUS_RE.search(raw)
    forecast_str = mf.group(1).strip() if mf else ""
    prev_str = mp.group(1).strip() if mp else ""

    a_val, a_unit = _parse_val_unit(actual_str)
    f_val, f_unit = _parse_val_unit(forecast_str) if forecast_str else (None, "")

    is_inflation_or_claims = bool(re.search(r"\bcpi\b|\bpce\b|\bppi\b|inflation|unemployment|jobless|initial claims", t))
    is_oil = bool(re.search(r"crude oil inventories|eia crude|oil inventories|gasoline inventories", t))
    is_pmi = bool(re.search(r"\bpmi\b|\bism\b|confidence|sentiment|philly fed|empire state", t))
    is_jobs = bool(re.search(r"nonfarm|non-farm|\bnfp\b|\badp\b", t))

    diff = None
    big_surprise = False
    surprise_pl = ""
    direction = "NEUTRALNY"

    if a_val is not None and f_val is not None:
        diff = a_val - f_val
        if abs(diff) < 1e-6:
            surprise_pl = "zgodnie z prognozą"
        elif diff > 0:
            surprise_pl = "powyżej prognozy"
        else:
            surprise_pl = "poniżej prognozy"

        if is_oil:
            big_surprise = abs(diff) >= 2.0
            if abs(diff) >= 1.5:
                direction = "SPADKOWY" if diff > 0 else "WZROSTOWY"
        elif is_pmi:
            big_surprise = abs(diff) >= 1.5
            if abs(diff) >= 0.5:
                direction = "WZROSTOWY" if diff > 0 else "SPADKOWY"
        elif is_jobs:
            big_surprise = abs(diff) >= 35.0
            if abs(diff) >= 10.0:
                direction = "WZROSTOWY" if diff > 0 else "SPADKOWY"
        elif is_inflation_or_claims:
            if a_unit == "K":
                big_surprise = abs(diff) >= 15.0
                if abs(diff) >= 5.0:
                    direction = "SPADKOWY" if diff > 0 else "WZROSTOWY"
            else:
                big_surprise = abs(diff) >= 0.2
                if abs(diff) >= 0.05:
                    direction = "SPADKOWY" if diff > 0 else "WZROSTOWY"
        elif a_unit == "%":
            big_surprise = abs(diff) >= 0.2
            if abs(diff) >= 0.05:
                direction = "WZROSTOWY" if diff > 0 else "SPADKOWY"
        else:
            rel = abs(diff) / max(abs(f_val), 1.0)
            big_surprise = rel >= 0.15 and abs(diff) >= 0.5
            if rel >= 0.05:
                direction = "WZROSTOWY" if diff > 0 else "SPADKOWY"

    headline_crude = bool(HEADLINE_CRUDE.search(t)) and not minor
    extreme = False
    if headline_crude:
        # Zapasy ropy są dla US100 tylko pośrednim, drugorzędnym czynnikiem.
        factor = {"K": 0.001, "B": 1000.0}.get(a_unit, 1.0)
        extreme = diff is not None and abs(diff) * factor >= 4.0
        big_surprise = False
        direction = "NEUTRALNY"
    if minor:
        big_surprise = False
        direction = "NEUTRALNY"

    label_pl = None
    for pat, pl in _MACRO_PL_NAMES:
        if re.search(pat, t):
            label_pl = pl
            break
    if not label_pl:
        prefix = raw[:ma.start()].strip(" :-–")
        label_pl = prefix or "Odczyt makro USA"

    details = []
    if forecast_str:
        details.append(f"prognoza {_pl_val(forecast_str)}")
    if prev_str:
        details.append(f"poprzednio {_pl_val(prev_str)}")
    paren = f" ({', '.join(details)})" if details else ""
    tail = f" – {surprise_pl}" if surprise_pl else ""
    title_pl = f"{label_pl}: {_pl_val(actual_str)}{paren}{tail}"
    if minor:
        prefix = raw[:ma.start()].strip(" :-–")
        label_pl = prefix or label_pl
        title_pl = f"{label_pl}: {_pl_val(actual_str)}{paren}{tail}"

    result = {
        "label_pl": label_pl,
        "actual": actual_str,
        "forecast": forecast_str,
        "previous": prev_str,
        "diff": diff,
        "big_surprise": big_surprise,
        "surprise_pl": surprise_pl,
        "impact": 2 if minor else (4 if big_surprise else 3),
        "direction": direction,
        "title_pl": title_pl,
    }
    if headline_crude:
        result["secondary"] = True
        result["extreme_surprise"] = bool(extreme)
    return result


def classify(title: str, desc: str = "") -> dict:
    """Zwraca {keep, impact, direction, topic, reason}. impact 1-5; keep tylko gdy impact >= 3."""
    raw_with_outlet = strip_wire_prefix(title)
    outlet_text = (raw_with_outlet + " " + (desc or "")).lower().replace("wall street journal", "wsj")
    has_major_outlet = bool(MAJOR_OUTLET.search(outlet_text))
    raw = _strip_source(raw_with_outlet)
    raw = re.sub(r"\s+", " ", raw).strip()
    t = raw.lower().replace("’", "'").replace("‘", "'")
    t = t.replace("wall street journal", "wsj")
    res = {"keep": False, "impact": 1, "direction": "NEUTRALNY", "topic": "", "reason": ""}

    def drop(reason):
        res["reason"] = reason
        return res

    if len(t) < 12:
        return drop("za krótki")
    if is_minor_macro(raw_with_outlet):
        res["impact"] = 2
        return drop("drobny odczyt bez istotnego wpływu na US100")
    # wersja 1.11: kluczowe depesze geopolityczne zawsze zostają (także gdy zawierają "could")
    if is_geo_keep(raw):
        if GEO_POSITIVE_111.search(t) and not GEO_NEGATIVE_111.search(t):
            direction = "WZROSTOWY"
        elif GEO_NEGATIVE_111.search(t):
            direction = "SPADKOWY"
        else:
            direction = "NEUTRALNY"
        res.update({"keep": True, "impact": 4, "direction": direction, "topic": "geopolityka", "reason": "ważna depesza geopolityczna"})
        return res
    # wersja 1.14: natychmiastowe parsowanie odczytów makro USA z FinancialJuice ("Actual X (Forecast Y, Previous Z)")
    macro_act = parse_macro_actual(title)
    if macro_act is not None:
        res.update({
            "keep": True,
            "impact": macro_act["impact"],
            "direction": macro_act["direction"],
            "topic": "makro USA",
            "reason": "odczyt makro USA z zaskoczeniem" if macro_act["big_surprise"] else "odczyt makro USA",
            "macro_actual": macro_act,
        })
        return res
    if NOISE_111.search(t):
        return drop("szum bez wpływu na US100 (operacje Fed, sprzedaż akcji przez zarząd, opinia, stara data)")
    advice_input = raw.replace("’", "'")
    data_print = bool(DATA_PRINT.search(t))
    if data_print:
        advice_input = re.sub(r"\bforecast\b", "prognoza-odczytu", advice_input, flags=re.I)
    if ADVICE.search(advice_input) or NON_EVENT.search(t) or re.search(r"recap|stabili[sz]", t):
        return drop("porada/opinia/prognoza/pytanie")

    noise = minor_news_reason(t)
    if noise:
        return drop(noise)
    if FJ_PRODUCT.search(t):
        return drop("wykres/aukcja/produkt bez wpływu na US100")
    if re.search(r"\?\s*explained\b|[:\-–]\s*explained\b|\bexplained\s*$", t):
        return drop("artykuł wyjaśniający")
    # portfelowe sprzedaże jednego inwestora, obejmujące wiele różnych spółek
    if re.search(r"\b(disposed (of )?shares in|sold (its )?stakes in)\b", t) and t.count(",") >= 4:
        return drop("zmiana portfela pojedynczego inwestora")
    us_mark = bool(US_MARK.search(t))
    if FOREIGN_ECON.search(t) and not us_mark and (data_print or MACRO.search(t) or re.search(r"interest rate|rate (cut|hike)|inflation|retail sales|\bgdp\b|\bcpi\b|\bpmi\b", t)):
        return drop("drobne dane makro spoza USA")
    if data_print and not us_mark:
        return drop("odczyt danych spoza USA")

    us_index = bool(US_INDEX.search(t))
    foreign = bool(FOREIGN_MARKET.search(t))
    if foreign and not us_index:
        return drop("lokalny rynek zagraniczny")
    if SIDE_ASSET.search(t) and not re.search(r"stocks|futures|nasdaq|s&p|wall street|equit", t):
        # złoto, bitcoin, dolar, ropa bez rynku akcji: tylko prawdziwy szok naftowy
        if not (OIL.search(t) and OIL_SHOCK.search(t) and not re.search(r"stabil|edge|barely", t)):
            return drop("złoto/krypto/waluty bez wpływu na US100")

    fed = bool(FED.search(t)) and not (FOREIGN_CB.search(t) and not re.search(r"\bfed\b|federal reserve|fomc|powell|warsh", t))
    macro = bool(MACRO.search(t)) and not FOREIGN_CB.search(t) and not re.search(r"holiday retail|visa|mastercard", t)
    military = bool(re.search(
        r"\bstrikes?\b|\bstruck\b|military|missiles?|airstrikes?|invasion|invades?|\bwar\b|drone|"
        r"attack(s|ed)? (on|against)|\battack on\b|us attack|u\.s\. attack|strikes on",
        t))
    geo = military and bool(GEO_MAJOR_PLACE.search(t))
    policy = bool(POLICY.search(t))
    oil = bool(OIL.search(t))
    mega = bool(MEGA.search(t))
    semis = bool(SEMIS.search(t))
    move = bool(MOVE.search(t))
    fut_move = bool(US_FUTURES_MOVE.search(t)) and us_index and not COMPANY_SUBJECT.search(raw)
    if COMPANY_SUBJECT.search(raw) and not re.search(r"futures", t):
        fut_move = False
    idx_pct = _index_pct(t) if (fut_move or us_index) and not COMPANY_SUBJECT.search(raw) else 0.0
    pcts = _pcts(t)
    big_pct = max(pcts) if pcts else 0.0

    impact = 0
    topic = ""
    if fut_move:
        impact, topic = 3, "kontrakty/indeksy USA"
        if idx_pct >= 2.0:
            impact = 5
        elif idx_pct >= 1.0 or geo or policy:
            impact = 4
    if geo:
        if (GEO_REACTION.search(t) or MINOR_GEO.search(t)) and not fut_move:
            if impact == 0:
                return drop("reakcja dyplomatyczna lub poboczny temat bez wpływu na rynek")
        else:
            gi = 4 if re.search(r"\bu\.?s\.?\b|\bus\b|trump|american", t) or fut_move else 3
            if re.search(r"invasion|invades?|declares war|nuclear (strike|attack|war)", t):
                gi = 5
            if (SIDE_ASSET.search(t) or re.search(r"\boil\b", t)) and not re.search(r"stocks|nasdaq|s&p|wall street|equit", t):
                gi = min(gi, 3)
            if gi > impact:
                impact, topic = gi, "geopolityka"
    if policy:
        pi = 3
        if re.search(r"become law|becomes law|takes? effect|impose|announc|new .{0,20}(curbs|tariffs|restrictions)|strict|loom|retaliat|trade war", t) or fut_move or (semis and move):
            pi = 4
        if pi > impact:
            impact, topic = pi, "cła/eksport"
    if fed:
        fi = 3
        if FED_DECISION.search(t):
            fi = 5
        if fi > impact:
            impact, topic = fi, "Fed/stopy"
    if macro:
        mi = 3
        if MACRO_SURPRISE.search(t) or fut_move:
            mi = 4
        if mi > impact:
            impact, topic = mi, "makro USA"
    if oil and OIL_SHOCK.search(t) and not re.search(r"stabil|edge|barely|little changed", t):
        oi = 4 if big_pct >= 4 or re.search(r"shock|soar|plunge|skyrocket", t) else 3
        if oi > impact:
            impact, topic = oi, "ropa"
    if re.search(r"military university|seeks nvidia|despite us export", t) and impact <= 4 and not fut_move:
            impact = min(impact, 3) if impact else 0
    if mega and impact < 4:
        if MEGA_MINOR.search(t):
            pass
        elif move or MEGA_EVENT.search(t):
            mi = 3
            if move and big_pct >= 3.0 and not re.search(r"in 2026|year|month|week|from", t):
                mi = 4
            if mi > impact:
                impact, topic = mi, "megaspółka"
    # wersja 1.14: depesze z dużych redakcji (NYT, WSJ, Bloomberg, Reuters, FT, The Information)
    # o megaspółkach i liderach AI zawsze zostają z wpływem co najmniej 3
    if has_major_outlet and AI_LEADERS.search(t) and impact < 3:
        ai_imp = 4 if re.search(r"cut(s|ting)? off|cuts? access|ban(s|ned)?|breach|hack|probe|lawsuit|antitrust|covert|secret", t) else 3
        impact, topic = ai_imp, "megaspółka"
    if semis and move and impact < 3 and not foreign:
        impact, topic = 3, "półprzewodniki"
    if semis and move and (big_pct >= 3.0 or re.search(r"crash|plunge|selloff|sell-off|rout", t)) and impact < 4:
        impact, topic = 4, "półprzewodniki"

    deesc = bool(DEESC.search(t)) and bool(MAJOR_ACTOR.search(t)) and not DEESC_WEAK.search(t)
    if deesc and impact < 4:
        impact, topic = (4 if re.search(r"trump|\bu\.?s\.?\b|\bus\b|rubio|white house|cuba|iran|china|russia", t) else 3), "deeskalacja"
    presser = bool(PRESSER.search(t)) and bool(MAJOR_ACTOR.search(t))
    if presser and impact < 3:
        impact, topic = 3, "zapowiedź/konferencja"
    if data_print and us_mark and MAJOR_US_PRINT.search(t) and impact < 3:
        impact, topic = 3, "makro USA"
    if us_mark and MAJOR_US_PRINT.search(t) and not FOREIGN_ECON.search(t) and impact < 3 and not re.search(r"holiday retail", t):
        impact, topic = 3, "makro USA"
    fed_speech = bool(re.search(r"(powell|warsh|fed chair|fomc minutes|fed minutes)", t)) and bool(re.search(r"\b(says|said|speech|speaks|remarks|minutes|testimony|warns|signals)\b", t))
    if fed_speech and impact < 3:
        impact, topic = 3, "Fed/stopy"

    if has_major_outlet and AI_LEADERS.search(t) and impact < 4 and re.search(r"cut(s|ting)? off|cuts? access|ban(s|ned)?|breach|hack|probe|lawsuit|antitrust|covert|secret", t):
        impact = 4
        if not topic:
            topic = "megaspółka"
    if has_major_outlet and AI_LEADERS.search(t) and re.search(
            r"\bcut(?:s|ting)?\b.{0,60}\boff\b|\b(?:cuts?|cut|suspend\w*|block\w*|restrict\w*)\b.{0,40}\baccess\b", t):
        impact = max(impact, 4)
        if not topic:
            topic = "megaspółka"
    if impact < MIN_SHOW_IMPACT:
        res["reason"] = "brak realnego wpływu na US100"
        res["impact"] = max(impact, 1)
        return res

    down = bool(EQUITY_DOWN.search(t))
    up = bool(EQUITY_UP.search(t))
    # wersja 1.11: "stocks under pressure ... dollar gains" to spadek rynku akcji, nie wzrost
    if re.search(r"(stocks|shares|futures|equities|markets)\b.{0,30}under pressure", t):
        down, up = True, False
    if down and not up:
        direction = "SPADKOWY"
    elif up and not down:
        direction = "WZROSTOWY"
    elif down and up:
        direction = "NEUTRALNY"
    else:
        bear = len(BEAR.findall(t))
        bull = len(BULL.findall(t))
        direction = "SPADKOWY" if bear > bull else ("WZROSTOWY" if bull > bear else "NEUTRALNY")
    # wersja 1.9: deeskalacja, pokój i wstrzymanie ceł są korzystne dla US100, chyba że indeksy wyraźnie spadają
    if deesc and not down:
        direction = "WZROSTOWY"
    if presser and not deesc and not down and not up:
        direction = "NEUTRALNY"
    direction = apply_macro_pressure(t, direction)
    res.update({"keep": True, "impact": min(impact, 5), "direction": direction, "topic": topic, "reason": "ok"})
    return res


def is_relevant(title: str, desc: str = "") -> bool:
    return classify(title, desc)["keep"]


def category_for(c: dict) -> str:
    if c["impact"] >= 4:
        return "WAŻNE"
    if c["topic"] in ("Fed/stopy", "makro USA", "cła/eksport"):
        return "MAKRO"
    return "RYNEK"


# --- poprawki tłumaczeń ---------------------------------------------------------
_LEGAL_CHARGE = _rx(r"\b(charg(e|es|ed|ing)|criminal charges)\b")
_FEE_CONTEXT = _rx(r"\b(fees?|pricing|subscription|cost|costs|billing|tariff rates?|electric|utility)\b")


def fix_market_translation(original: str, polish: str) -> str:
    """Poprawia typowe potknięcia tłumacza: charges -> zarzuty (prawo), premarket, chip crash."""
    if not polish:
        return polish
    o = (original or "")
    s = polish
    if _LEGAL_CHARGE.search(o) and not _FEE_CONTEXT.search(o):
        s = re.sub(r"\bpobiera opłatę od\b", "stawia zarzuty", s, flags=re.I)
        s = re.sub(r"\bpobieraj[ąa] opłaty od\b", "stawiają zarzuty", s, flags=re.I)
        s = re.sub(r"\bopłat[aęy]? (karn[aąe]\w*|kryminaln\w*)", lambda m: "zarzuty " + m.group(1), s, flags=re.I)
        s = re.sub(r"\bopłat(a|y|ę|ami|ach)?\b", "zarzuty", s, flags=re.I)
        s = re.sub(r"\bobciąż(a|enia|eń|ył|yła)\b", lambda m: {"a": "oskarża", "enia": "zarzuty", "eń": "zarzutów"}.get(m.group(1).lower(), "oskarżył"), s, flags=re.I)
    if re.search(r"pre-?market|premarket", o, re.I):
        s = re.sub(r"\b(na |w )?rynku przedrynkow\w*", "przed sesją", s, flags=re.I)
        s = re.sub(r"\bprzedrynkow\w*", "przed sesją", s, flags=re.I)
        s = re.sub(r"\bprzed rynkiem\b", "przed sesją", s, flags=re.I)
        s = re.sub(r"\bprzedpremierow\w*", "przed sesją", s, flags=re.I)
        s = re.sub(r"\bpre-?market\b", "przed sesją", s, flags=re.I)
        s = re.sub(r"\bprzed wprowadzeniem na rynek\b", "przed sesją", s, flags=re.I)
        s = re.sub(r"\bprzed otwarciem rynku\b", "przed sesją", s, flags=re.I)
    if re.search(r"chips?\b.{0,12}\b(crash|sell-?off|rout)|\b(crash|sell-?off|rout)\b.{0,20}chips?\b", o, re.I):
        s = re.sub(r"\b(awaria|katastrofa|wypadek|rozbicie) (chipów|półprzewodników|układów)", r"gwałtowny spadek \2", s, flags=re.I)
        s = re.sub(r"\bchipy (ulegają awarii|się rozbijają)", "akcje spółek chipowych gwałtownie spadają", s, flags=re.I)
    if re.search(r"\bsell-?off\b", o, re.I):
        s = re.sub(r"\bwyprzedaż garażowa\b", "wyprzedaż", s, flags=re.I)
    if re.search(r"\bshort(s|ing|ed)?\b", o, re.I):
        s = re.sub(r"\bkrótkie spodenki\b", "krótka pozycja", s, flags=re.I)
    s = re.sub(r"\bDo Jones\b", "Dow Jones", s)
    s = strip_wire_prefix(s)
    s = fix_translation_111(o, s)
    if re.search(r"\bon cuba\b", o, re.I):
        s = re.sub(r"\bna Kubie\b", "w sprawie Kuby", s)
        s = re.sub(r"\bo Kubie\b", "w sprawie Kuby", s)
    if re.search(r"\bcubans\b", o, re.I):
        s = re.sub(r"\bKUBAŃCY\b", "KUBAŃCZYCY", s)
        s = re.sub(r"\bKubańcy\b", "Kubańczycy", s)
    if re.search(r"\bactual\b", o, re.I):
        s = re.sub(r"\bRzeczywist(e|a|y)\b", "odczyt", s, flags=re.I)
        s = re.sub(r"\bAktualn(e|a|y)\b", "odczyt", s, flags=re.I)
    if re.search(r"\bpress conference\b", o, re.I):
        s = re.sub(r"\bkonferencja prasowa\b", "konferencja prasowa", s, flags=re.I)
    return s.replace("\u00a0", " ").strip()


# --- grupowanie tej samej sprawy (poza podobieństwem słów) -----------------------
_STORIES = [
    ("us-military-list-removal", _rx(r"remov\w*.{0,100}(?:military (?:companies |company )?(?:blacklist|list)|list of .{0,30}military)")),
    ("megaspeed", _rx(r"megaspeed|singapore (charges|prosecutors)|chip scandal")),
    ("cuba-press", _rx(r"(press conference|news conference|news briefing|press briefing).*(\bcuba|havana)|(\bcuba|havana).*(press conference|news conference|news briefing|press briefing)")),
    ("cuba-diplomacy", _rx(r"(severs? diplomatic|cuts? diplomatic ties|diplomatic ties|orders us diplomats)")),
    ("cuba-dialogue", _rx(r"(constructive dialogue|dialogue with (the )?us)")),
    ("cuba-escalation", _rx(r"(more (us |u\.s\. |american )?strikes|not finished|phase one starts)")),
    ("cuba-peace", _rx(r"(\bcuba|havana|cuban).*(" + DEESC.pattern.strip("()") + r")|(" + DEESC.pattern.strip("()") + r").*(\bcuba|havana|cuban)")),
    ("cuba", _rx(r"\bcuba|havana")),
    ("chipbill", _rx(r"chip (bill|curbs?|export)|export (curbs?|controls?|restrictions?|bill)|chips? export|ai chip")),
    ("fedenemy", _rx(r"(fed|federal reserve).{0,40}enemy|enemy.{0,40}(fed|federal reserve)")),
    # wersja 1.12: cytat Trumpa "our biggest / most dangerous enemy" bez nazwy Fed w nagłówku
    ("fedenemy", _rx(r"trump.{0,60}\benemy\b|\benemy\b.{0,60}trump")),
]


def story_key(title: str) -> str:
    t = (title or "").lower().replace("’", "'")
    for key, rx in _STORIES:
        if rx.search(t):
            return key
    return ""


def collapse_stories(news: list, title_of, impact_of, window_h: float = 24.0, time_of=None) -> list:
    """Zostawia jeden nagłówek na sprawę (np. zarzuty wobec Megaspeed, ustawa o chipach) w oknie czasowym.
    Wybiera najwyższy wpływ, potem wcześniejszą pozycję na liście (lepiej ocenioną)."""
    best = {}
    for i, n in enumerate(news):
        k = story_key(title_of(n))
        if not k:
            continue
        cur = best.get(k)
        if cur is None or impact_of(n) > impact_of(news[cur]):
            best[k] = i
    keep = []
    for i, n in enumerate(news):
        k = story_key(title_of(n))
        if k and best.get(k) != i:
            if time_of is not None:
                try:
                    dt = abs((time_of(n) - time_of(news[best[k]])).total_seconds()) / 3600.0
                    if dt > window_h:
                        keep.append(n)
                        continue
                except Exception:
                    pass
            continue
        keep.append(n)
    return keep


def fix_translation_111(original: str, polish: str) -> str:
    """Wersja 1.11: poprawki typowych błędów tłumaczenia nagłówków rynkowych."""
    o = original or ""
    s = polish or ""
    ol = o.lower()
    # amerykańska ustawa o chipach dla Chin, nie "chińska ustawa"
    if re.search(r"chip", ol) and re.search(r"bill|law|export|curb", ol):
        s = re.sub(r"\bchińsk(a|ą|iej|ie) ustaw\w*( dotycząc\w*)?", lambda m: {"a": "amerykańska ustawa", "ą": "amerykańską ustawą", "iej": "amerykańskiej ustawy", "ie": "amerykańskie ustawy"}.get(m.group(1), "amerykańska ustawa") + ("" if ("chip" in (m.group(0) or "") or "chip" in s[m.end():m.end()+25].lower()) else " ws. chipów"), s, flags=re.I)
        s = re.sub(r"\bprojekt ustawy ograniczającej eksport chipów", "ustawę ograniczającą eksport chipów", s, flags=re.I)
        s = re.sub(r"\bprzez projekt ustawy\b", "przez ustawę", s, flags=re.I)
    # ataki USA na Kubę, nie "ataki Kuby"
    if re.search(r"cuba", ol) and re.search(r"strike|attack", ol):
        s = re.sub(r"\batak(i|ów|ach|ami)? Kuby\b", lambda m: "atak" + (m.group(1) or "") + " USA na Kubę", s)
        s = re.sub(r"\bpo atakach Kuby\b", "po atakach USA na Kubę", s)
        s = re.sub(r"\b(atak\w*|uderzeni\w*) na Kubie\b", r"\1 na Kubę", s)
        s = re.sub(r"\bChiny ograniczają obroty chipami, a\b", "ograniczenia USA na chipy dla Chin i", s)
        s = re.sub(r"\bChiny ograniczają obroty chipami\b", "ograniczenia USA na chipy dla Chin", s)
        s = re.sub(r"\bdrgawki AI\b", "obawy o AI", s, flags=re.I)
    if re.search(r"markets wrap|market wrap", ol):
        s = re.sub(r":\s*zamknięcie rynków\s*$", ": podsumowanie rynków", s, flags=re.I)
        s = re.sub(r"\bzamknięcie rynków\b", "podsumowanie rynków", s, flags=re.I)
    if re.search(r"\bcharg", ol):
        s = re.sub(r"\bnaliczon\w*\b", "oskarżony", s, flags=re.I)
    if re.search(r"draws fire", ol):
        s = re.sub(r"\bwywołuje ogień\b", "wywołuje krytykę", s, flags=re.I)
    if re.search(r"rips", ol):
        s = re.sub(r"\bzrywa rachunek za chipy\b", "krytykuje ustawę o chipach", s, flags=re.I)
    if re.search(r"yields ease", ol):
        s = re.sub(r"poszybowały w górę od", "oddaliły się od", s, flags=re.I)
        s = re.sub(r"miękkiej boi naftowej", "tańszej ropy", s, flags=re.I)
    s = re.sub(r"\bPrecyzyjny uderzenie\b", "Precyzyjne uderzenie", s)
    s = re.sub(r"\bprecyzyjny uderzenie\b", "precyzyjne uderzenie", s)
    if re.search(r"dallas fed mfg", ol):
        m = re.search(r"actual\s+(-?[\d.,]+)", ol)
        s = "Indeks aktywności biznesowej Dallas Fed" + (f" {m.group(1).replace('.', ',')}" if m else "")
    if re.search(r"stocks rise as chips, inflation keep rally tenuous", ol):
        s = "Akcje rosną, ale chipy i inflacja sprawiają, że rajd jest niepewny"
    if re.search(r"wall st\w* falls as china chip bill", ol):
        s = re.sub(r"półprzewodników", "", s).replace("  ", " ")
    return s


def correct_market_direction(title: str, direction: str) -> str:
    """Wersja 1.11: nagłówek o spadku rynku akcji/kontraktów nie może być WZROSTOWY ani zostać neutralny."""
    t = (title or "").lower().replace("’", "'")
    market = re.search(r"\b(stocks?|shares|futures|equities|nasdaq|s&p|dow|wall st\w*|markets?)\b", t)
    if not market:
        return direction
    falling = bool(FALLING_111.search(t))
    rising = bool(RISING_111.search(t))
    if falling and not rising:
        return "SPADKOWY"
    if falling and rising:
        # np. "dollar gains, equity futures fall": liczy się ruch akcji/kontraktów
        m = re.search(r"(stocks?|shares|futures|equities|nasdaq|s&p|dow)\b[^.;]{0,40}", t)
        seg = m.group(0) if m else t
        if FALLING_111.search(seg) and not RISING_111.search(seg):
            return "SPADKOWY"
    return direction


# --- 29.12: kierunek wpływu danych o inflacji i stopach na US100 -----------------
_MACRO_RISE = r"(?:rise|rises|rising|rose|climb\w*|jump\w*|surg\w*|soar\w*|accelerat\w*|increas\w*|higher|hotter)"
_BROAD_INDEX_MOVE = _rx(
    r"\b(?:nasdaq(?: 100| futures)?|s&p(?: 500)?(?: futures)?|dow(?: jones)?|wall street|"
    r"(?:us |u\.s\. )?(?:stock futures|stocks|equities|markets)|stock futures|futures)"
    r"\b.{0,25}\b(?:rise|rises|rose|gain\w*|jump\w*|rall\w*|rebound\w*|higher|climb\w*|surg\w*|soar\w*|"
    r"fall\w*|fell|drop\w*|slip\w*|dip\w*|slid\w*|sink\w*|sank|plung\w*|tumbl\w*|declin\w*|lower|los\w*)"
)


def macro_pressure_direction(title: str) -> str:
    t = (title or "").lower().replace("’", "'")
    # Mieszane lub łagodniejsze od oczekiwań informacje: zachowaj dotychczasową ocenę.
    if re.search(r"rate cuts?|cuts? (?:interest )?rates|less than expected|lower than expected|softer than expected", t):
        return ""
    foreign = bool(FOREIGN_CB.search(t) or FOREIGN_ECON.search(t)) and not re.search(r"\bfed\b|\bfomc\b|\bus\b|u\.s\.|united states", t)
    if foreign:
        return ""
    hike = r"(?:rate[- ]hikes?|hikes? (?:in )?(?:interest )?rates|interest[- ]rate increases?)"
    rising_hike = bool(
        re.search(hike + r".{0,35}\b" + _MACRO_RISE + r"\b", t)
        or re.search(r"\b(?:odds|chance\w*|bets?|expectations?|probability)\b.{0,35}\b" + hike, t)
           and re.search(r"\b" + _MACRO_RISE + r"\b", t)
    )
    reduced_hike = bool(re.search(
        hike + r".{0,30}\b(?:fall\w*|fell|drop\w*|declin\w*|eas\w*|reced\w*|fad\w*|wan\w*|diminish\w*|lower|unlikely)\b", t
    )) or bool(re.search(r"\b(?:fewer|no|unlikely|rules out|avoids?)\b.{0,20}" + hike, t))
    inflation = bool(re.search(r"\b(?:inflation|cpi|pce|consumer prices|producer prices)\b", t))
    hot = inflation and bool(
        re.search(r"\b(?:inflation|cpi|pce|prices)\b(?:\s+(?:measure|gauge|data|reading|rate|shows?|show|report)){0,3}.{0,20}?\b" + _MACRO_RISE + r"\b", t)
        or re.search(r"\b(?:hotter|rising|higher|accelerating|soaring)\s+(?:than expected\s+)?(?:us\s+)?(?:inflation|cpi|pce)\b", t)
    )
    cool = bool(re.search(r"\b(?:inflation|cpi|pce|prices)\b.{0,25}\b(?:cool\w*|eas\w*|fell|fall\w*|drop\w*|slow\w*|declin\w*|below)\b", t))
    if (rising_hike and not reduced_hike) or (hot and not cool):
        return "SPADKOWY"
    return ""


def apply_macro_pressure(title: str, direction: str) -> str:
    pressure = macro_pressure_direction(title)
    if pressure:
        m = _BROAD_INDEX_MOVE.search((title or "").lower())
        if m:
            # faktyczny ruch szerokiego rynku USA ma pierwszeństwo
            if re.search(r"\b(?:fall\w*|fell|drop\w*|slip\w*|dip\w*|slid\w*|sink\w*|sank|plung\w*|tumbl\w*|declin\w*|lower|los\w*)\b", m.group(0)):
                return "SPADKOWY"
            return "WZROSTOWY"
        return pressure
    return direction


_correct_market_direction_111 = correct_market_direction


def correct_market_direction(title: str, direction: str) -> str:
    return apply_macro_pressure(title, _correct_market_direction_111(title, direction))


_fix_market_translation_111 = fix_market_translation


def fix_market_translation(original: str, polish: str) -> str:
    s = _fix_market_translation_111(original, polish)
    if not s:
        return s
    o = (original or "").lower().replace("’", "'")
    if re.search(r"\b(?:u\.?s\.?|united states|pentagon|american|washington)\b", o) and re.search(r"chin(?:a|a's|ese)", o) and re.search(r"military (?:company |companies )?(?:blacklist|list)", o):
        # To amerykańska lista chińskich firm, a nie lista prowadzona przez Chiny.
        forms = [
            (r"chińskiej czarnej listy (?:wojskowej|militarnej)", "amerykańskiej listy chińskich firm powiązanych z wojskiem"),
            (r"chińską czarną listę (?:wojskową|militarną)", "amerykańską listę chińskich firm powiązanych z wojskiem"),
            (r"chińska czarna lista (?:wojskowa|militarna)", "amerykańska lista chińskich firm powiązanych z wojskiem"),
            (r"chińskiej liście (?:wojskowej|militarnej)", "amerykańskiej liście chińskich firm powiązanych z wojskiem"),
            (r"chińskiej listy (?:wojskowej|militarnej)", "amerykańskiej listy chińskich firm powiązanych z wojskiem"),
            (r"chińską listę (?:wojskową|militarną)", "amerykańską listę chińskich firm powiązanych z wojskiem"),
        ]
        for pat, repl in forms:
            def sub(m, repl=repl):
                return repl[0].upper() + repl[1:] if m.group(0)[0].isupper() else repl
            s = re.sub(r"\b" + pat, sub, s, flags=re.I)
    if re.search(r"\blast month\b", o) and not re.search(r"year|annual|y/y|yoy|12[- ]month", o):
        s = re.sub(r"(\d+(?:[.,]\d+)?\s?%)\s+(?:r/r|rok do roku)\b", r"\1 w ostatnim miesiącu", s, flags=re.I)
    return s


# --- 29.12: rentowności obligacji i eskalacja konfliktu handlowego ---------------
def trade_and_yield_pressure(title: str) -> bool:
    t = (title or "").lower().replace("’", "'")
    foreign_yield = bool(re.search(
        r"\b(japan\w*|german\w*|bund\w*|uk|british|gilt\w*|euro\w*|china|chinese|india\w*)\b", t
    )) and bool(re.search(r"\byields?\b", t))
    rising_yields = bool(re.search(
        r"\b(?:(?:us|u\.s\.|american|10-year|2-year|30-year|long-term|short-term)\s+)*"
        r"(?:treasury|bond|treasuries)\s+(?:bond\s+)?yields?\s+"
        r"(?:(?:continue to|keep|further|sharply|again)\s+)?"
        r"(?:rise|rises|rising|rose|climb\w*|jump\w*|surg\w*|soar\w*|increase\w*)\b", t
    )) or bool(re.search(r"\b(?:rising|higher|soaring)\s+(?:us\s+|u\.s\.\s+)?(?:treasury|bond)\s+yields?\b", t))
    yields_reverse = bool(re.search(
        r"\byields?\b.{0,45}\b(?:then|before)\s+(?:fall\w*|fell|drop\w*|eas\w*|reced\w*|retreat\w*)\b", t
    ))
    if rising_yields and not foreign_yield and not yields_reverse:
        return True

    china = bool(re.search(r"\bchin(?:a|a's|ese)\b|\bbeijing\b", t))
    if not china:
        return False
    restrictions = r"(?:chip\s+(?:curbs?|restrictions?|controls?|bans?)|export\s+(?:curbs?|restrictions?|controls?|bans?)|tariffs?)"
    tougher = bool(re.search(
        r"\b(?:tougher|stricter|tightened|harsher|expanded)\s+"
        r"(?:(?:u\.?s\.?|american|new|ai|advanced)\s+)*" + restrictions, t
    )) or bool(re.search(
        r"\b(?:tighten\w*|toughen\w*|expand\w*)\s+"
        r"(?:(?:u\.?s\.?|american|new|ai|advanced|china|chinese)\s+)*" + restrictions, t
    )) or bool(re.search(
        restrictions + r".{0,35}\b(?:put\w*|pose\w*|jeopardi\w*|threaten\w*)\b.{0,45}\b(?:truce|deal|agreement)\b", t
    ))
    escalation = bool(re.search(
        r"\b(?:escalat\w*|worsen\w*|intensify\w*|intensif\w*)\b.{0,35}\btrade (?:war|dispute|tensions|conflict)\b"
        r"|\btrade (?:war|dispute|tensions|conflict)\b.{0,20}\b(?:escalat\w*|worsen\w*|intensif\w*)\b", t
    ))
    easing = bool(re.search(
        r"\b(?:de-?escalat\w*|eases?|easing|eased|lifts?|lifted|removes?|removed|suspend\w*|avoids?|avoided|"
        r"no longer|not escalate|denies|denied|without escalating|ends?|ended)\b", t
    ))
    return (tougher or escalation) and not easing


_apply_macro_pressure_morning = apply_macro_pressure


def apply_macro_pressure(title: str, direction: str) -> str:
    result = _apply_macro_pressure_morning(title, direction)
    if not trade_and_yield_pressure(title):
        return result
    t = (title or "").lower().replace("’", "'")
    # Zgłoszony ruch szerokiego rynku akcji ma pierwszeństwo przed ogólną oceną.
    broad = re.compile(
        r"\b(?:nasdaq(?: 100| futures)?|s&p(?: 500)?(?: futures)?|dow(?: jones)?|wall street|"
        r"(?:us |u\.s\. )?(?:stock futures|stocks|equities|markets)|stock futures|stocks|markets)"
        r"\b.{0,25}?\b(?P<move>rise|rises|rose|gain\w*|jump\w*|rall\w*|rebound\w*|higher|climb\w*|surg\w*|soar\w*|"
        r"fall\w*|fell|drop\w*|slip\w*|dip\w*|slid\w*|sink\w*|sank|plung\w*|tumbl\w*|declin\w*|lower|los\w*)\b"
    )
    m = broad.search(t)
    if m:
        prefix = t[:m.start()]
        # Indywidualny sektor (np. rare earth stocks) nie reprezentuje całego US100.
        sector = bool(re.search(
            r"\b(?:rare earth|bank\w*|defense|defence|energy|semiconductor|chip\w*|tech|technology|"
            r"chinese|european|asian|japanese|consumer|industrial|mining|oil)\s+$", prefix
        ))
        is_generic = bool(re.fullmatch(r"stocks|markets", m.group(0).split()[0]))
        generic_start = not is_generic or not prefix.strip() or bool(re.search(r"(?:[,:;]\s*|\b(?:as|and|while)\s+)$", prefix))
        if not sector and generic_start:
            if re.match(r"fall|fell|drop|slip|dip|slid|sink|sank|plung|tumbl|declin|lower|los", m.group("move")):
                return "SPADKOWY"
            return "WZROSTOWY"
    return "SPADKOWY"



# --- 29.12 wieczór: kolejne błędne tłumaczenia, powtórzenia i drobne wiadomości ---
def minor_news_reason(t: str) -> str:
    t = (t or "").lower().replace("’", "'")
    broad = bool(re.search(r"\b(nasdaq|s&p 500|wall street|stock futures|us stocks|u\.s\. stocks)\b", t))
    if re.search(r"\bcathie wood\b|\bark invest\b", t) and re.search(r"\b(bets?|buys?|bought|buys? up|sells?|sold|scoops?|loads?|dumps?|picks up|snaps up)\b", t) and not broad:
        return "zmiana portfela pojedynczego inwestora"
    if re.search(r"\btransfer(?:s|red)?\b.{0,60}\bshares\b.{0,60}\b(no consideration|family trust|trust|gift|charit\w*)", t) and not broad:
        return "prywatny transfer akcji"
    if re.search(r"^\s*(?:\w+\s+)?rewind\s*[-–:]|\bstock take today\b", t):
        return "powtórka programu"
    if re.search(r"^(?:apple|microsoft|nvidia|alphabet|google|amazon|meta|tesla)(?:\s*\([^)]*\))?\s+(?:surged|rose|jumped|rallied|fell|dropped|slumped)\s+(?:following|after)\s+record\b", t):
        return "retrospektywny artykuł o spółce"
    if re.search(r"\btesla\b.{0,60}\bdoor[- ]handles?\b|\bdoor[- ]handles?\b.{0,60}\btesla\b", t) and not broad:
        return "drobna informacja o produkcie"
    if re.search(r"\b3 cash[- ]cow\b|\bcash[- ]cow\b.{0,40}\bstocks\b|\bno matter who wins\b.{0,80}\bstocks\b", t):
        return "porada inwestycyjna"
    if re.search(r"\bpoland\b|\btusk\b|\bpolish\b", t) and not broad:
        if re.search(r"\b(?:prepared|ready|willing)\b.{0,30}\bhost\b.{0,30}\b(?:us|u\.s\.|american|military)\b", t):
            return "lokalna informacja bez wyraźnego wpływu na US100"
        if re.search(r"\bdrone\b", t) and re.search(r"\b(evidence|was russian|crashed)\b", t) and not re.search(r"\b(article 4|article 5|invasion|casualties|killed|war on)\b", t):
            return "lokalna informacja bez wyraźnego wpływu na US100"
    return ""


_story_key_293 = story_key


def story_key(title: str) -> str:
    t = (title or "").lower().replace("’", "'")
    if re.search(r"\bcxmt\b", t) and re.search(r"\b(?:blacklist|military (?:list|companies)|china military list)\b", t):
        removed = re.search(r"\b(?:remov\w*|drop\w*|took .{0,12}off|takes? .{0,12}off|taken .{0,12}off|delet\w*|strik\w* .{0,20}off)\b", t)
        reversal = re.search(r"\b(?:retaliat\w*|revers\w*|reinstat\w*|lawsuit|sues?|appeal\w*|china (?:responds?|slams?|critic\w*|warns?)|adds?|added back)\b", t)
        if removed and not reversal:
            return "us-military-list-removal"

    k = _story_key_293(title)
    if k:
        return k

    # Poranne omówienia spadków kontraktów z tego samego powodu.
    if re.match(r"\s*(?:u\.?s\.?\s+)?(?:wall street\s+|wall st\.?\s+)?(?:stock\s+|equity\s+|index\s+|nasdaq(?: 100)?\s+|s&p(?: 500)?\s+|dow(?: jones)?\s+)?futures\b", t):
        if re.search(r"\b(?:fall\w*|fell|slip\w*|drop\w*|dip\w*|declin\w*|lower|slid\w*|sink\w*|sank|tumbl\w*|down)\b", t) and not re.search(r"\b(?:rebound\w*|recover\w*|revers\w*)\b|\bfutures\s+(?:rise|rises|rising|higher)\b", t):
            if re.search(r"\byields?\b", t) and re.search(r"\byields?\b.{0,25}\b(?:ris\w*|rose|climb\w*|jump\w*|surg\w*|hit\w*|soar\w*)|\b(?:yields?\s+rise|higher|rising|surging|climbing)\s+(?:(?:bond|treasury|us|u\.s\.)\s+)*yields?\b", t):
                if not re.search(r"\d+(?:\.\d+)?\s*%", t):
                    return "premarket-futures-fall-rising-yields"
    return ""


_fix_market_translation_293 = fix_market_translation


def fix_market_translation(original: str, polish: str) -> str:
    s = _fix_market_translation_293(original, polish)
    if not s:
        return s
    o = (original or "").lower().replace("’", "'")

    if re.search(r"\bchina(?:'s)?\s+(?:ai\s+)?chip curbs\b", o):
        s = re.sub(r",\s*gdy na Wall Street odbijają się spadki cen chipów w Chinach i rentowności obligacji skarbowych\b",
                   " pod presją ograniczeń dotyczących chipów dla Chin i rentowności amerykańskich obligacji", s, flags=re.I)
        s = re.sub(r"\bspadki cen chipów w Chinach\b", "ograniczenia dotyczące chipów dla Chin", s, flags=re.I)
    if re.search(r"\b(?:tougher|stricter|tighter|harsher)\b.{0,40}\b(?:curbs|restrictions|controls)\b", o):
        s = re.sub(r"\bostrożniejs(ze|zych|zymi|zym)\s+(ograniczeni\w*|restrykcj\w*|kontrol\w*)",
                   lambda m: (lambda w: w.capitalize() if m.group(0)[0].isupper() else w)({"ze": "zaostrzone", "zych": "zaostrzonych", "zymi": "zaostrzonymi", "zym": "zaostrzonym"}[m.group(1).lower()]) + " " + m.group(2),
                   s, flags=re.I)
    if re.search(r"\b(?:fed|fomc|federal reserve)\b.{0,15}\bminutes\b|\bminutes\b.{0,15}\b(?:fed|fomc)\b", o):
        s = re.sub(r"\bna minutes (?:Fed|FOMC)\b", lambda m: "na protokół z posiedzenia " + m.group(0).split()[-1], s, flags=re.I)
        s = re.sub(r"\b(?:Fed|FOMC) minutes\b|\bminutes (?:Fed|FOMC)\b", "protokół z posiedzenia Fed", s, flags=re.I)
    if re.search(r"\bgoogle(?:'s)?\s+(?:ai\s+)?(?:code|data|secrets?)\s+theft\b", o):
        s = re.sub(r"\b(kradzież\w*)\s+((?:kodu|danych)(?:\s+AI)?)\s+(?:przez Google|dokonan\w+ przez Google)\b",
                   r"\1 \2 w Google", s, flags=re.I)
    if re.search(r"\bfed\b|\bfederal reserve\b", o):
        s = re.sub(r"\bFedu\b", "Fed", s)

    if re.search(r"\binvestors\b", o):
        s = re.sub(r"\binwestorursi\b", "inwestorzy", s, flags=re.I)
    if re.search(r"\b(?:june|march|september|december) quarter\b", o):
        s = re.sub(r"\bw czerwcu w kwartale\b", "w kwartale zakończonym w czerwcu", s, flags=re.I)
    if re.search(r";\s*[^;]+,\s*[^;]+\s+lead\s*$", o):
        s = re.sub(r";\s*([^;]+?),\s*(?:kierownik|lider|szef)\s+([^;]+)$",
                   lambda m: "; największe spadki notują " + m.group(1) + " i " + m.group(2)
                   if re.search(r"\bfall|drop|declin|slip|lower\b", o)
                   else "; prowadzą " + m.group(1) + " i " + m.group(2), s, flags=re.I)
    if re.search(r"\bodds\b|\bchance\w*\b|\bprobabilit\w*\b", o) and re.search(r"\b(?:climb|rise|jump|increase|surge)s?\s+to\b", o) and not re.search(r"\b(?:will|could|may|expected)\b", o):
        s = re.sub(r"\bwzrosną do (\d+(?:[,.]\d+)?\s?%)", r"rosną do \1", s, flags=re.I)
    return s


_fix_market_translation_3012 = fix_market_translation


def fix_market_translation(original: str, polish: str) -> str:
    return remove_missing_forecast(_fix_market_translation_3012(original, polish))


_story_key_3012 = story_key


def story_key(title: str) -> str:
    t = (title or "").lower()
    if "spacex" in t and re.search(r"\bgrok\b", t) and re.search(r"\b(claude|anthropic)\b", t):
        return "spacex-claude-grok-training"
    if re.search(r"\banthropic\b", t) and "spacex" in t and re.search(r"\bcut\w*\b.*\boff\b|\bcuts? access\b|\bblocked\b", t):
        return "spacex-anthropic-cutoff"
    return _story_key_3012(title)


# --- 30.12: ograniczenie wpływu agregatorów i ogólnych opisów rynku ---
_LOW_QUALITY_SOURCE = re.compile(
    r"google news|biggo|trefis|opening bell daily|newsbreak|quantisnow|moomoo|富途|富途牛牛|"
    r"brief[s]? finance|fxempire|kalkine|marketscreener|msn\b|cryptobriefing|crypto briefing|"
    r"newscord|howl\.link|thestreet|benzinga|seeking alpha|24/7 wall st", re.I)
_MAJOR_WIRE = re.compile(r"^(reuters|bloomberg(?:\.com)?|ap|ap news|associated press|financialjuice|dow jones(?: newswires)?|federal reserve)$", re.I)

_UP = r"(?:rally|rallies|rallied|rallying|rise|rises|rising|rose|gains?|gain(?:ed|ing)?|jump(?:s|ed)?|surge[sd]?|soar(?:s|ed)?|climb(?:s|ed)?|higher|rebound(?:s|ed)?|recover(?:s|ed)?|advanc(?:e|es|ed)|up|green|rosn\w*|wzros\w*|wyżej|drożej\w*|zyskuj\w*|odbi\w*|rajd\w*|podnosz\w*)"
_DOWN = r"(?:fall(?:s|ing|en)?|fell|drop(?:s|ped)?|slid(?:e|es)?|slip(?:s|ped)?|declin\w*|sink(?:s)?|sank|slump\w*|tumbl\w*|lower|los(?:e|es)|plung\w*|retreat\w*|sell-?off|down|mixed|little changed|flat|spad\w*|obniż\w*|taniej\w*|traci\w*|tracą)"
_MOVE = "(?:" + _UP + "|" + _DOWN + r"|\bopen(?:s|ed)?\b|\bturn(?:s|ed)?\b)"
_GROUP = (
    r"(?:(?:ai|artificial intelligence|tech|technology|chip|chips|semiconductor|cybersecurity|us|u\.s\.|american|growth|mega-?cap|big tech|energy|banking|canada|european|asian)[ -]+(?:stocks|shares|equities|names)"
    r"|stocks|shares|equities|stock markets?|markets|futures|nasdaq(?:[- ]100)?(?: futures)?"
    r"|s&p(?: 500)?(?: futures)?|dow(?: jones)?(?: futures)?|wall street"
    r"|akcje(?: ai| spółek ai| technologiczne| sektora ai)?|giełd\w*|kontrakty(?: terminowe)?)"
)


def source_publisher(n: dict) -> str:
    s = str(n.get("source") or "").strip()
    if s.lower().startswith("google news"):
        return s.split("/", 1)[1].strip() if "/" in s else ""
    return s


def is_major_wire(n: dict) -> bool:
    return bool(_MAJOR_WIRE.match(source_publisher(n)))


def is_aggregator(n: dict) -> bool:
    s = str(n.get("source") or "")
    u = str(n.get("url") or "").lower()
    if "biggo" in s.lower() or "biggo.com" in u:
        return True
    # Depesza samej agencji pozostaje depeszą agencji także wtedy, gdy dostarcza ją Google News.
    if is_major_wire(n):
        return False
    return bool(_LOW_QUALITY_SOURCE.search(s)) or "news.google.com/" in u


def market_colour(title: str) -> str:
    """Zwraca WZROSTOWY/SPADKOWY/NEUTRALNY dla ogólnego opisu ruchu rynku, inaczej pusty tekst."""
    t = (title or "").lower().replace("’", "'").strip()
    t = re.sub(r"^(?:snapshot|breaking|update(?: \d+)?|live|stock market today)\s*[:\-–]?\s*", "", t)
    if re.match(r"(?:a |the )?(?:rally|surge|rebound|sell-?off) (?:of|in) (?:ai |tech |us |u\.s\. )?(?:stocks|shares)", t) or re.match(
            r"(?:rally|rajd|wzrost|wzrosty|odbici\w*|spad\w*) (?:akcji|na giełd\w*|nasdaq\w*)", t):
        return "SPADKOWY" if re.match(r"sell-?off|spad", t) else "WZROSTOWY"
    # Temat ruchu musi zaczynać nagłówek, ewentualnie po krótkim określeniu czasu.
    t2 = re.sub(r"^(?:early |late |premarket |after-hours |u\.s\.\s+(?=stock futures))", "", t)
    m = re.match(
        r"(?:the )?(" + _GROUP + r"(?:\s*(?:,|and|&|oraz|i)\s*" + _GROUP + r")*)\b", t2)
    if not m:
        return ""
    rest = t2[m.end():]
    clause = re.split(r";|\bas\b|\bafter\b|\bahead\b|\bbefore\b|\bamid\b|\bmimo\b|(?<=\w)\.\s", rest, maxsplit=1)[0]
    head = " ".join(clause.split()[:9])
    if re.search(r"\b(sees|expects?|forecasts?|predicts?|analysts?)\b", head):
        return ""
    up = re.search(r"\b" + _UP + r"\b", head)
    down = re.search(r"\b" + _DOWN + r"\b", head)
    if not up and not down:
        if (title or "").lower().startswith("stock market today"):
            return "NEUTRALNY"
        return ""
    if up and down:
        if re.search(r"\bmixed\b|\blittle changed\b", head):
            return "NEUTRALNY"
        return "WZROSTOWY" if up.start() < down.start() else "SPADKOWY"
    if down and re.fullmatch(r"mixed|little changed|flat", down.group(0)):
        return "NEUTRALNY"
    return "WZROSTOWY" if up else "SPADKOWY"


# --- 30.12: niejednoznaczne wiadomości polityczne są neutralne ---
_POL_ACTOR = re.compile(
    r"\b(trump|putin|kremlin|white house|biden|vance|rubio|xi jinping|zelensky\w*|netanyahu|"
    r"congress|senate|democrats?|republicans?|cuba\w*|iran\w*|russia\w*|ukraine\w*|israel\w*|"
    r"foreign minist\w*|president|government|geopolitic\w*|diplomats?)\b|"
    r"\b(trum\w* udostępnia|kreml\w*|puty\w*|rosj\w*|kub\w*)\b", re.I)
_POL_CLEAR_MARKET = re.compile(
    r"\b(?:stocks|shares|futures|nasdaq(?:[- ]100)?|s&p(?: 500)?|dow(?: jones)?|wall street|"
    r"equities|markets|stock market|akcje|kontrakty|indeks\w*)\b"
    r"(?:\s+[\w$.,%'-]+){0,4}?\s+"
    r"(?:fall\w*|fell|drop\w*|slid\w*|slip\w*|plunge\w*|tumbl\w*|declin\w*|sink\w*|sank|"
    r"rise[sn]?|rose|rising|jump\w*|gain\w*|rall(?:y|ies|ied)|surge\w*|soar\w*|rebound\w*|"
    r"higher|lower|climb\w*|sell-?off|under pressure|crash\w*)\b", re.I)
_POL_COMMENT = re.compile(
    r"\b(?:charts?|graphs?|photos?|pictures?|videos?|memes?|misleading|"
    r"(?:posts?|posted|tweets?|tweeted|reposts?|shares|shared)\b.{0,45}\b(?:chart|post|photo|video|image|message)|"
    r"elections?|electoral|polls?|campaign|critic\w*|accus\w*|blam\w*|claims?|suggests?|"
    r"brushes off|downplay\w*|dismiss\w*|mocks?|jokes?|"
    r"dialogue|talks?|spoke|spoken|speak\w*|discuss\w*|conversation|"
    r"wants? peace|would like|hopes?|willing|ready to|"
    r"comprehensive settlement|way forward|"
    r"raises? stakes|urges?|calls? on|condemns?|denounc\w*|"
    r"udostępni\w*|wykres\w*|rozmawi\w*|dialog\w*|wybor\w*)\b", re.I)
_POL_CONCRETE = re.compile(
    r"(?:\b(?:launch\w*|conduct\w*|carri\w* out|begins?|started?|starts?|order\w*|struck|hits?|bombed|"
    r"invad\w*| invaded|declared|declares?)\b.{0,35}\b(?:strikes?|attacks?|airstrikes?|war|invasion|military)\b|"
    r"\b(?:invades?|invaded|invasion)\b|"
    r"\bsever\w* (?:diplomatic )?ties\b|\bcuts? diplomatic ties\b|"
    r"\b(?:sign\w*|agreed?|reached|finaliz\w*)\b.{0,35}\b(?:cease-?fire|truce|peace|deal|agreement|treaty)\b|"
    r"\b(?:cease-?fire|truce|peace deal|trade deal)\b.{0,20}\b(?:signed|agreed|reached|takes effect)\b|"
    r"\b(?:impos\w*|announc\w*|introduc\w*|lift\w*|remov\w*|paus\w*|suspend\w*|delay\w*)\b.{0,35}"
    r"\b(?:tariffs?|sanctions?|export (?:curbs?|controls?|restrictions?)|blockade)\b|"
    r"\b(?:closes?|closed|blocks?|blocked|reopens?)\b.{0,25}\b(?:strait|hormuz)\b)", re.I)
_POL_NEGATED = re.compile(
    r"\b(?:not|no|never|without|rejects?|rejected|denies|denied|refuses?|refused)\b"
    r".{0,35}\b(?:cease-?fire|truce|peace|deal|agreement)\b|"
    r"\b(?:cease-?fire|peace talks?|truce)\b.{0,25}\b(?:collaps\w*|fail\w*|stall\w*)\b", re.I)


def political_direction(title: str, direction: str, topic: str = "") -> str:
    t = (title or "").lower().replace("’", "'").replace("‘", "'")
    if not t or direction not in ("WZROSTOWY", "SPADKOWY"):
        return direction
    political = bool(_POL_ACTOR.search(t)) or topic in ("geopolityka", "deeskalacja", "zapowiedź/konferencja")
    if not political:
        return direction
    # "Trump shares a chart" - czasownik, a nie akcje.
    cleaned = re.sub(r"\b(trump|putin|kremlin|white house|biden|vance|rubio|xi)\s+(shares|shared)\b", r"\1 posts", t)
    # Usuń nazwę wykresu lub cytowany slogan, jeśli nagłówek opisuje samą publikację.
    if re.search(r"\b(chart|graph|photo|picture|video|meme)s?\b", cleaned):
        cleaned = re.sub(r"(?:'[^']{1,60}'|\"[^\"]{1,60}\"|“[^”]{1,60}”)", " ", cleaned)
    market = bool(_POL_CLEAR_MARKET.search(cleaned)) or bool(re.search(
        r"\b(?:jumps?|jumped|surges?|surged|soars?|soared|rises?|rose|gains?|gained|falls?|fell|"
        r"drops?|dropped|plunges?|plunged|slides?|slid|rallies|rallied)\s+(?:by\s+)?(?:more than\s+|nearly\s+)?"
        r"[+-]?\d+(?:[.,]\d+)?\s*%", cleaned))
    if market:
        return direction
    if _POL_NEGATED.search(cleaned):
        # Odrzucenie porozumienia nie jest sygnałem wzrostowym.
        if direction == "WZROSTOWY":
            return "NEUTRALNY"
    if _POL_CONCRETE.search(cleaned):
        return direction
    if _POL_COMMENT.search(cleaned):
        return "NEUTRALNY"
    return direction


_classify_before_political = classify


def classify(title: str, desc: str = "") -> dict:
    res = _classify_before_political(title, desc)
    if res.get("direction") and not res.get("macro_actual"):
        res = dict(res)
        res["direction"] = political_direction(title, res["direction"], res.get("topic") or "")
    return res


_correct_before_political = correct_market_direction


def correct_market_direction(title: str, direction: str) -> str:
    corrected = _correct_before_political(title, direction)
    return political_direction(title, corrected)


_fix_market_translation_1910 = fix_market_translation


def fix_market_translation(original: str, polish: str) -> str:
    if (original or "").strip() == "CrowdStrike, Cyber Stocks Rally as Hacks Spread, Nvidia Slips: Stock Market Today":
        return "CrowdStrike i firmy z branży cyberbezpieczeństwa zyskują wraz z nasileniem ataków hakerskich, Nvidia traci: dzisiejsza giełda"
    import news_events
    return news_events.fix_known_polish(original, news_events.fix_tariff_grammar(_fix_market_translation_1910(original, polish)))


_classify_before_promotional = classify


def classify(title: str, desc: str = "") -> dict:
    from news_consistency import is_promotional
    if is_promotional(title):
        return {"keep": False, "impact": 1, "direction": "NEUTRALNY", "topic": "",
                "reason": "reklama produktu inwestycyjnego"}
    return _classify_before_promotional(title, desc)


# v1.17: wspólne reguły kierunku z aplikacją Androida.
_classify_before_shared = classify


def classify(title: str, desc: str = "") -> dict:
    res = _classify_before_shared(title, desc)
    if res.get("direction") and not res.get("macro_actual"):
        from news_consistency import is_promotional
        if not is_promotional(title or ""):
            import shared_news_score
            if shared_news_score.macro_direction(title or ""):
                res = dict(res)
                res["direction"] = shared_news_score.direction(title or "")
    return res


_correct_before_shared = correct_market_direction


def correct_market_direction(title: str, direction: str) -> str:
    import shared_news_score
    import news_cleanup_midday
    stable = news_cleanup_midday.matched(title or "")
    if stable and stable.get("name") in news_cleanup_midday.SUMMARIES:
        return stable["direction"]
    import news_consistency
    if news_consistency._oil_escalation(title or ""):
        return "SPADKOWY"
    if shared_news_score.macro_direction(title or ""):
        return shared_news_score.direction(title or "")
    return _correct_before_shared(title, direction)


# Incydenty z udziałem tankowców na ważnych szlakach dostaw energii.
_classify_before_shipping = classify

def classify(title: str, desc: str = "") -> dict:
    res = _classify_before_shipping(title, desc)
    import news_shipping
    loc = news_shipping.incident(title)
    if loc and not res.get("macro_actual"):
        from news_events import BROAD
        if not BROAD.search(str(title or "")):
            res = dict(res)
            res.update({"keep": True, "impact": max(3, int(res.get("impact") or 0)),
                        "direction": "SPADKOWY", "topic": "geopolityka",
                        "reason": "zagrożenie dla żeglugi i dostaw energii",
                        "shipping_location": loc})
    return res


_classify_before_forum = classify

def classify(title: str, desc: str = "") -> dict:
    import news_cleanup_midday
    if news_cleanup_midday.is_forum({"title_original": title or ""}):
        return {"keep": False, "impact": 1, "direction": "NEUTRALNY", "topic": "",
                "reason": "wpis z forum lub komentarz użytkownika"}
    res = _classify_before_forum(title, desc)
    rule = news_cleanup_midday.matched(title or "")
    if rule and rule.get("name") in news_cleanup_midday.SUMMARIES and not res.get("macro_actual"):
        res = dict(res)
        res["direction"] = rule["direction"]
    return res


# 31.12 wieczór: ten sam filtr przed wyborem kandydatów, w historii i przy publikacji.
_classify_before_evening = classify

def classify(title: str, desc: str = "") -> dict:
    import news_quality_evening
    reason = news_quality_evening.noise_reason(title or "")
    if reason:
        return {"keep": False, "impact": 1, "direction": "NEUTRALNY", "topic": "",
                "reason": reason}
    return _classify_before_evening(title, desc)


# Ogólny wybór niezależny od dostępności Gemini.
_classify_before_durable = classify

def classify(title: str, desc: str = "") -> dict:
    import news_durable
    why = news_durable.reason(title or "")
    res = _classify_before_durable(title, desc)
    if why:
        res = dict(res)
        res["keep"] = False
        res["impact"] = 1
        res["reason"] = why
    return res


# Ewakuacja dyplomatów z głównych obszarów konfliktu jest konkretnym wydarzeniem,
# nawet gdy nagłówek kończy się słowami "security concerns".
_classify_before_diplomatic = classify

def classify(title: str, desc: str = "") -> dict:
    import news_durable
    res = _classify_before_diplomatic(title, desc)
    if news_durable.diplomatic_withdrawal(title or "") and not news_durable.reason(title or ""):
        import news_cleanup_midday
        if not news_cleanup_midday.is_forum({"title_original": title or ""}):
            res = dict(res)
            res.update({"keep": True, "impact": max(3, int(res.get("impact") or 0)),
                        "direction": "SPADKOWY", "topic": "geopolityka",
                        "reason": "wycofanie dyplomatów z powodu zagrożenia"})
    elif news_durable.deescalation_statement(title or "") and not news_durable.reason(title or ""):
        res = dict(res)
        res.update({"keep": True, "impact": max(3, int(res.get("impact") or 0)),
                    "direction": "WZROSTOWY", "topic": "deeskalacja",
                    "reason": "ograniczenie ryzyka działań wojskowych"})
    return res
