"""Niezależny od AI filtr i wybór wiadomości dla US100.

Klasyfikuje rodzaje publikacji, a nie pojedyncze nagłówki. Konkretne decyzje,
odczyty makro i nowe wydarzenia mają pierwszeństwo przed komentarzami.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

def rx(s):
    return re.compile(s, re.I)

MEGA = (r"nvidia|nvda|apple|aapl|microsoft|msft|alphabet|google|amazon|amzn|meta|tesla|"
        r"broadcom|tsmc|amd|micron|anthropic|openai")
MOVE = (r"(?:fall\w*|fell|drop\w*|slid\w*|slip\w*|sink\w*|sank|plung\w*|tumbl\w*|"
        r"declin\w*|lower|los(?:e|es|ing|t)|slump\w*|down|ris(?:e|es|ing)|rose|"
        r"gain\w*|jump\w*|rall(?:y|ies|ied|ying)|rebound\w*|higher|surg\w*|soar\w*|"
        r"climb\w*|up|end\w*|clos\w*|finish\w*|settl\w*|post\w*|retreat\w*)")

ACTUAL_MACRO = rx(r"\bactual\s*[:=]?\s*[+\-]?\d")
HARD_EVENT = rx(
    r"\b(?:fed|fomc|federal reserve)\s+(?:unexpectedly\s+|emergency\s+|has\s+)?"
    r"(?:cuts?|cut|raises?|raised|hikes?|hiked|holds?|held|lowers?|lowered|surprises?)\b|"
    r"\b(?:trump|white house|u\.?s\.?|united states|washington|china|eu|commerce department)\b"
    r".{0,35}\b(?:imposes?|imposed|slaps?|announces?|announced|raises?|increases?|suspends?|"
    r"pauses?|lifts?|bans?|banned|signs?|signed|halts?)\b.{0,80}"
    r"\b(?:tariffs?|duties|sanctions?|exports?|chips?|restrictions?|controls?)\b|"
    r"\b(?:" + MEGA + r")\b(?:'s)?\s+(?:quarterly\s+)?"
    r"(?:beats?|miss(?:es)?|reports?|posts?\s+(?:record\s+)?(?:revenue|earnings|profit)|"
    r"raises?\s+(?:its\s+)?(?:guidance|forecast)|cuts?\s+(?:its\s+)?(?:guidance|forecast)|"
    r"acquires?|files?\s+for\s+bankruptcy|announces?)\b|"
    r"\b(?:earnings|revenue|profit)\s+(?:beats?|tops?|miss(?:es)?)\b|"
    r"\b(?:launches?|launched|declares?|declared)\s+(?:a\s+)?(?:new\s+|major\s+|military\s+)*"
    r"(?:strikes?|attacks?|war|invasion|airstrikes?)\b|"
    r"\b(?:invades?|invaded)\b|"
    r"\b(?:signs?|signed|agrees?\s+to|agreed\s+to|reaches?|reached)\s+(?:a\s+)?"
    r"(?:ceasefire|cease-fire|peace deal|trade deal|trade agreement)\b"
)

CLICKBAIT = rx(
    r"\b(?:should|must|need\s+to|needs\s+to)\s+(?:circle|mark|watch|know|consider|avoid|"
    r"buy|sell|hold|own|keep|prepare|worry|pay\s+attention)\b|"
    r"\b(?:anyone|everyone|investors?|shareholders?)\s+(?:investing|holding|owning|who\s+(?:owns?|holds?|invests?))\b|"
    r"\b(?:circle|mark)\s+(?:\w+\.?\s*){0,3}(?:on|in)\s+your\s+calendar\b|"
    r"\b(?:circle|mark)\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\.?\s+\d{1,2}\b|"
    r"\b(?:you|your|yourself)\b|"
    r"\b(?:if\s+(?:you|i)\s+(?:invested|bought|owned|had)|"
    r"\d[\d,$]*\s*(?:years?\s+ago)|best\s+(?:time|day)\s+to\s+(?:buy|sell)|"
    r"(?:buy|sell|hold)\s+(?:now|before)|"
    r"(?:one|two|three|\d+)\s+(?:reasons?|charts?|dates?|signs?)\b|"
    r"what\s+(?:investors|shareholders)\s+(?:should|need)|"
    r"(?:could|will)\s+make\s+(?:investors|you)\s+rich|"
    r"millionaire|retirement\s+portfolio|"
    r"is\s+it\s+too\s+late|still\s+a\s+(?:good\s+)?(?:buy|investment)|"
    r"(?:screaming|no-brainer)\s+buy|"
    r"(?:here's|here\s+is|here\s+are)\s+(?:how|why|what|when|where))\b"
)

INVESTORS = (
    r"michael\s+burry|burry|warren\s+buffett|buffett|bill\s+ackman|ackman|ray\s+dalio|dalio|"
    r"cathie\s+wood|jim\s+cramer|cramer|peter\s+schiff|nouriel\s+roubini|roubini|"
    r"tom\s+lee|dan\s+ives|george\s+soros|stanley\s+druckenmiller|druckenmiller|"
    r"paul\s+krugman|krugman|mohamed\s+el-erian|el-erian|jeffrey\s+gundlach|"
    r"investors?|analysts?|strategists?|economists?|fund\s+managers?|hedge\s+fund|"
    r"short[\s-]sellers?|market\s+veterans?|pundits?|columnists?"
)
OPINION_VERB = (
    r"thinks?|thought|believes?|believe|says?|said|warns?|warned|predicts?|predicted|"
    r"forecasts?|expects?|sees?|argues?|argued|claims?|claimed|reckons?|suggests?|"
    r"doubts?|fears?|is\s+(?:bullish|bearish|worried)|goes\s+(?:bullish|bearish)|"
    r"calls?|advises?|recommends?|bets?|sounds?\s+the\s+alarm|issues?\s+(?:a\s+)?warning"
)
OPINION = rx(
    r"\b(?:" + INVESTORS + r")(?:'s)?\s+(?:(?:now|still|also|once\s+again|has|have)\s+)*"
    r"(?:" + OPINION_VERB + r")\b|"
    r"\b(?:" + INVESTORS + r")(?:'s)\s+(?:\w+\s+){0,2}(?:warning|prediction|view|forecast|take|bet)\b|"
    r"^(?:opinion|op-ed|commentary|column|analysis|explainer|factbox|perspective|podcast|video)\b|"
    r"\b(?:op-ed|opinion:)|"
    r"\b(?:goldman(?:\s+sachs)?|morgan\s+stanley|jpmorgan|j\.p\.\s*morgan|bank\s+of\s+america|"
    r"bofa|citi(?:group)?|ubs|barclays|deutsche\s+bank|wells\s+fargo)\s+"
    r"(?:(?:\w+\s+){0,2})(?:thinks?|believes?|predicts?|forecasts?|expects?|sees?|warns?)\b"
)

COMPANY_RECAP = rx(
    r"^(?:stock\s+market\s+today[^:]*:\s*)?(?:why\s+)?(?:the\s+)?(?:" + MEGA + r")"
    r"(?:'s)?\s+(?:(?:stock|shares|share\s+price|stock\s+price)(?:\s+|$))?"
)
PERIOD = rx(
    r"\b(?:this\s+year|last\s+year|next\s+year|this\s+week|last\s+week|this\s+month|last\s+month|"
    r"this\s+quarter|last\s+quarter|year[- ]to[- ]date|ytd|yearly|annual(?:ly)?|"
    r"full[- ]year|year[- ]end|in\s+20\d\d|during\s+20\d\d|"
    r"(?:ends?|ended|finishes|finished|closes?|closed)\s+(?:the\s+)?(?:year|week|month|quarter|20\d\d)|"
    r"from\s+(?:its\s+|their\s+)?(?:all[- ]time\s+|record\s+)?(?:highs?|peaks?|lows?)|"
    r"off\s+(?:its\s+)?(?:highs?|peaks?)|all[- ]time\s+high|"
    r"over\s+the\s+(?:past|last)|in\s+(?:the\s+)?(?:past|last)\s+\d+)\b"
)
ANNUAL_RECAP = rx(
    r"\b(?:set\s+for|headed\s+for|heading\s+for|on\s+track\s+for|poised\s+for|faces?|"
    r"braces?\s+for|eyes?|gears?\s+up\s+for|prepares?\s+for)\s+"
    r"(?:(?:its|the|a|an)\s+)?(?:\w+\s+){0,3}(?:year|quarter|month|week)\b|"
    r"\b(?:ends?|ended|closes?|closed|finishes|finished|logs?|logged|posts?|posted|"
    r"records?|recorded|wraps?\s+up|wrapped\s+up)\b.{0,35}\b(?:year|20\d\d|week|month|quarter)\b|"
    r"\b(?:year|week|month|quarter)\s+in\s+review\b|\byear[- ]end\s+(?:recap|review|roundup)\b|"
    r"\b(?:best|worst|strongest|weakest|biggest|largest)\s+(?:year|annual)\b|"
    r"\b(?:in|throughout|during)\s+20\d\d\b"
)
MARKET_START = rx(
    r"^(?:(?:stock\s+market\s+today|markets?|closing\s+bell|premarket)\s*(?:,[^:]*)?:\s*)?"
    r"(?:(?:the|us|u\.s\.|american|global|world|tech|equity|stock)\s+)*"
    r"(?:wall\s+street|wall\s+st\.?|nasdaq(?:[- ]100)?|s&p(?:\s*500)?|dow(?:\s+jones)?|"
    r"stocks?|futures|markets?|equities|stock\s+futures|" + MEGA + r")\b"
)
NEW_MARKET_MOVE = rx(
    r"\b(?:today|daily|this\s+session|intraday|overnight)\b|"
    r"\b(?:futures|stocks|nasdaq(?:[- ]100)?|s&p(?:\s*500)?|dow)\s+"
    r"(?:plunge\w*|crash\w*|surge\w*|soar\w*|tumble\w*)\s+(?:by\s+)?(?:\d+(?:\.\d+)?)\s*%"
)

OIL_RECAP = rx(
    r"^(?:(?:us|u\.s\.|global|international|spot|benchmark)\s+)?"
    r"(?:oil|crude(?:\s+oil)?|brent(?:\s+crude)?|wti(?:\s+crude)?|natural\s+gas|gasoline)"
    r"(?:\s+(?:prices?|futures(?:\s+prices?)?))?(?:\s*,)?\s+"
    r"(?:(?:slightly|sharply|further|again|still|extends?|extends?\s+\w+|continues?\s+to|"
    r"are|is|has|have)\s+)*" + MOVE + r"\b"
)
BROAD_EQUITY_REACTION = rx(
    r"\b(?:nasdaq(?:[- ]100)?|s&p(?:\s*500)?|wall\s+street|us\s+stocks|u\.s\.\s+stocks|"
    r"stock\s+futures)\b.{0,35}\b(?:plunge\w*|crash\w*|surge\w*|soar\w*|"
    r"(?:fall\w*|drop\w*|rise\w*)\s+(?:more\s+than\s+|nearly\s+)?(?:[1-9]|\d{2})(?:\.\d+)?\s*%)"
)

MACRO_PREVIEW = rx(
    r"\b(?:job\s+growth|jobs|payrolls?|employment|unemployment|inflation|cpi|pce|ppi|"
    r"gdp|retail\s+sales|jobless\s+claims|consumer\s+prices?|economy)\b"
    r".{0,65}\b(?:expected\s+to|likely\s+to|forecast\s+to|set\s+to|seen\s+|"
    r"poised\s+to|projected\s+to)\b|"
    r"\b(?:expected|forecast|projected)\s+(?:us\s+)?(?:cpi|inflation|jobs|payrolls?|gdp)\b"
)

SECONDARY_GEO = rx(
    r"\b(?:lifeline|humanitarian|tourists?|tourism|travelers?|travellers?|residents?|"
    r"families|food\s+shortages?|blackouts?|living\s+costs?)\b"
)
SECONDARY_VERB = rx(r"\b(?:threatens?|threaten|endangers?|disrupts?|affects?|imperils?|strains?)\b")
MAJOR_PLACE_US = rx(r"\b(?:nasdaq|s&p|wall\s+street|us\s+stocks|u\.s\.\s+stocks|taiwan|hormuz)\b")

LOCAL_LEGAL = rx(
    r"^(?:singapore|india|indian|malaysia|vietnam|thailand|taiwan|japan|south\s+korea|"
    r"korea|indonesia|philippines|hong\s+kong|uae|dubai)\b.{0,100}"
    r"\b(?:charg\w*|arrest\w*|detain\w*|indict\w*|raid\w*|prosecut\w*)\b"
)

COMMENTARY = rx(
    r"\b(?:some information for investors|(?:information|guide|takeaways) for investors|"
    r"moves? more than (?:the )?market|(?:declines?|falls?|rises?|gains?) more than (?:the )?market|"
    r"that['’]s (?:great|good|bad) news for|"
    r"losing streak|winning streak|stocks? (?:movers|to watch)|"
    r"(?:second|third|fourth|fifth|sixth|\d+(?:th|nd|rd)) consecutive (?:session|day)|"
    r"(?:not enough|isn['’]t enough|aren['’]t enough|won['’]t be enough) to (?:cool|curb|tame|stop|ease)|"
    r"what (?:it|this|\w+) means for|what to expect|things to watch|"
    r"(?:stocks?|shares) (?:in focus|making moves)|"
    r"zacks rank|upgrade[sd]? to|downgrade[sd]? to)\b|"
    r"[\"“”].{3,}[\"“”],?\s*(?:says?|said)\s+.{0,60}\b(?:ceo|chief|executive|founder)\b|"
    r"^(?:(?:the\s+)?(?:nasdaq|s&p(?:\s*500)?|dow(?:\s+jones)?|wall\s+street|stocks?)\b)"
    r".{0,100}(?:\.\.\.|…)\s*$"
)

EXTRA_COMMENTARY = rx(
    r"^(?:watch|listen|video|live updates?)\b[\s:]|"
    r",\s*(?:says|said|writes|argues|warns|thinks)\s+(?:[A-Z][a-z]+\s+){1,3}[A-Z][a-z]+\s*$|"
    r"\b(?:we still have|i think|in my view|my take)\b"
)

PERSONAL_FINANCE = rx(
    r"(?:^|[\u2014\u2013:;,.!?-]\s*)(?:buy|sell|dump|avoid|bet on)\s+(?:the|this|these|that|now|\w+\s+(?:stock|shares|dip|breakout))\b|"
    r"\b(?:buy|sell)\s+(?:now|before|the dip|the breakout)\b|"
    r"\b(?:congress(?:man|woman|person)|senators?|lawmakers?|insiders?|ceos?|cfos?|executives?|directors?)\b"
    r".{0,90}\b(?:sold|buys|bought|purchased|dumped|sells|donated|donates)\b.{0,60}\b(?:stocks?|shares|stake)\b|"
    r"\b(?:" + INVESTORS + r")\s+(?:picks?|picked|names?|recommends?)\b"
)

RETROSPECTIVE = rx(
    r"\b(?:(?:19|20)\d\d(?:'s)?|(?:the\s+)?(?:year|week|month|quarter)(?:'s)?|"
    r"weekly|annual|monthly|quarterly|year[- ]end)['’]?\s+"
    r"(?:(?:economic|market|stock|financial|business|tech|key)\s+){0,2}"
    r"(?:takeaways|lessons|recap|review|roundup|highlights|winners|losers|retrospective)\b|"
    r"\b(?:takeaways|lessons|key moments|biggest stories|defining moments)\s+"
    r"(?:from|of|in)\s+(?:(?:the|this|last|past)\s+)?(?:(?:19|20)\d\d|year|week|month|quarter)\b|"
    r"^(?:(?:key|main|\d+|five|three)\s+)?takeaways\s+(?:from|of)\b|"
    r"\b(?:looking back (?:at|on)|a look back (?:at|on))\b|"
    r":\s*(?:the\s+)?(?:key\s+)?takeaways\s*$"
)

def clean(t):
    t = str(t or "").replace("’", "'").replace("‘", "'")
    t = re.sub(r"^\s*(?:(?:financialjuice|reuters|bloomberg|ap|breaking|update|live)\s*:\s*)+", "", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()

def hard_event(t):
    t = clean(t)
    if diplomatic_withdrawal(t):
        return True
    if ACTUAL_MACRO.search(t):
        return True
    import news_shipping
    if news_shipping.incident(t):
        return True
    return bool(HARD_EVENT.search(t))

def reason(title):
    t = clean(title)
    if not t or ACTUAL_MACRO.search(t):
        return ""
    hard = hard_event(t)
    import news_20270102
    secondary = news_20270102.noise(t)
    if secondary:
        return secondary

    if RETROSPECTIVE.search(t):
        return "podsumowanie wcześniejszych wydarzeń"

    if PERSONAL_FINANCE.search(t):
        return "porada inwestycyjna lub osobista transakcja na akcjach"

    # Porady i nagłówki kierowane bezpośrednio do czytelnika.
    if CLICKBAIT.search(t):
        # "your" może wystąpić w cytacie urzędnika; nie wycinaj przez to samej decyzji.
        if not (hard and not re.search(r"\b(?:should|circle|mark)\b", t, re.I)):
            return "porada inwestycyjna lub nagłówek nastawiony na kliknięcia"

    if OPINION.search(t):
        # Decyzja banku centralnego może być wstępem do reakcji komentatorów.
        first = re.split(r"\b(?:as|after|while)\b|[;—]", t, maxsplit=1)[0]
        if not hard_event(first) or OPINION.search(first):
            return "opinia lub komentarz inwestora zamiast nowego wydarzenia"

    if hard:
        return ""

    if INTEL_BACKGROUND.search(t) and INTEL_BACKGROUND_DETAIL.search(t) and not INTEL_IMMEDIATE.search(t):
        return "ogólny raport wywiadu o zdolnościach wojskowych bez nowego wydarzenia"

    if CUBA_FOLLOWUP.search(t) and not BROAD_EQUITY_REACTION.search(t):
        return "komentarz władz do wcześniejszego wydarzenia"

    if PORTFOLIO_ACTIVITY.search(t):
        return "transakcje portfelowe inwestora bez nowego wydarzenia dla US100"

    company = re.search(
        r"\b(?:" + MEGA + r"|tsm|taiwan\s+semiconductor|stocks?|shares)\b", t, re.I)
    if company and COMPANY_VALUATION.search(t) and not BROAD_EQUITY_REACTION.search(t):
        return "komentarz o wycenie lub wcześniejszych notowaniach spółki"

    if MARKET_START.search(t) and ANNUAL_RECAP.search(t) and not NEW_MARKET_MOVE.search(t):
        return "podsumowanie wcześniejszych wyników rynku"

    if COMPANY_RECAP.search(t):
        body = COMPANY_RECAP.sub("", t, count=1)
        has_stock = bool(re.search(r"\b(?:stock|shares|share\s+price|stock\s+price)\b", t, re.I))
        movement = bool(re.search(r"\b" + MOVE + r"\b", body, re.I))
        if movement and (has_stock or PERIOD.search(t)):
            if PERIOD.search(t):
                return "podsumowanie wcześniejszych notowań spółki"
            # Bieżący ruch jednej spółki zachowujemy tylko przy dużym, dziennym ruchu
            # albo gdy nagłówek podaje konkretne nowe wydarzenie.
            pcts = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)\s*%", t)]
            concrete = re.search(
                r"\b(?:as|after|amid|following)\b.{0,100}\b(?:restrictions?|curbs?|bans?|banned|"
                r"probes?|investigat\w*|scandal|charges?|charged|lawsuit|sues?|sued|antitrust|"
                r"earnings|revenue|results|guidance|outage|hack\w*|breach|acquires?|acquisition|"
                r"layoffs?|recall\w*|export\w*|tariffs?|sanctions?)\b", t, re.I)
            if (not pcts or max(pcts) < 3) and not concrete:
                return "komentarz lub opis notowań pojedynczej spółki"

    if OIL_RECAP.search(t) and not BROAD_EQUITY_REACTION.search(t):
        pcts = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)\s*%", t)]
        # Tylko wyjątkowy bieżący szok cen ropy może sam poruszyć US100.
        if PERIOD.search(t) or not pcts or max(pcts) < 8:
            return "opis lub podsumowanie notowań ropy"

    if MACRO_PREVIEW.search(t):
        return "prognoza przed odczytem makro"

    if SECONDARY_GEO.search(t) and SECONDARY_VERB.search(t) and not MAJOR_PLACE_US.search(t):
        return "lokalne skutki wcześniejszego wydarzenia"

    if LOCAL_LEGAL.search(t):
        return "lokalna informacja bez wyraźnego wpływu na US100"

    # Komentarze i materiały redakcyjne, rozpoznawane po formie publikacji.
    if COMMENTARY.search(t) or EXTRA_COMMENTARY.search(t):
        return "komentarz lub podsumowanie zamiast nowego wydarzenia"
    return ""


INTEL_BACKGROUND = rx(
    r"^(?:(?:declassified|new|latest|leaked|recent)\s+)*"
    r"(?:(?:us|u\.s\.|american|israeli|western|uk|british)\s+)?"
    r"(?:(?:intelligence\s+(?:assessment|report|evaluation|shows|says|assesses))|"
    r"(?:assessment|report)\s*:\s*intelligence)\b"
)
INTEL_BACKGROUND_DETAIL = rx(
    r"\b(?:drones?|uncrewed|unmanned|uavs?|missiles?|weapons?|military capabilities|"
    r"capabilities|arsenal|training|components)\b"
)
INTEL_IMMEDIATE = rx(
    r"\b(?:imminent|immediate\w*|plans?\s+to\s+(?:attack|invade|strike)|"
    r"prepar\w*\s+(?:to\s+)?(?:attack|invade|strike)|attack(?:s|ed)?|struck|"
    r"launch(?:es|ed)?|invad\w*|invasion|nuclear|clos(?:e|es|ed|ing|ure)|"
    r"blockade|sanctions?|tariffs?|export\s+(?:controls?|curbs?)|"
    r"nasdaq|s&p\s*500|stock\s+futures|oil\s+(?:prices?|supply|supplies))\b"
)

PORTFOLIO_ACTIVITY = rx(
    r"^.{0,35}?\b(?:cathie\s+wood(?:'s)?(?:\s+ark(?:\s+invest)?)?|ark(?:\s+invest)?|"
    r"berkshire(?:\s+hathaway)?|(?:warren\s+)?buffett|(?:michael\s+)?burry|"
    r"bridgewater|tiger\s+global|hedge\s+funds?|institutional\s+investors|"
    r"(?:investment\s+)?funds?)\b.{0,55}?"
    r"\b(?:add(?:s|ed|ing)?|bought|buys?|buying|purchase[sd]?|purchasing|sold|sells?|"
    r"selling|dump(?:s|ed|ing)?|trim(?:s|med|ming)?|accumulat\w+|increas\w+|"
    r"reduc\w+|doubl\w+|exit\w*)\b.{0,70}?\b(?:shares|stocks?|stake|positions?|holdings?)\b"
)

COMPANY_VALUATION = rx(
    r"\b\d+(?:\.\d+)?\s*(?:x|times)\s+(?:its\s+)?(?:(?:forward|trailing|future|annual|estimated)\s+)?"
    r"(?:earnings|sales|revenue|ebitda|profits?)\b|"
    r"\b(?:p/e|price[- ]to[- ](?:earnings|sales))\s+(?:ratio|multiple)\b|"
    r"\b(?:wall\s+street|investors|traders|analysts)\s+(?:is\s+|are\s+)?"
    r"(?:losing|lost|has\s+lost|have\s+lost)\s+(?:its\s+|their\s+)?(?:interest|faith|patience)\b|"
    r"\b(?:stocks?|shares)\s+(?:jumped|rose|gained|fell|dropped|slid|rallied|surged|plunged|"
    r"declined|climbed)\b.{0,40}\b(?:for|in|during|over)\s+(?:the\s+)?"
    r"(?:(?:late|early|entire|whole)\s+)?(?:year|quarter|month|20\d\d)\b"
)

DIPLO_PLACE = rx(
    r"\b(?:iran\w*|tehran|israel\w*|lebanon|taiwan|middle\s+east|persian\s+gulf|"
    r"hormuz|saudi\s+arabia|iraq|qatar|uae|united\s+arab\s+emirates|gulf)\b"
)
DIPLO_PEOPLE = (
    r"(?:diplomats?|diplomatic\s+(?:staff|personnel)|embassy(?:\s+(?:staff|personnel))?|"
    r"embassies|consulates?(?:\s+(?:staff|personnel))?|"
    r"(?:us|u\.s\.|uk|u\.k\.|american|british|french|german|european|government|military|foreign)"
    r"\s+(?:government\s+|diplomatic\s+)?(?:personnel|staff|citizens))"
)
DIPLO_ACTION = (
    r"(?:pulled(?:\s+out)?|pulls?(?:\s+out)?|pulling(?:\s+out)?|"
    r"withdraw\w*|evacuat\w*|clos(?:e|es|ed|ing)|shut\w*|"
    r"ordered\s+(?:out|to\s+leave)|orders?\b.{0,65}?\b(?:to\s+leave|out)|orders?\s+(?:(?:its|all|some|the|us|uk)\s+)*(?:diplomats?|diplomatic staff|embassy staff|personnel)\b)"
)
DIPLO_MOVE = rx(
    r"\b" + DIPLO_PEOPLE + r"\b.{0,85}?\b" + DIPLO_ACTION + r"\b|"
    r"\b" + DIPLO_ACTION + r"\b.{0,85}?\b" + DIPLO_PEOPLE + r"\b|"
    r"\b(?:orders?|ordered|ordering)\s+" + DIPLO_PEOPLE + r"\s+(?:to\s+leave|out|to\s+evacuate)\b"
)
DIPLO_EXCLUDE = rx(
    r"\b(?:denies|denied|deny|denying|not|never|no\s+plans?|won't|"
    r"could|may|might|should|consider\w*|weigh\w*|if|whether|"
    r"returns?|returned|reopen\w*|anniversary|years\s+ago)\b|\?\s*$|"
    r"^(?:why|how|opinion|analysis|explainer)\b"
)

CUBA_FOLLOWUP = rx(
    r"^(?:(?:a|the)\s+)?(?:cuban?|nicaragua\w*|venezuelan?)\s+"
    r"(?:official|officials|government|ministry|spokesperson|foreign ministry)\b.{0,80}"
    r"\b(?:confirms?|confirmed|says?|said|denies|denied|claims?|claimed)\b.{0,120}"
    r"\b(?:building|buildings|drones?|photos?|photographs?|defensive)\b"
)

def diplomatic_withdrawal(title):
    t = clean(title)
    return bool(DIPLO_PLACE.search(t) and DIPLO_MOVE.search(t) and not DIPLO_EXCLUDE.search(t))

DEESCALATION_STATEMENT = rx(
    r"\b(?:trump|white\s+house|pentagon|u\.s\.|us)\b.{0,65}"
    r"\b(?:nothing\s+imminent|(?:rules?|ruled)\s+out|will\s+not\s+(?:attack|strike)|"
    r"won't\s+(?:attack|strike)|(?:calls?|called)\s+off|(?:cancels?|cancelled|canceled)|"
    r"(?:suspends?|suspended|delays?|delayed|postpones?|postponed|halts?|halted))\b"
    r".{0,75}\b(?:iran\w*|cuba\w*|israel\w*|taiwan|china|chinese)\b|"
    r"\b(?:trump|white\s+house|pentagon)\b.{0,65}"
    r"\b(?:iran\w*|cuba\w*|israel\w*|taiwan)\b.{0,40}"
    r"\b(?:nothing\s+imminent|no\s+(?:imminent\s+)?(?:strikes?|attacks?))\b"
)

def deescalation_statement(title):
    t = clean(title)
    return bool(
        DEESCALATION_STATEMENT.search(t)
        and re.search(r"\b(?:strikes?|attacks?|war|military|bombing|invasion)\b", t, re.I)
        and not re.search(r"\?\s*$|\b(?:denies|denied)\b", t, re.I)
    )

def item_title(n):
    return str(n.get("title_original") or n.get("title") or n.get("title_pl") or "")

def item_time(n):
    for k in ("_published", "published_at", "published"):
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

def special(n):
    return bool(n.get("synthetic") or str(n.get("id") or "").startswith("cal_rem_"))

def expired(n, now):
    """Czas życia zależy od rodzaju wiadomości, nie od tego, czy pisało ją AI."""
    if special(n) or n.get("_release_first"):
        return False
    t = item_time(n)
    if t is None:
        return False
    age = (now - t).total_seconds() / 3600
    if age < 0:
        return False
    title = clean(item_title(n))
    imp = int(n.get("impact") or 0)
    if n.get("macro_actual") or ACTUAL_MACRO.search(title):
        limit = 24
    elif hard_event(title):
        # Weekend i święto: ważne wydarzenie ma dotrwać do następnej sesji.
        limit = 72
    elif inp_reaction(title):
        limit = 8
    elif imp >= 4:
        limit = 48
    elif imp == 3:
        limit = 30
    else:
        limit = 18
    return age > limit

REACTION = rx(
    r"^(?:(?:stock\s+market\s+today)[^:]*:\s*)?(?:(?:us|u\.s\.|american|global|tech)\s+)?"
    r"(?:stocks?|stock\s+futures|futures|wall\s+street|nasdaq(?:[- ]100)?|s&p(?:\s*500)?|"
    r"dow(?:\s+jones)?|markets?|oil)\b.{0,30}\b" + MOVE + r"\b"
)
def inp_reaction(title):
    if not REACTION.search(title):
        return False
    pcts = [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)\s*%", title)]
    return not pcts or max(pcts) < 1.5


def prepare_translation(text):
    if not isinstance(text, str) or not text:
        return text
    s = text
    s = re.sub(r"\bwage\s+cooling\b|\bcooling\s+wages\b", "slower growth in wages", s, flags=re.I)
    s = re.sub(r"\b(fed|federal reserve|ecb|boe)['’]s\s+inflation\s+fight\b",
               r"fight of the \1 against inflation", s, flags=re.I)
    s = re.sub(r"\binflation\s+fight\b", "fight against inflation", s, flags=re.I)
    s = re.sub(r"\b(?:the\s+)?(?:fragile|vital|last|only)?\s*lifeline\s+(?:from|between)\s+",
               "the supply of essential goods from ", s, flags=re.I)
    s = re.sub(r"\blifeline\s+to\s+", "supply of essential goods to ", s, flags=re.I)
    return s


def shipping_headline(original):
    o = clean(original)
    if not news_shipping_is_incident(o):
        return ""
    # Nie zastępuj treści nagłówka z dodatkowymi, odrębnymi informacjami.
    if re.search(r"\b(?:denies|denied|not|no)\b", o, re.I):
        return ""
    if re.fullmatch(r"ukmto:\s*tanker reports explosion from (?:an? )?(?:unidentified|unknown) projectile on (?:the )?port side[.!]?", o, re.I):
        return "UKMTO: załoga tankowca zgłasza eksplozję nieznanego pocisku przy lewej burcie"

    numbers = {"one":1,"a":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10}
    m = re.match(
        r"^(iran(?:ian army|ian navy| navy| army)?(?:['’]s guards)?|irgc(?: navy)?)"
        r"\s*(?::|says|said|claims|reports)\s*"
        r"(one|two|three|four|five|six|seven|eight|nine|ten|\d+)\s+"
        r"(?:(?:other|more|oil|additional)\s+)*(tankers?|ships?|supertankers?)\b(.*)$",
        o, re.I)
    if not m:
        return ""
    tail = m.group(4).lower()
    if not re.search(r"\bmines?\b", tail):
        return ""
    # Dodatkowe zdarzenia pozostaw tłumaczeniu całości.
    if re.search(r"\b(?:killed|dead|deaths|sank|sunk|seized)\b", tail):
        return ""
    count = int(m.group(2)) if m.group(2).isdigit() else numbers[m.group(2).lower()]
    actor = m.group(1).lower()
    if actor == "iran":
        who = "Według Iranu"
    elif "navy" in actor:
        who = "Według irańskiej marynarki wojennej"
    elif "guards" in actor or "irgc" in actor:
        who = "Według irańskiej Gwardii Rewolucyjnej"
    else:
        who = "Według armii irańskiej"
    ship = m.group(3).lower().startswith("ship")
    if count == 1:
        noun = "statek" if ship else "tankowiec"
        hit = "uderzył"
        burned = "stanął"
    else:
        last, last2 = count % 10, count % 100
        if last in (2,3,4) and last2 not in (12,13,14):
            noun = "statki" if ship else "tankowce"
        else:
            noun = "statków" if ship else "tankowców"
        hit = "uderzyły"
        burned = "stanęły"
        if not (last in (2,3,4) and last2 not in (12,13,14)):
            hit = "uderzyło"
            burned = "stanęło"
    mine = "minę morską" if count == 1 else "miny morskie"
    result = f"{who} {count} {noun} {hit} w {mine}"
    if re.search(r"\b(?:fire|fires|ablaze|burn\w*)\b", tail):
        result += f" i {burned} w płomieniach"
    if "hormuz" in tail:
        result += " w Cieśninie Ormuz"
    return result

def news_shipping_is_incident(o):
    import news_shipping
    return bool(news_shipping.incident(o))

def fix_translation(original, text, *, headline=False):
    if not isinstance(text, str) or not text:
        return text
    o = clean(original)
    s = text
    s = re.sub(r",\s*wstrząsające\b", ", co wstrząsnęło", s)
    s = s.replace(", co wstrząsnęło metale i giełdy", ", co wstrząsnęło rynkami metali i giełdami")
    s = re.sub(r"\bpomija Nvidia\b", "pomija Nvidię", s)
    if headline:
        m = re.fullmatch(
            r"trump says\s+['\"“‘]?nothing imminent['\"”’]?\s+on\s+(iran(?:ian)?|cuba(?:n)?)\s+(?:strikes?|attacks?)"
            r"(?:\s+as\s+tehran seeks regional talks)?[.!]?", o, re.I)
        if m:
            result = "Trump: atak USA na " + ("Iran" if m.group(1).lower().startswith("iran") else "Kubę") + " nie nastąpi w najbliższym czasie"
            if "tehran" in o.lower():
                result += "; Teheran zabiega o rozmowy regionalne"
            return result
        shipping = shipping_headline(o)
        if shipping:
            return shipping
    if re.search(r"\bwage(?:s|\s+growth)?\b", o, re.I):
        s = re.sub(r"\bochłodzenie\s+(?:wzrostu\s+)?płac\b", "spowolnienie wzrostu płac", s, flags=re.I)
        s = re.sub(r"\bochładzanie\s+(?:się\s+)?płac\b", "spowolnienie wzrostu płac", s, flags=re.I)
        s = re.sub(r"\bchłodniejsze\s+płace\b", "wolniejszy wzrost płac", s, flags=re.I)
    if re.search(r"\binflation\b", o, re.I):
        forms = {
            "walkę": "walkę", "walka": "walka", "walki": "walki",
            "walce": "walce", "walką": "walką",
        }
        s = re.sub(r"\b(walkę|walka|walki|walce|walką)\s+(?:inflacyjną|inflacyjna|inflacyjnej|inflacyjną)\s+(?:fed|rezerwy federalnej)\b",
                   lambda m: forms[m.group(1).lower()] + " Fed z inflacją", s, flags=re.I)
        s = re.sub(r"\b(walkę|walka|walki|walce|walką)\s+inflacyjn\w+\b",
                   lambda m: forms[m.group(1).lower()] + " z inflacją", s, flags=re.I)
    if re.search(r"\blifeline\b", o, re.I):
        m = re.search(r"\blifeline\s+from\s+(.+?)\s+to\s+(.+?)(?:\s+-\s+.*)?$", o, re.I)
        gen = {"america": "USA", "the us": "Stanów Zjednoczonych",
               "us": "Stanów Zjednoczonych", "u.s.": "Stanów Zjednoczonych",
               "china": "Chin", "russia": "Rosji", "europe": "Europy"}
        acc = {"cuba": "Kubę", "ukraine": "Ukrainę", "taiwan": "Tajwan",
               "china": "Chin", "iran": "Iranu", "israel": "Izraela", "europe": "Europy"}
        replacement = "dostawę podstawowych towarów"
        if m:
            a, b = m.group(1).lower().strip(), m.group(2).lower().strip().rstrip(".")
            if a in gen and b in acc:
                # W całym typowym nagłówku łatwiej zbudować naturalne zdanie.
                whole = re.fullmatch(
                    r"(u\.?s\.?|american|russian|iranian|israeli)\s+(attack|strike|strikes|attacks|blockade|sanctions)"
                    r"\s+(threatens?|endangers?|disrupts?)\s+.*", o, re.I)
                who = {"us": "USA", "u.s.": "USA", "u.s": "USA", "american": "USA",
                       "russian": "Rosji", "iranian": "Iranu", "israeli": "Izraela"}
                noun = {"blockade": "blokada", "sanctions": "sankcje"}.get(whole.group(2).lower(), "atak") if whole else ""
                if whole:
                    subject = noun + " " + who.get(whole.group(1).lower(), whole.group(1))
                    verb = "zagrażają" if noun == "sankcje" or whole.group(2).lower().endswith("s") and whole.group(2).lower() not in ("sanctions") else "zagraża"
                    return subject[:1].upper() + subject[1:] + " " + verb + " dostawom z " + gen[a] + " na " + acc[b]
        if re.search(r"\b(?:kruch\w+\s+)?lini\w+\s+życia\b|\blini\w+\s+ratunkow\w+\b", s, re.I):
            sub = {
                "linia": "dostawa podstawowych towarów",
                "linię": "dostawę podstawowych towarów",
                "linią": "dostawą podstawowych towarów",
                "linii": "dostawom podstawowych towarów",
            }
            s = re.sub(r"(?:\bkruch\w+\s+)?\b(linia|linię|linią|linii)\s+(?:życia|ratunkow\w+)\b",
                       lambda x: sub[x.group(1).lower()], s, flags=re.I)
    if re.search(r"\b(?:naval|sea)\s+mines?\b|\b(?:hit|hits|hitting|struck|striking)\s+mines?\b", o, re.I):
        s = re.sub(r"\bkopaln\w+\s+morsk\w+\b", "miny morskie", s, flags=re.I)
        s = re.sub(r"\bmorskie miny wybuchowe\b|\bminy wybuchowe morskie\b", "miny morskie", s, flags=re.I)
    return correct_country_names(o, s)


def correct_country_names(original, text):
    """Poprawia zniekształcone nazwy państw zgodnie z oryginalnym nagłówkiem."""
    import difflib
    s = text
    countries = [
        (r"nicaragua", ["Nikaragua", "Nikaragui", "Nikaraguę", "Nikaraguą"], r"N[iy]k\w+|Nic\w+"),
        (r"venezuela", ["Wenezuela", "Wenezueli", "Wenezuelę", "Wenezuelą"], r"[WV]enez\w+"),
        (r"australia", ["Australia", "Australii", "Australię", "Australią"], r"Australi\w*"),
        (r"indonesia", ["Indonezja", "Indonezji", "Indonezję", "Indonezją"], r"Indone[sz]\w*"),
    ]
    for english, forms, candidates in countries:
        if not re.search(r"\b(?:" + english + r")\b", original, re.I):
            continue

        def replace(m):
            word = m.group(0)
            if not word[:1].isupper() or word.lower() in {f.lower() for f in forms}:
                return word
            low = word.lower()
            if re.search(r"k(?:i|ie|a|iego|iej|ich|im|imi)$", low):
                return word
            best = max(forms, key=lambda f: difflib.SequenceMatcher(None, low, f.lower()).ratio())
            if difflib.SequenceMatcher(None, low, best.lower()).ratio() < 0.82:
                return word
            for ending in ("ę", "ą"):
                if low.endswith(ending):
                    return next(f for f in forms if f.endswith(ending))
            if low.endswith("a"):
                return forms[0]
            return best

        s = re.sub(r"\b(?:" + candidates + r")\b", replace, s)

    if re.search(r"\bkorea\b", original, re.I):
        def korea(m):
            adjective = m.group(1).lower()
            base = "Północn" if adjective.startswith("północn") else "Południow"
            if adjective.endswith("ej"):
                form, adj = "Korei", base + "ej"
            elif adjective.endswith("ą"):
                before = s[:m.start()].lower()
                form = "Koreą" if re.search(r"\b(?:z|ze|nad|pod|przed|między)\s+$", before) else "Koreę"
                adj = base + "ą"
            else:
                form, adj = "Korea", base + "a"
            return form + " " + adj
        s = re.sub(r"\bKor(?:e|o|r)\s+((?:Północn|Południow)(?:a|ej|ą))\b", korea, s, flags=re.I)
    return s


UNCLEAR = rx(
    r"\blini\w+\s+życia\b|\bochłodzeni\w*\s+płac\b|\bwalk\w+\s+inflacyjn\w+\b|"
    r"\b(?:the|and|with|after)\s+(?:the|and|with|after)\b|"
    r"\b(?:lorem ipsum|undefined|null)\b|\ufffd|"
    r"\b(\w{4,})\s+\1\b"
)

def unclear_translation(n):
    pl = str(n.get("title_pl") or "")
    return bool(pl and UNCLEAR.search(pl))


TOPICS = [
    ("policy", rx(r"\b(?:tariffs?|duties|sanctions?|export\s+(?:controls?|curbs?|restrictions?))\b")),
    ("fed", rx(r"\b(?:fed|fomc|federal reserve|powell)\b")),
    ("geo", rx(r"\b(?:iran\w*|hormuz|israel\w*|russia\w*|ukraine|taiwan|cuba\w*|war|military)\b")),
]

def reaction_topic(t):
    t = clean(t)
    if not REACTION.search(t) or hard_event(t):
        return ""
    if BROAD_EQUITY_REACTION.search(t):
        return ""
    m = re.search(r"\b(?:as|after|amid|following|on)\b(.+)$", t, re.I)
    if not m:
        return "opis rynku"
    tail = m.group(1)
    for name, p in TOPICS:
        if p.search(tail):
            return "reakcja:" + name
    if re.search(r"\binflation|rates?|yields?\b", tail, re.I):
        return "reakcja:stopy"
    return "opis rynku"


def priority(n, now):
    t = item_time(n)
    age = max(0.0, (now - t).total_seconds() / 3600) if t else 24.0
    title = item_title(n)
    imp = int(n.get("impact") or 0)
    score = imp * 10.0 - min(age, 72.0) * 0.55
    if hard_event(title):
        score += 8.0
    if reaction_topic(title):
        score -= 6.0
    try:
        import news_filter
        if news_filter.is_aggregator(n):
            score -= 1.5
    except Exception:
        pass
    return score


def select(items, now, *, remember=None, final=False):
    """Końcowy wybór: usuwa stare i powtarzające się opisy rynku."""
    kept = []
    def drop(n):
        if remember:
            remember(n)

    for n in items or []:
        if not isinstance(n, dict) or special(n):
            kept.append(n)
            continue
        title = item_title(n)
        if not n.get("macro_actual") and reason(title):
            drop(n)
            continue
        if expired(n, now):
            drop(n)
            continue
        # Publikuj wyłącznie wiadomości o co najmniej niskiej wadze.
        # Zachowaj faktyczne decyzje i odczyty, nawet jeśli dotyczą wąskiego sektora.
        if final and int(n.get("impact") or 0) <= 1 and not n.get("_release_first"):
            if not (n.get("macro_actual") or hard_event(title)):
                drop(n)
                continue
        for key in ("title_pl", "summary_pl"):
            if isinstance(n.get(key), str):
                n[key] = fix_translation(title, n[key], headline=(key == "title_pl"))
        if unclear_translation(n) and int(n.get("impact") or 0) < 4 and not hard_event(title):
            drop(n)
            continue
        kept.append(n)

    # Powtarzające się opisy reakcji rynku: zostaw najważniejszy z danego dnia.
    groups = {}
    for i, n in enumerate(kept):
        if not isinstance(n, dict) or special(n) or n.get("macro_actual"):
            continue
        topic = reaction_topic(item_title(n))
        if topic:
            groups.setdefault(topic, []).append(i)
    remove = set()
    for topic, indexes in groups.items():
        ordered = sorted(indexes, key=lambda i: priority(kept[i], now), reverse=True)
        chosen = []
        for i in ordered:
            ti = item_time(kept[i])
            duplicate = False
            for j in chosen:
                tj = item_time(kept[j])
                opposite = {kept[i].get("direction"), kept[j].get("direction")} == {"WZROSTOWY", "SPADKOWY"}
                if not opposite and ti and tj and abs((ti - tj).total_seconds()) <= 24 * 3600:
                    duplicate = True
                    break
            if duplicate:
                remove.add(i)
                drop(kept[i])
            else:
                chosen.append(i)
    # Reakcja pojedynczego surowca nie jest osobnym wydarzeniem, gdy jest już wiadomość o decyzji.
    for i, n in enumerate(kept):
        if i in remove or not isinstance(n, dict) or special(n):
            continue
        t = clean(item_title(n))
        m = re.match(
            r"^(copper|aluminium|aluminum|steel|gold|silver|soybeans?|wheat)\b.{0,45}"
            r"\b(?:as|after|amid|following)\b.{0,100}\b(?:tariffs?|duties|sanctions?)\b", t, re.I)
        if not m:
            continue
        commodity = m.group(1).lower()
        for j, other in enumerate(kept):
            if i == j or j in remove or not isinstance(other, dict) or special(other):
                continue
            ot = clean(item_title(other))
            ti, tj = item_time(n), item_time(other)
            if (commodity in ot.lower() and re.search(r"\b(?:imposes?|imposed|announces?|raises?|cuts?|removes?)\b", ot, re.I)
                    and re.search(r"\b(?:tariffs?|duties|sanctions?)\b", ot, re.I)
                    and not re.match(re.escape(commodity) + r"\b", ot, re.I)
                    and ti and tj and abs((ti-tj).total_seconds()) <= 36*3600):
                remove.add(i)
                drop(n)
                break
    return [n for i, n in enumerate(kept) if i not in remove]


def restore_important(current, history, now):
    """Zmienne wyniki Google News nie mogą usuwać wcześniej opublikowanych ważnych wydarzeń."""
    import news_filter
    import news_events
    present = {n.get("id") for n in current if isinstance(n, dict)}
    titles = {item_title(n).lower() for n in current if isinstance(n, dict)}
    restored = []
    records = history.get("items", []) if isinstance(history, dict) else []
    for p in reversed(records or []):
        if not isinstance(p, dict) or special(p) or not p.get("id"):
            continue
        t = item_title(p)
        tm = item_time(p)
        if p["id"] in present or t.lower() in titles or tm is None:
            continue
        age = (now - tm).total_seconds() / 3600
        if not 0 <= age <= 24 or int(p.get("impact") or 0) < 3:
            continue
        if not hard_event(t) or reason(t):
            continue
        c = news_filter.classify(t)
        if not c.get("keep") or news_events.is_noise(p):
            continue
        import news_shipping
        loc = news_shipping.incident(t)
        if loc:
            # Ten sam incydent może już być opisany inną depeszą.
            def kind(s):
                l = news_shipping.incident(s)
                if l in ("hormuz", "persian-gulf", "maritime"):
                    return "gulf:" + ("mines" if re.search(r"\bmines?\b", s, re.I) else "other")
                return l
            duplicate = False
            for other in list(current) + restored:
                if not isinstance(other, dict):
                    continue
                otm = item_time(other)
                if kind(item_title(other)) == kind(t) and otm and abs((tm-otm).total_seconds()) <= 18*3600:
                    duplicate = True
                    break
            if duplicate:
                continue
        else:
            if any(isinstance(other, dict) and item_title(other).lower() == t.lower() for other in restored):
                continue
            # Dla pozostałych wydarzeń przywracaj tylko brakujące bezpośrednie decyzje.
            try:
                import update_radar
                if any(isinstance(other, dict) and update_radar.same_event(t, item_title(other))
                       for other in list(current) + restored):
                    continue
            except Exception:
                continue
        q = dict(p)
        q["_published"] = tm
        restored.append(q)
        present.add(p["id"])
        if len(restored) >= 6:
            break
    return restored


def candidate_expired(it, now):
    c = it.get("_rel") or {}
    n = {
        "title_original": it.get("title") or "",
        "_published": it.get("published"),
        "impact": c.get("impact") or 0,
        "macro_actual": c.get("macro_actual"),
        "id": it.get("id"),
    }
    return expired(n, now)
