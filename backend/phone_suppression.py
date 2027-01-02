"""Ograniczony stan blokad wiadomości pobieranych bezpośrednio przez telefon.
Publiczna lista suppressed_phone_news pozostaje zgodna z aplikacją 1.20.
Wzorce odpowiadają filtrom zainstalowanej wersji 1.20."""
import base64
import json
import re
import zlib
from datetime import datetime, timezone

RETENTION_H = 21
SOFT_BYTES = 110_000

PATTERNS = {'ADVICE': '(\\?\\s*$|^\\s*(should|is|are|will|can|could|did|do|does|why|how|what|where|which|would|want)\\b|should '
           "(you|i|investors)|here'?s (why|how|what)|\\bprediction\\b|\\bforecast|\\boutlook|stocks? to "
           '(buy|watch|own)|\\b\\d+ (\\w+ ){0,3}stocks\\b|stock picks?|top picks|picks (and|for)|price '
           'targets?|history (says|shows|on)|motley fool|\\bzacks\\b|simply wall|analysts? '
           '(say|think|believe|see|expect)|wall street pro|expects? \\d+%|could '
           '(double|surge|soar|rally|gain|be)|\\bin \\d+ years\\b|by (the end of )?20(2[7-9]|3\\d)|what to '
           'know|what (it|this) means|things to (know|watch)|\\bscenarios?\\b|games '
           'out|op-ed|commentary|opinion:|reasons (to|why)|better buy|\\ba buy\\b|investment '
           'opportunity|according to (wall street|history)|week ahead|need to know|year in '
           'review|\\badvice\\b|\\bmy answer\\b|here.s the catch|would recommend|\\bexplainer\\b|raises '
           'fresh|concerns$|what happens|what comes next|what to '
           'watch|\\bdividend|\\betfs?\\b.*\\b(buy|hedge)|since (the )?dot-com|from (its )?peak|over (the '
           'past )?\\d+ months|this wall street|top market calls|biggest (stock )?winner|stock winner|could '
           'boost|could change|redraw|real story behind|how one trader|\\bper [A-Z]|warns? '
           '.{0,30}need|questions whether|what you should|santa claus rally or|holiday hype|bull market '
           'faces|bull market under pressure|christmas rally shares|made all its|while most investors '
           'slept|uncomfortable trait|pattern seen in|could another|experts see|\\bwarning about\\b|\\$\\d+ '
           'billion warning|heading into 2027|in 2027|for 2027|2027 trades|next year|key facts:|weekly '
           'recap|press digest|file photo|top stories this morning|morning business '
           'report|analysis-|\\banalysis:|three things|what beijing|how has cuba responded|would '
           'china|polymarket|why tech stocks were already|on the brink|shape the final trading week|raises '
           'fresh|what washington wants|echoes of|strategist sees|jefferies says|mizuho|cramer|dan '
           'niles|kiyosaki|buffett)',
 'NON_EVENT': '(santa claus|anxious|clippers|ballmer|potato|holiday retail|tax '
              'cuts|leverage|pasadena|economists|\\b2027\\b|in focus|could back|speculate|retail '
              'traders|reshuffles|euv capacity|cargo thieves|deepseek|own nvidia|watch export|hottest '
              'stock|covid-19 darling|accounting risk|file photo|press digest|key facts|weekly '
              'recap|\\bgold\\b.{0,30}(fed|rate)|fed.{0,40}\\bgold\\b|forget |new worry|dominate|investors '
              'eye|minutes dominate|recap|stabili[sz])',
 'DATA_PRINT': '\\bactual\\b.{0,40}\\b(forecast|previous|prior)\\b|\\bactual\\b\\s*[-+]?\\d',
 'US_MARK': '(^|\\b)(us|u\\.s\\.|united states|american)\\b|\\bfed\\b|federal reserve|fomc|powell|warsh',
 'FOREIGN_MARKET': '(\\blocal stocks\\b|hong kong|indonesia|singapore stock market|gulf markets|mideast '
                   'stocks|middle east stocks|asian stocks|asia stocks|asian shares|asia shares|european '
                   'shares|european markets|europe.s '
                   'open|\\bkospi\\b|\\bnifty\\b|\\bsensex\\b|\\bnikkei\\b|shanghai|taiwan '
                   'index|philippines|manila|\\bdax\\b|\\bftse\\b|japan.s|japanese stocks|china '
                   'stocks|chinese stocks|india.s|indian stocks|\\bbse\\b|emerging-market stocks|emerging '
                   'market stocks|world shares|global stocks|global equity|south korea|\\basx\\b|tsx\\b)',
 'US_INDEX': '(stock futures|equity futures|index futures|futures|nasdaq|s&p|\\bspx\\b|\\bdow\\b|wall '
             'street|u\\.?s\\.? stocks|us stocks|american stocks|\\bqqq\\b|\\bspy\\b)',
 'US_FUTURES_MOVE': '((stock|equity|index|nasdaq( 100)?|s&p( 500)?|dow( jones)?|u\\.?s\\.?) '
                    'futures|futures|nasdaq( 100)?|s&p 500|dow jones|wall street|u\\.?s\\.? stocks|us '
                    'stocks|american '
                    'stocks)\\b.{0,60}\\b(fall|falls|fell|drop|drops|slip|slips|dip|dips|slide|slid|sink|sank|plunge|tumble|decline|lower|rise|rises|rose|gain|gains|jump|rally|rebound|higher|climb|falter|weigh)|\\b(fall|falls|drop|drops|slip|slips|dip|dips|slide|sink|plunge|rise|rises|gain|gains|jump|rally)\\b.{0,40}(futures|nasdaq|s&p|wall '
                    'street)',
 'SIDE_ASSET': '^\\s*(gold|bitcoin|btc|crypto|dollar|oil|brent|crude|the dollar|ethereum)',
 'OIL': '(\\boil\\b|crude|brent|\\bwti\\b|opec)',
 'OIL_SHOCK': '(jump|jumps|surge|surges|spike|spikes|soar|soars|plunge|plunges|shock|skyrocket|tumble|crash|\\bup '
              '\\d|\\bdown \\d|\\d+%|\\$\\d+ a barrel)',
 'FJ_PRODUCT': '(interest rate probabil|implied volatil|correlation matrix|currency '
               'strength|fjelite|economic outlook '
               '-|\\bauction\\b.*\\b(bond|note|bill|treasury|bund|gilt|jgb)|\\b(bond|note|bill|treasury)s? '
               'auction)',
 'NOISE_111': '(fed bids for|\\bfed bids\\b|effective fed funds|secured overnight '
              'financing|\\bsofr\\b|\\b(ceo|chief '
              'executive|cfo|director|insider|executive)\\b.{0,40}\\b(sold|sells|sale '
              'of|bought)\\b.{0,30}(stock|shares)|sold \\$[\\d.,]+ (million|billion) of stock|hasn.t used up '
              'its market risk|inflation dilemma|\\bi.m a cpa\\b|crypto stocks|bitcoin drops|space '
              'sector|rocket lab|intuitive machines|stock market news for [a-z]{3} '
              '\\d|\\((jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\\.? '
              '\\d{1,2}\\)\\s*$|equal-weight etf|healthcare stocks have history)',
 'GEO_KEEP_111': '(severs? diplomatic|cuts? diplomatic ties|diplomatic ties|breaks? (off '
                 ')?diplomatic|constructive dialogue|open to .{0,20}dialogue|willing to .{0,30}dialogue|more '
                 '(us |u\\.s\\. |american )?strikes|not finished|phase one starts|orders us '
                 'diplomats|expel\\w* .{0,20}diplomats)',
 'FED': '(\\bfed\\b|federal reserve|\\bfomc\\b|\\bpowell\\b|\\bwarsh\\b|fed chair|rate (cut|hike)s?|interest '
        'rates?|fed minutes)',
 'MACRO': '(\\bcpi\\b|consumer price|\\bpce\\b|payrolls?|jobs report|nonfarm|unemployment rate|jobless '
          'claims|\\bgdp\\b|\\bpmi\\b|retail sales|ism\\b|consumer confidence|inflation '
          '(data|report|gauge|reading)|core inflation)',
 'MILITARY': '\\bstrikes?\\b|\\bstruck\\b|military|missiles?|airstrikes?|invasion|invades?|\\bwar\\b|drone|attack(s|ed)? '
             '(on|against)|\\battack on\\b|us attack|u\\.s\\. attack|strikes on',
 'GEO_MAJOR_PLACE': '(\\bcuba|havana|iran|israel|taiwan|china|chinese|russia|ukraine|north '
                    'korea|venezuela|saudi|houthi|middle east|persian gulf|strait of '
                    'hormuz|greenland|\\bu\\.?s\\.?\\b|\\bus\\b|trump|pentagon)',
 'POLICY': '(tariffs?|export (curbs?|controls?|restrictions?|bans?|bill)|chip '
           '(curbs?|export|ban|restrictions?|bill|war)|\\bcurbs?\\b|trade war|trade deal|trade '
           'truce|sanctions?|export bill|chip bill|licenses? barred|blacklist)',
 'MEGA': '(\\bnvidia\\b|\\bnvda\\b|\\bapple\\b|\\baapl\\b|\\bmicrosoft\\b|\\bmsft\\b|\\balphabet\\b|\\bgoogle\\b|\\bamazon\\b|\\bmeta\\b|facebook|\\btesla\\b|\\btsla\\b|\\bbroadcom\\b|\\bavgo\\b|\\bamd\\b|\\bmicron\\b|\\bnetflix\\b|\\bcostco\\b|\\bpalantir\\b|magnificent '
         '(seven|7)|megacaps?|mega-caps?|big tech)',
 'SEMIS': '(semiconductors?|chip ?(makers?|stocks|shares)|chips?\\b|\\basml\\b|\\btsmc\\b|\\bintel\\b|chip '
          'sector|ai stocks|ai chip)',
 'MOVE': '(\\bfall|\\bfell|\\bdrop|slump|\\bsink|sank|plunge|tumble|\\bslide|slid|sliding|selloff|sell-off|sell '
         'off|lower|losses|rout\\b|crash|rally|rallies|\\bsurge|\\bjump|\\bgains?\\b|\\brise|\\brose|record '
         'high|rebound|slip|dip|decline|soar|climb|weigh|hit|hits)',
 'DEESC': '(want(s)? peace|peace talks|peace deal|peace agreement|peace '
          'plan|cease-?fire|\\btruce\\b|de-?escalat\\w*|ready to talk|engage in talks|talks with '
          '(cuba|iran|china|russia|ukraine)|spoke with (cuba|iran|china|russia)|talking to '
          '(cuban|iranian|chinese|russian)|negotiations? (will )?begin|tariff pause|pause[sd]? (on )?(the '
          ')?tariffs?|suspend(s|ed)? (the )?tariffs?|tariffs? (paused|suspended|delayed)|trade truce|deal '
          'reached)',
 'MAJOR_US_PRINT': '(\\bcpi\\b|consumer price|\\bpce\\b|payrolls?|nonfarm|non-farm|\\bnfp\\b|unemployment '
                   'rate|jobless claims|initial claims|\\bgdp\\b|retail sales|\\bism\\b|\\bpmi\\b|consumer '
                   'confidence|consumer sentiment|jolts|durable goods|ppi\\b|producer price|fomc|fed (rate '
                   ')?decision|rate decision)',
 'PARSER_RELEVANT': '(\\bnasdaq\\b|\\bndx\\b|us100|s&p|\\bdow\\b|futures|wall '
                    'street|stocks?\\b|equit|\\bfed\\b|federal '
                    'reserve|fomc|powell|warsh|\\bcpi\\b|inflation|\\bpce\\b|jobs|payroll|treasury|yield|tariffs?|nvidia|apple|microsoft|alphabet|google|amazon|\\bmeta\\b|tesla|\\bai\\b|chips?\\b|semiconductor|\\boil\\b|iran|trump|economy|economic|recession|rates?\\b|strike|attack|\\bwar\\b|sanction|cuba|china|export|military|missile|geopolit|shutdown|default|peace|ceasefire|truce|talks|rubio|press '
                    'conference|briefing|payrolls?|jobless|retail sales|bgdpb|bpmib|bismb)',
 'PARSER_NOISE': '(\\brecipe|horoscope|celebrity|\\bnfl\\b|\\bnba\\b|movie|travel|credit card|best '
                 'savings|personal finance|retirement|holiday decor|family home|christmas present|real '
                 'estate|lottery)'}
P = {k: re.compile(v, re.I) for k, v in PATTERNS.items()}


def has(k, t):
    return P[k].search(t) is not None

def x(p, t):
    return re.search(p, t, re.I) is not None

def normalize(t):
    return re.sub(r"\s+", " ", re.sub(r"^\s*financialjuice\s*:\s*", "",
                  str(t or "").lower().replace("’", "'"))).strip()

def phone_rejects(title):
    t0 = str(title or "")
    # Przy znakach spoza ASCII zachowaj blokadę, aby uniknąć różnic między parserami.
    if not t0.isascii():
        return False
    raw = normalize(t0)
    parser_title = re.sub(r"^\s*financialjuice\s*:\s*", "", t0, flags=re.I).strip()
    # Usunięcie sufiksu może zmienić tytuł; sprawdź obie postacie.
    stripped = re.sub(r"\s*\|[^|]{0,60}$", "", parser_title).strip()
    stripped = re.sub(r"\s+[-–]\s+[^-–]{2,60}$", "", stripped).strip()
    stripped = re.sub(r"\s+", " ", stripped).strip()
    if normalize(stripped) != raw:
        return False
    # Zachowawczo: przy niejednoznacznych skrótach makro nie usuwaj blokady.
    parser_relevant = has("PARSER_RELEVANT", t0) or x(r"gdp|pmi|ism", t0)
    if len(parser_title) < 12 or not parser_relevant or has("PARSER_NOISE", t0):
        return True
    t = raw.replace("‘", "'").replace("wall street journal", "wsj")
    if has("GEO_KEEP_111", t) and x(r"cuba|cuban|havana|iran|israel|taiwan|china|russia|ukraine|trump|u\.?s\.?", t):
        return False
    if has("NOISE_111", t):
        return True
    data = has("DATA_PRINT", t)
    advice = re.sub(r"\bforecast\b", "prognoza-odczytu", t, flags=re.I) if data else t
    # W oryginale wielkość liter nie wpływa na dopasowanie (IGNORE_CASE).
    if has("ADVICE", advice) or has("NON_EVENT", t) or has("FJ_PRODUCT", t):
        return True
    us = has("US_MARK", t)
    if data and not us:
        return True
    ui = has("US_INDEX", t)
    if has("FOREIGN_MARKET", t) and not ui:
        return True
    oil = has("OIL", t)
    if has("SIDE_ASSET", t) and not x(r"stocks|futures|nasdaq|s&p|equit", t):
        if not (oil and has("OIL_SHOCK", t) and not x(r"stabil|edge|barely", t)):
            return True

    any_topic = (
        has("US_FUTURES_MOVE", t)
        or (has("MILITARY", t) and has("GEO_MAJOR_PLACE", t))
        or has("POLICY", t) or has("FED", t) or has("MACRO", t)
        or (oil and has("OIL_SHOCK", t))
        or has("MEGA", t) or (has("SEMIS", t) and has("MOVE", t))
        or has("DEESC", t)
        or x(r"press conference|news conference|news briefing|press briefing|to speak at|remarks at", t)
        or has("MAJOR_US_PRINT", t)
        or x(r"powell|warsh|fed chair|fomc minutes|fed minutes", t)
    )
    return not any_topic

def _dt(stamp):
    try:
        d = datetime.fromisoformat(str(stamp))
        return d if d.tzinfo else None
    except (TypeError, ValueError):
        return None

def load_previous(prev):
    prev = prev or {}
    meta = prev.get("meta") or {}
    legacy = meta.get("suppressed_phone_news_state")
    records = dict(legacy) if isinstance(legacy, dict) else {}
    packed = meta.get("suppression_times")
    if not packed:
        return records
    public = list(prev.get("suppressed_phone_news") or [])
    count = 0
    try:
        count = int(packed["count"])
        base = int(packed["base"])
        ages = zlib.decompress(base64.b64decode(packed["data"]))
        if len(ages) != count or count > len(public):
            raise ValueError("niezgodny stan blokad")
    except Exception:
        # Nie przywracaj ukrytych wiadomości, jeśli nie da się odczytać czasu.
        stamp = str(prev.get("updated_at") or datetime.now(timezone.utc).isoformat())
        for t in public:
            records.setdefault(t, stamp)
        return records
    for t, age in zip(public[:count], ages):
        stamp = datetime.fromtimestamp((base - age) * 3600, timezone.utc).isoformat() if age != 255 else ""
        records[t] = stamp
    return records

def bound(records, now, current=None):
    visible = set()
    for n in current or []:
        if isinstance(n, dict):
            import news_events
            visible.add(normalize(news_events.title(n)))
    out = {}
    for t, stamp in (records or {}).items():
        if not isinstance(t, str) or not t.strip():
            continue
        k = normalize(t)
        # Rzeczywisty telefon może przyjąć część nagłówków, które starsza
        # symulacja uznawała za odrzucone. Zachowaj blokady ogólnego filtra.
        import news_durable
        must_hide = bool(news_durable.reason(t))
        import news_republished
        if news_republished.ENABLED and k in news_republished.phone_titles():
            must_hide = True
        if k in visible or (phone_rejects(k) and not must_hide):
            continue
        d = _dt(stamp)
        # Telefon i jego pamięć odrzucają wiadomości po 20 godzinach.
        if d is not None and (now - d).total_seconds() > RETENTION_H * 3600:
            continue
        if k in out:
            previous = _dt(out[k])
            if d is not None and (previous is None or d > previous):
                out[k] = stamp
        else:
            out[k] = stamp

    def order(kv):
        d = _dt(kv[1])
        return d.timestamp() if d else now.timestamp()

    ordered = sorted(out.items(), key=order)
    # Dodatkowe ograniczenie przy dużym napływie wiadomości:
    # zachowaj co najmniej pełne 20 godzin działania telefonu.
    size = len(json.dumps([k for k, _ in ordered], ensure_ascii=False).encode("utf-8"))
    if size > SOFT_BYTES:
        smaller = []
        for k, stamp in ordered:
            d = _dt(stamp)
            if size > SOFT_BYTES and d is not None and (now-d).total_seconds() > 20.1*3600:
                size -= len(json.dumps(k, ensure_ascii=False).encode("utf-8")) + 2
                continue
            smaller.append((k, stamp))
        ordered = smaller
    return dict(ordered)

def publish(radar, records):
    titles = list(records)
    now_stamp = radar.get("updated_at")
    ref = _dt(now_stamp) or datetime.now(timezone.utc)
    base = int(ref.timestamp() // 3600)
    ages = bytearray()
    for t in titles:
        d = _dt(records[t])
        if d is None:
            ages.append(255)
        else:
            # Zaokrąglenie w górę zachowuje blokadę nieco dłużej, nigdy krócej.
            hour = -int((-d.timestamp()) // 3600)
            ages.append(max(0, min(254, base-hour)))
    data = base64.b64encode(zlib.compress(bytes(ages), 9)).decode("ascii")
    radar["meta"].pop("suppressed_phone_news_state", None)
    radar["meta"]["suppression_times"] = {"count": len(titles), "base": base, "data": data}
    radar["suppressed_phone_news"] = titles


def save_radar(path, radar):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(radar, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(path)
