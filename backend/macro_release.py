"""Pierwsze depesze i treść ważnych publikacji makro z wiarygodnych źródeł."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import news_filter as nf

WARSAW = ZoneInfo("Europe/Warsaw")

_RULES = [
    (r"Protokół", r"\b(fed|fomc|federal reserve)( meeting)? minutes\b|\bminutes (of|from) (the )?(fed|fomc|federal reserve)|\bfed staff\b"),
    (r"Decyzja Fed", r"\b(fed|fomc|federal reserve)\b.*\b(decision|statement|rate|rates|cuts?|raises?|holds?|hikes?|leaves?)\b|\bfed funds\b|\bfederal funds\b"),
    (r"Konferencja prasowa", r"\b(press conference|powell|warsh)\b"),
    (r"Inflacja bazowa CPI|Inflacja CPI", r"\bcpi\b|consumer prices?|consumer price index"),
    (r"Inflacja PCE", r"\bpce\b|personal consumption|personal income"),
    (r"Raport z rynku pracy|\bNFP\b", r"non[- ]?farm|\bnfp\b|payrolls|\bjobs report\b"),
    (r"Stopa bezrobocia", r"\bunemployment rate\b"),
    (r"Średnie zarobki", r"hourly earnings|average earnings"),
    (r"^PKB", r"\bgdp\b|economic growth"),
    (r"Sprzedaż detaliczna", r"retail sales"),
    (r"ISM przemysł", r"\bism\b.*manufactur|manufactur.*\bism\b"),
    (r"ISM usługi", r"\bism\b.*(services|non-manufactur)"),
    (r"Wystąpienie szefa Fed", r"testif|testimony"),
    (r"PPI", r"\bppi\b|producer prices?"),
]
_PREVIEW = re.compile(
    r"ahead of|\bawait|\bpreview|\bbefore\b|\bwhat to expect|\blook ahead|\bset to\b|"
    r"\bwill be released|\bupcoming|\bdue (at|today|later)|\?\s*$", re.I)
_DIRECT = re.compile(r"^(cnbc|marketwatch|investing\.com|yahoo finance|wsj|wall street journal|financial times|ft)\b", re.I)
_MARKET_ONLY = re.compile(
    r"^(us |u\.s\. )?(stocks?|wall street|nasdaq|s&p|dow|treasury|dollar|futures|gold|yields|investors)\b|"
    r"\bas investors\b|\bafter fed minutes\b", re.I)


def dt(v):
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=WARSAW)
    if not v or not isinstance(v, str):
        return None
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=WARSAW)
    except ValueError:
        return None


def title_of(n):
    return str(n.get("title_original") or n.get("title") or "")


def time_of(n):
    return (dt(n.get("release_published_at")) or dt(n.get("_published"))
            or dt(n.get("published")) or dt(n.get("published_at")))


_GENERIC_MINUTES = re.compile(
    r"^(?:minutes of (?:the )?(?:federal open market committee|fomc|fed)(?: meeting)?|"
    r"(?:fed|federal reserve|fomc) (?:releases|releases its|publishes) (?:the )?(?:fomc |meeting )?minutes)"
    r"(?:,?\s*(?:december|january|february|march|april|may|june|july|august|september|october|november)[\d\s,–-]*)?[.]?$",
    re.I)


def is_via_aggregator(n):
    src = str(n.get("source") or "").lower()
    url = str(n.get("url") or "").lower()
    return "google news" in src or "biggo" in src or "news.google.com/" in url or "biggo.com" in url


def substantive(n):
    return not _GENERIC_MINUTES.search(title_of(n).strip())


def source_rank(n):
    """0 = agencja/FinancialJuice, 1 = bezpośrednia duża redakcja, None = niewiarygodne."""
    if nf.is_major_wire(n) and not nf.is_aggregator(n):
        return 0
    s = str(n.get("source") or "")
    if _DIRECT.match(s) and not nf.is_aggregator(n):
        return 1
    return None


def recent_events(calendar, now, minutes=60):
    out = []
    if not isinstance(calendar, dict):
        return out
    for e in calendar.get("events") or []:
        if not isinstance(e, dict) or e.get("importance") != "wysoka":
            continue
        t = dt(e.get("time_utc") or e.get("time_pl"))
        if t is not None and timedelta(0) <= now - t <= timedelta(minutes=minutes):
            out.append((t, e))
    out.sort(key=lambda x: x[0], reverse=True)
    return out


def pattern_for(e):
    title = str(e.get("title_pl") or "")
    for name, pat in _RULES:
        if re.search(name, title, re.I):
            return re.compile(pat, re.I)
    return None


def matches(e, n):
    pat = pattern_for(e)
    if pat is None or not isinstance(n, dict) or n.get("synthetic") or n.get("published_missing"):
        return False
    t = title_of(n)
    if not t or not pat.search(t) or _PREVIEW.search(t):
        return False
    name = str(e.get("title_pl") or "")
    if "Protokół" not in name and re.search(r"\bminutes\b", t, re.I):
        return False
    if "CPI" in name and "bazowa" not in name and re.search(r"\bcore cpi\b", t, re.I):
        # Bazowy CPI opisuje osobne wydarzenie z tej samej godziny.
        return False
    return True


def event_headlines(e, release, items, now):
    out = []
    seen = set()
    end = min(now, release + timedelta(minutes=60))
    for n in items or []:
        if not matches(e, n):
            continue
        t = time_of(n)
        if t is None or t < release or t > end:
            continue
        rank = source_rank(n)
        if rank is None:
            continue
        key = n.get("id") or title_of(n)
        if key in seen:
            continue
        seen.add(key)
        out.append(n)
    out.sort(key=lambda n: time_of(n).timestamp())
    return out


def _direct_content(n):
    return not _MARKET_ONLY.search(title_of(n))


def first_headlines(calendar, items, now, minutes=120):
    """Zwraca [(wydarzenie, pierwsza wiarygodna depesza)] dla ważnych publikacji z ostatnich 2 godzin."""
    result = []
    used = set()
    for release, e in recent_events(calendar, now, minutes):
        hs = [h for h in event_headlines(e, release, items, now)
              if substantive(h) and (nf.classify(title_of(h)).get("keep")
                                     or nf.parse_macro_actual(title_of(h)))]
        if not hs:
            continue
        content = [h for h in hs if _direct_content(h)] or hs
        wires = [h for h in content if source_rank(h) == 0
                 and time_of(h) <= release + timedelta(minutes=15)
                 and nf.source_publisher(h).lower() != "federal reserve"]
        direct = [h for h in wires if not is_via_aggregator(h)]
        wires = direct or wires
        pool = wires or content
        # Dla odczytów liczbowych pierwszeństwo ma sama depesza z odczytem.
        actual = [h for h in pool if nf.parse_macro_actual(title_of(h))]
        candidates = actual or pool
        chosen = candidates[0]
        # Zapisane wiadomości mają czas zaokrąglony do minut. Nie zmieniaj wcześniej wybranej
        # pierwszej depeszy tylko dlatego, że jej surowy wpis zniknął z RSS.
        saved = {title_of(h): dt(h.get("release_published_at")) for h in items or []
                 if isinstance(h, dict) and dt(h.get("release_published_at"))
                 and release <= dt(h.get("release_published_at")) <= release + timedelta(minutes=60)}
        prior = [h for h in candidates if title_of(h) in saved]
        if prior:
            previous = min(prior, key=lambda h: saved[title_of(h)])
            pt = saved[title_of(previous)]
            exact_times = dict(saved)
            for h in items or []:
                if isinstance(h, dict) and dt(h.get("published")) is not None:
                    exact_times.setdefault(title_of(h), dt(h.get("published")))
            earlier = False
            for h in candidates:
                ht = exact_times.get(title_of(h))
                if ht is not None:
                    is_earlier = ht < pt
                else:
                    is_earlier = time_of(h) < pt.replace(second=0, microsecond=0)
                if is_earlier:
                    chosen = h
                    earlier = True
                    break

            if not earlier:
                chosen = dict(previous)
                chosen["release_published_at"] = pt.isoformat(timespec="seconds")
        key = chosen.get("id") or title_of(chosen)
        if key not in used:
            used.add(key)
            result.append((e, chosen))
    return result


def content_for_analysis(calendar, published, now, usable):
    """Najnowsza ważna publikacja (do 60 min) z opublikowaną, polską depeszą."""
    for release, e in recent_events(calendar, now, 60):
        hs = [h for h in event_headlines(e, release, published, now)
              if substantive(h) and usable(h) and (nf.classify(title_of(h)).get("keep")
                                                  or nf.parse_macro_actual(title_of(h)))]
        if not hs:
            continue
        wires = [h for h in hs if source_rank(h) == 0]
        direct = [h for h in wires if not is_via_aggregator(h)]
        pool = direct or wires or [h for h in hs if not is_via_aggregator(h)]
        if not pool:
            continue
        content = [h for h in pool if _direct_content(h)] or pool

        def rank(h):
            t = title_of(h).lower()
            score = 0
            if nf.parse_macro_actual(title_of(h)):
                score += 4
            if re.search(r"\b(most|majority|all|almost all|many) (fomc )?participants\b", t):
                score += 3
            if "inflation" in t and "Protokół" in str(e.get("title_pl") or ""):
                score += 2
            return -score, time_of(h).timestamp()

        best = sorted(content, key=rank)[0]
        quote = str(best.get("title_pl") or "").strip()
        quote = quote.replace("\u200b", "").replace("\u2014", "-").replace("„", "").replace("”", "")
        quote = re.sub(r"\s+", " ", quote).strip()
        src = nf.source_publisher(best) or str(best.get("source") or "")
        sentence = (f"{e.get('title_pl')} ({release.astimezone(WARSAW).strftime('%H:%M')}), "
                    f"według {src}: „{quote.rstrip('.')}”.")
        return {"event_id": e.get("id"), "event_time": release.isoformat(),
                "headline_id": best.get("id"), "quote": quote, "sentence": sentence}
    return None


def without_release_sentence(analysis):
    if not isinstance(analysis, dict):
        return analysis
    a = dict(analysis)
    sentence = a.pop("macro_release_pl", None)
    a.pop("macro_release_event", None)
    if sentence and isinstance(a.get("text_pl"), str):
        a["text_pl"] = a["text_pl"].replace(sentence, "").replace("  ", " ").strip()
    return a


def add_release_sentence(analysis, content):
    if not isinstance(analysis, dict) or not isinstance(analysis.get("text_pl"), str):
        return analysis
    a = without_release_sentence(analysis)
    if content:
        text = a["text_pl"].strip()
        a["text_pl"] = (text + " " + content["sentence"]).strip()
        a["macro_release_pl"] = content["sentence"]
        a["macro_release_event"] = content.get("event_id")
    return a
