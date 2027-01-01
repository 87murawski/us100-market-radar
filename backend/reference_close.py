"""Dated closing references for daily changes; never trusts Yahoo previousClose metadata."""
from __future__ import annotations

import json
import math
import sys
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CNBC = {"QQQ": "QQQ", "^NDX": ".NDX", "NQ=F": "@ND.1"}
YAHOO = "Yahoo Finance 1d"
STATE = {"enabled": False, "now": None, "cache": {}, "previous": {}, "cash": None}


class ReferenceError_(RuntimeError):
    pass


def positive(v):
    try:
        if isinstance(v, str):
            v = v.replace(",", "").strip()
        x = float(v)
        return x if math.isfinite(x) and x > 0 else None
    except (TypeError, ValueError):
        return None


def enabled():
    return bool(STATE["enabled"])


def start(u, now, previous=None):
    previous = previous or {}
    market = previous.get("market") or {}
    saved = (market.get("reference_check") or {}).get("references") or {}
    STATE.update(enabled=True, now=now, cache={}, previous=dict(saved), cash=None, u=u, carried=None)


def stop():
    STATE.update(enabled=False, now=None, cache={}, previous={}, cash=None, carried=None)


def clock(u, now=None):
    return now or STATE.get("now") or u.now_utc()


def cash_day(u, d):
    return d.weekday() < 5 and d.isoformat() not in u.US_CASH_HOLIDAYS


def previous_cash_day(u, d):
    d -= timedelta(days=1)
    while not cash_day(u, d):
        d -= timedelta(days=1)
    return d


def close_time(u, d):
    hour = 13 if d.isoformat() in u.US_CASH_EARLY_CLOSE else 16
    return datetime(d.year, d.month, d.day, hour, 0, tzinfo=u.NEW_YORK)


def latest_completed_cash_day(u, now):
    d = now.astimezone(u.NEW_YORK).date()
    if cash_day(u, d) and now >= close_time(u, d):
        return d
    return previous_cash_day(u, d)


def expected_day(u, symbol, now=None):
    """Previous completed session before the current New York trading day.

    Premarket, regular trading and postmarket of the same day share one reference.
    Futures settlement rolls to the new CME day at 18:00 ET.
    """
    ny = clock(u, now).astimezone(u.NEW_YORK)
    d = ny.date()
    if symbol != "NQ=F":
        return previous_cash_day(u, d)
    if ny.hour < 18:
        d -= timedelta(days=1)
    while d.weekday() >= 5 or d.isoformat() in u.CME_FULL_HOLIDAYS:
        d -= timedelta(days=1)
    return d


def _get(u, url):
    return json.loads(u.http_get(url, timeout=8))


def yahoo_daily(u, symbol):
    last = None
    for host in ("query1", "query2"):
        try:
            url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/"
                   f"{urllib.parse.quote(symbol, safe='')}?interval=1d&range=1mo")
            res = _get(u, url)["chart"]["result"][0]
            meta = res.get("meta") or {}
            if meta.get("symbol") and meta["symbol"] != symbol:
                raise ValueError("inny instrument Yahoo")
            q = res["indicators"]["quote"][0]
            closes = q.get("close") or []
            bars = {}
            for i, t in enumerate(res.get("timestamp") or []):
                c = positive(closes[i]) if i < len(closes) else None
                d = datetime.fromtimestamp(int(t), timezone.utc).astimezone(u.NEW_YORK).date()
                if c:
                    bars[d.isoformat()] = {"close": c}
                    for k in ("high", "low"):
                        arr = q.get(k) or []
                        bars[d.isoformat()][k] = positive(arr[i]) if i < len(arr) else None
            return {"bars": bars, "meta": meta}
        except Exception as e:
            last = e
    raise RuntimeError(f"Yahoo daily {symbol}: {last}")


def cnbc_daily(u, symbol):
    url = ("https://ts-api.cnbc.com/harmony/app/charts/1M.json?symbol="
           + urllib.parse.quote(CNBC[symbol], safe=""))
    data = _get(u, url)
    bars = {}
    for b in (data.get("barData") or {}).get("priceBars") or []:
        try:
            t = str(b.get("tradeTime") or "")
            if len(t) >= 8:
                d = datetime.strptime(t[:8], "%Y%m%d").date()
            else:
                d = datetime.fromtimestamp(int(b["tradeTimeinMills"]) / 1000, timezone.utc).astimezone(u.NEW_YORK).date()
            c = positive(b.get("close"))
            if c:
                bars[d.isoformat()] = {"close": c, "high": positive(b.get("high")), "low": positive(b.get("low"))}
        except (TypeError, ValueError, KeyError):
            continue
    if not bars:
        raise ValueError(f"brak dziennych danych CNBC {symbol}")
    return {"bars": bars, "meta": {}}


def _load(u, provider, symbol):
    try:
        data = yahoo_daily(u, symbol) if provider == YAHOO else cnbc_daily(u, symbol)
    except Exception as e:
        u.log("Dane dzienne niedostępne:", provider, symbol, str(e)[:180])
        data = {"bars": {}, "meta": {}}
    return provider, symbol, data


def prefetch(u, symbols=None):
    symbols = list(symbols or ("QQQ", "^NDX", "NQ=F"))
    jobs = [(p, s) for s in symbols for p in (YAHOO, "CNBC 1d") if (p, s) not in STATE["cache"]]
    if not jobs:
        return
    with ThreadPoolExecutor(max_workers=min(6, len(jobs))) as ex:
        for p, s, data in ex.map(lambda j: _load(u, j[0], j[1]), jobs):
            STATE["cache"][(p, s)] = data


def source(u, provider, symbol):
    if (provider, symbol) not in STATE["cache"]:
        prefetch(u, [symbol])
    return STATE["cache"][(provider, symbol)]


def close_enough(a, b, symbol="QQQ"):
    a, b = positive(a), positive(b)
    if not a or not b:
        return False
    # Published values are rounded to two decimals. Futures may have small settlement revisions.
    tolerance = 0.0005 if symbol == "NQ=F" else 0.0001
    return abs(a - b) <= max(0.011, b * tolerance)


def key(symbol, d):
    return f"{symbol}|{d.isoformat() if isinstance(d, date) else d}"


def resolve(u, symbol, d):
    """Return a dated close, comparing Yahoo daily bars with independent CNBC daily bars."""
    k = key(symbol, d)
    cache_key = ("resolved", k)
    if cache_key in STATE["cache"]:
        return STATE["cache"][cache_key]
    y = source(u, YAHOO, symbol)
    c = source(u, "CNBC 1d", symbol)
    ds = d.isoformat()
    yv = positive((y["bars"].get(ds) or {}).get("close"))
    cv = positive((c["bars"].get(ds) or {}).get("close"))
    meta = y.get("meta") or {}
    official = None
    if symbol != "NQ=F":
        mt, mp = positive(meta.get("regularMarketTime")), positive(meta.get("regularMarketPrice"))
        if mt and mp:
            mdate = datetime.fromtimestamp(mt, timezone.utc).astimezone(u.NEW_YORK).date()
            if mdate == d and clock(u) >= close_time(u, d):
                official = mp
    saved = STATE["previous"].get(k) or {}
    sv = positive(saved.get("value")) if saved.get("date") == ds else None

    result = None
    if yv and cv:
        if close_enough(yv, cv, symbol):
            result = {"value": yv, "sources": [YAHOO, "CNBC 1d"], "yahoo": yv, "cnbc": cv}
        else:
            u.log("Niezgodne zamknięcia dzienne:", symbol, ds, "Yahoo", yv, "CNBC", cv)
            for tie in (official if official and not close_enough(yv, official, symbol) else None, sv):
                if not tie:
                    continue
                if close_enough(cv, tie, symbol) and not close_enough(yv, tie, symbol):
                    result = {"value": cv, "sources": ["CNBC 1d"], "disagreement": True}
                    break
                if close_enough(yv, tie, symbol) and not close_enough(cv, tie, symbol):
                    result = {"value": yv, "sources": [YAHOO], "disagreement": True}
                    break
    elif yv:
        result = {"value": yv, "sources": [YAHOO]}
    elif cv:
        result = {"value": cv, "sources": ["CNBC 1d"]}
    elif official:
        result = {"value": official, "sources": ["Yahoo Finance zamknięcie sesji"]}
    elif sv:
        result = {"value": sv, "sources": ["poprzednia zweryfikowana aktualizacja"]}
    if result:
        result.update(symbol=symbol, date=ds)
    STATE["cache"][cache_key] = result
    return result


def current(u, symbol, now=None):
    return resolve(u, symbol, expected_day(u, symbol, now))


def correct_chart(u, chart):
    symbol = chart.get("symbol")
    if not enabled() or symbol not in CNBC:
        return chart
    if symbol == "NQ=F":
        # The displayed futures change is normally measured from the US cash close.
        # Keep fetching charts usable even if daily futures data are unavailable.
        ref = current(u, symbol)
        value = ref["value"] if ref else None
    else:
        ref = current(u, symbol)
        value = ref["value"] if ref else None
    chart["prev_close"] = float(value) if value else None
    price = chart.get("price")
    chart["change_pct"] = (float(price) / value - 1.0) * 100.0 if price and value else None
    chart["reference_date"] = ref["date"] if ref else None
    return chart


def previous_futures_day(u, d):
    d -= timedelta(days=1)
    while d.weekday() >= 5 or d.isoformat() in u.CME_FULL_HOLIDAYS:
        d -= timedelta(days=1)
    return d


def latest_closed_futures_day(u, now):
    ny = now.astimezone(u.NEW_YORK)
    d = ny.date()
    if ny.hour < 17:
        d -= timedelta(days=1)
    while d.weekday() >= 5 or d.isoformat() in u.CME_FULL_HOLIDAYS:
        d -= timedelta(days=1)
    return d


def closed_futures_day(u, market, now):
    import futures_fallback
    last = market.get("last_trade_time")
    if not isinstance(last, datetime) and positive(market.get("last_trade_ts")):
        last = datetime.fromtimestamp(float(market["last_trade_ts"]), timezone.utc)
    if isinstance(last, datetime):
        session = futures_fallback.futures_session_date(last)
        while session.weekday() >= 5 or session.isoformat() in u.CME_FULL_HOLIDAYS:
            session -= timedelta(days=1)
    else:
        session = latest_closed_futures_day(u, now)
    return previous_futures_day(u, session)


def cnbc_quote_references(u):
    """Daily references from CNBC's dated quote; its monthly futures chart is often empty."""
    k = ("cnbc_quote_references", "NQ=F")
    if k in STATE["cache"]:
        return STATE["cache"][k]
    result = {}
    try:
        url = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols="
               + urllib.parse.quote(CNBC["NQ=F"], safe="")
               + "&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json")
        quotes = _get(u, url)["FormattedQuoteResult"]["FormattedQuote"]
        if isinstance(quotes, dict):
            quotes = [quotes]
        for q in quotes:
            if q.get("symbol") != CNBC["NQ=F"]:
                continue
            t = str(q.get("last_time") or "")
            if len(t) == 10:
                session = date.fromisoformat(t)
                if session.weekday() == 6:
                    session += timedelta(days=1)
            else:
                dt = datetime.fromisoformat(t.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=u.NEW_YORK)
                import futures_fallback
                session = futures_fallback.futures_session_date(dt)
            now = clock(u)
            if session > now.astimezone(u.NEW_YORK).date() + timedelta(days=1):
                continue
            prev = positive(q.get("previous_day_closing"))
            if prev:
                result[previous_futures_day(u, session).isoformat()] = {
                    "value": prev, "session": session.isoformat()}
            settled = positive(q.get("settlePrice"))
            sd = str(q.get("settleDate") or "")[:10]
            if settled and sd:
                try:
                    settled_day = date.fromisoformat(sd)
                    if now >= datetime(settled_day.year, settled_day.month, settled_day.day, 17, tzinfo=u.NEW_YORK):
                        result.setdefault(settled_day.isoformat(), {"value": settled, "session": sd})
                except ValueError:
                    pass
            hi, lo = positive(q.get("high")), positive(q.get("low"))
            if hi and lo and hi >= lo:
                STATE["cache"][("cnbc_quote_range", session.isoformat())] = {"high": hi, "low": lo}
    except Exception as e:
        u.log("CNBC NQ=F: brak notowania do kontroli zamknięcia:", str(e)[:180])
    STATE["cache"][k] = result
    return result


def closed_futures_reference(u, d):
    ref = resolve(u, "NQ=F", d)
    quote = cnbc_quote_references(u).get(d.isoformat())
    cv = quote["value"] if quote else None
    if not cv:
        return dict(ref) if ref else None
    if not ref:
        return {"value": cv, "sources": ["CNBC notowanie"], "cnbc": cv,
                "symbol": "NQ=F", "date": d.isoformat()}
    out = dict(ref)
    out["sources"] = list(ref.get("sources") or [])
    if "CNBC notowanie" not in out["sources"]:
        out["sources"].append("CNBC notowanie")
    out["cnbc"] = cv
    y = source(u, YAHOO, "NQ=F")["bars"].get(d.isoformat()) or {}
    if positive(y.get("close")):
        out["yahoo"] = positive(y["close"])
    if not close_enough(ref["value"], cv, "NQ=F"):
        out["disagreement"] = True
        out["independent_mismatch"] = True
    return out


def futures_value(u, now=None):
    ref = current(u, "NQ=F", now)
    return ref["value"] if ref else None


def correct_futures_market(u, market):
    if not enabled() or not market:
        return market
    if market.get("index_close_fallback") or market.get("symbol") == "^NDX":
        return market
    value = futures_value(u)
    ref_label = u.NQ_CHANGE_REF
    if not value:
        value = nq_cash(u, market.get("m15"), clock(u))
        ref_label = u.NQ_SESSION_CHANGE_REF
    if value and market.get("price"):
        market["prev_close"] = float(value)
        market["change_pct"] = (float(market["price"]) / float(value) - 1.0) * 100.0
        market["change_reference"] = ref_label
    else:
        # Do not retain an unverified percentage from provider metadata.
        market["prev_close"] = None
        market["change_pct"] = 0.0
        market["change_reference"] = "vs wcześniejsze notowanie NQ=F"
    return market


def _closing_bar(u, bars, d):
    end = close_time(u, d)
    clean = []
    for ts, c in bars:
        c = positive(c)
        if c:
            clean.append((float(ts), c))
    clean.sort()
    best = None
    # Estimate bar length near the close. A candle's close is the price at its END.
    near = [t for t, _ in clean if abs(t - end.timestamp()) <= 3600]
    diffs = sorted(b - a for a, b in zip(near, near[1:]) if b > a)
    interval = diffs[len(diffs) // 2] if diffs else None
    if interval not in (60, 120, 300, 900, 1800, 3600):
        interval = None
    for ts, c in clean:
        dt = datetime.fromtimestamp(ts, timezone.utc).astimezone(u.NEW_YORK)
        if dt.date() != d:
            continue
        if end - timedelta(minutes=20) <= dt <= end + timedelta(minutes=5):
            if interval:
                # Do not use a candle that starts entirely after the cash close.
                distance = abs((ts + interval) - end.timestamp())
                if ts > end.timestamp():
                    continue
                rank = (distance, -ts)
            else:
                rank = (1 if ts > end.timestamp() else 0, -ts)
            if best is None or rank < best[0]:
                best = (rank, c)
    return best[1] if best else None


def cnbc_precise_futures(u, d):
    """One-minute candle ending at the cash close, when CNBC still retains that session."""
    k = ("cnbc_intraday_1m", "NQ=F")
    if k not in STATE["cache"]:
        bars = []
        try:
            import futures_fallback
            bars = [(b["t"], b["c"]) for b in futures_fallback.cnbc_bars(u, "1D", clock(u))]
        except Exception as e:
            u.log("CNBC NQ=F: brak świec 1m na zamknięciu sesji:", str(e)[:160])
        STATE["cache"][k] = bars
    end = close_time(u, d).timestamp()
    for ts, c in STATE["cache"][k]:
        if end - 120 <= ts <= end - 60 and ts <= clock(u).timestamp():
            if ts == end - 60:
                return positive(c)
    values = [positive(c) for ts, c in STATE["cache"][k]
              if end - 120 <= ts < end and ts <= clock(u).timestamp()]
    return values[-1] if values else None


def cnbc_futures_intraday(u):
    k = ("cnbc_intraday", "NQ=F")
    if k not in STATE["cache"]:
        bars = []
        try:
            import futures_fallback
            bars = [(b["t"], b["c"]) for b in futures_fallback.cnbc_bars(u, "5D", clock(u))]
        except Exception as e:
            u.log("CNBC NQ=F: brak świec na zamknięciu sesji:", str(e)[:160])
        STATE["cache"][k] = bars
    return STATE["cache"][k]


def nq_cash(u, m15, now):
    """Futures price at the latest completed US cash close, only from that exact session."""
    d = latest_completed_cash_day(u, now)
    bars = []
    try:
        if m15 is not None:
            for idx, row in m15.iterrows():
                dt = idx.to_pydatetime() if hasattr(idx, "to_pydatetime") else idx
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if dt <= now:
                    bars.append((dt.timestamp(), row["Close"]))
    except Exception as e:
        u.log("NQ=F: błąd świec zamknięcia:", str(e)[:160])
    value = cnbc_precise_futures(u, d)
    origin = "CNBC 1m"
    if not value:
        value = _closing_bar(u, bars, d)
        origin = "świece NQ=F"
    if not value:
        value = _closing_bar(u, [(t, c) for t, c in cnbc_futures_intraday(u) if t <= now.timestamp()], d)
        origin = "CNBC 5D"
    if not value:
        k = key("NQ=F cash", d)
        saved = STATE["previous"].get(k) or {}
        value = positive(saved.get("value"))
        origin = "poprzednia zweryfikowana aktualizacja"
    STATE["cash"] = {"value": value, "date": d.isoformat(), "source": origin} if value else None
    return value


def _trend_details(u, trend):
    return str(trend.get("detail") or "")


def validate(u, market, trend=None, now=None, *, stale_time=None):
    """Validate the references actually displayed. Returns (problems, report)."""
    now = clock(u, now)
    trend = trend or {}
    problems = []
    checks = []
    if not positive(market.get("price")):
        return problems, {"status": "brak ceny", "checks": [], "references": dict(STATE["previous"])}

    basis = market.get("change_basis") if isinstance(market.get("change_basis"), dict) else {}
    symbol = basis.get("symbol") or market.get("change_from") or market.get("symbol") or "NQ=F"
    reference = positive(basis.get("reference")) if basis else positive(market.get("prev_close"))
    label = str(market.get("change_reference") or "")

    def compare(sym, d, actual):
        ref = resolve(u, sym, d)
        entry = {"symbol": sym, "date": d.isoformat(), "published": actual}
        if not ref:
            problems.append(f"{sym}: brak potwierdzonego zamknięcia z {d.isoformat()}")
            entry["ok"] = False
        else:
            ok = close_enough(actual, ref["value"], sym)
            entry.update(expected=round(ref["value"], 4), sources=ref["sources"], ok=ok)
            for p in ("yahoo", "cnbc"):
                if p in ref:
                    entry[p] = ref[p]
            if not ok:
                problems.append(f"{sym}: punkt odniesienia {actual} różni się od zamknięcia {d.isoformat()} ({ref['value']:.2f})")
        checks.append(entry)
        return ref

    main_ref = None
    if market.get("index_close_fallback"):
        lt = market.get("last_trade_time")
        if not isinstance(lt, datetime):
            ts = positive(market.get("last_trade_ts"))
            lt = datetime.fromtimestamp(ts, timezone.utc) if ts else now
        d = previous_cash_day(u, lt.astimezone(u.NEW_YORK).date())
        main_ref = compare("^NDX", d, reference)
    elif symbol in ("QQQ", "^NDX"):
        main_ref = compare(symbol, expected_day(u, symbol, now), reference)
    elif symbol == "NQ=F" and label == u.NQ_SESSION_CHANGE_REF:
        d = latest_completed_cash_day(u, now)
        entry = {"symbol": "NQ=F", "date": d.isoformat(), "published": reference, "kind": "zamknięcie sesji USA"}
        cnbc = cnbc_precise_futures(u, d)
        cnbc_source = "CNBC 1m"
        if not cnbc:
            cnbc = _closing_bar(u, cnbc_futures_intraday(u), d)
            cnbc_source = "CNBC 5D"
        sources = []
        ok = bool(reference)
        if cnbc:
            sources = [cnbc_source]
            # Compare the same closing minute; allow only small differences between feeds.
            ok = ok and close_enough(reference, cnbc, "NQ=F")
            entry["cnbc"] = cnbc
            entry["difference"] = round(reference - cnbc, 4) if reference else None
        else:
            for p in ("CNBC 1d", YAHOO):
                daily = source(u, p, "NQ=F")["bars"].get(d.isoformat()) or {}
                hi, lo = positive(daily.get("high")), positive(daily.get("low"))
                if hi and lo:
                    sources = [p]
                    ok = ok and lo * 0.999 <= reference <= hi * 1.001
                    break
            if not sources:
                saved = STATE["previous"].get(key("NQ=F cash", d)) or {}
                if positive(saved.get("value")):
                    sources = ["poprzednia zweryfikowana aktualizacja"]
                    ok = ok and close_enough(reference, saved["value"], "NQ=F")
        recorded = STATE.get("cash")
        if recorded and reference and close_enough(recorded.get("value"), reference, "NQ=F"):
            if recorded.get("date") != d.isoformat():
                ok = False
        elif not stale_time:
            previous_basis = basis.get("reference_date")
            if previous_basis and previous_basis != d.isoformat():
                ok = False
            elif not recorded and not previous_basis:
                ok = False
        if not sources:
            ok = False
        entry.update(sources=sources, ok=bool(ok))
        checks.append(entry)
        if not ok:
            problems.append(f"NQ=F: niepotwierdzona cena na zamknięciu sesji USA z {d.isoformat()}")
        else:
            main_ref = {"symbol": "NQ=F cash", "date": d.isoformat(),
                        "value": cnbc if cnbc else reference, "sources": sources}
    elif symbol == "NQ=F" and market.get("closed_session_change"):
        sd = date.fromisoformat(market["closed_session_change"])
        d = previous_futures_day(u, sd)
        ref = closed_futures_reference(u, d)
        entry = {"symbol": "NQ=F", "date": d.isoformat(), "published": reference,
                 "kind": "rozliczenie przed zakończoną sesją CME", "session": sd.isoformat()}
        if not ref:
            ok = False
            problems.append(f"NQ=F: brak potwierdzonego zamknięcia z {d.isoformat()}")
        else:
            ok = close_enough(reference, ref["value"], "NQ=F") and not ref.get("independent_mismatch")
            recorded = basis.get("reference_date")
            if recorded and recorded != d.isoformat():
                ok = False
            entry.update(expected=round(ref["value"], 4), sources=ref["sources"])
            for source_name in ("yahoo", "cnbc"):
                if source_name in ref:
                    entry[source_name] = ref[source_name]
            if not ok:
                problems.append(f"NQ=F: niezgodny punkt odniesienia zakończonej sesji {sd.isoformat()} "
                                f"(publikacja {reference}, rozliczenie {d.isoformat()}: {ref['value']:.2f}"
                                + (f", CNBC {ref['cnbc']:.2f}" if ref.get("cnbc") else "") + ")")
        entry["ok"] = bool(ok)
        checks.append(entry)
        if ok:
            main_ref = ref
    elif symbol == "NQ=F":
        main_ref = compare("NQ=F", expected_day(u, "NQ=F", now), reference)
    else:
        problems.append(f"nieznane źródło zmiany dziennej: {symbol}")

    # Arithmetic consistency of the displayed percentage.
    change = market.get("change_pct")
    try:
        change = float(change)
        if not math.isfinite(change):
            raise ValueError()
    except (TypeError, ValueError):
        change = None
    bp = positive(basis.get("price")) if basis else positive(market.get("price"))
    if change is None or not bp or not reference:
        if not problems:
            problems.append("brak danych do kontroli zmiany dziennej")
    elif abs((bp / reference - 1.0) * 100.0 - change) > 0.03:
        problems.append("wyświetlana zmiana procentowa nie zgadza się z punktem odniesienia")

    lq = market.get("live_qqq")
    if isinstance(lq, dict):
        d = expected_day(u, "QQQ", now)
        if symbol == "QQQ" and reference and close_enough(lq.get("prev_close"), reference):
            qref = main_ref
        else:
            qref = compare("QQQ", d, positive(lq.get("prev_close")))
        qp, qr = positive(lq.get("price")), positive(lq.get("prev_close"))
        if qref and qp and qr:
            try:
                lc = float(lq.get("change_pct"))
            except (TypeError, ValueError):
                lc = float("nan")
            if not math.isfinite(lc) or abs((qp / qr - 1.0) * 100.0 - lc) > 0.03:
                problems.append("żywa zmiana QQQ nie zgadza się z poprzednim zamknięciem")

    ts = trend.get("source")
    tc = trend.get("source_change_pct")
    if ts in ("QQQ", "^NDX") and tc is not None:
        # The trend source should carry the same dated daily change as its instrument.
        try:
            tc = float(tc)
        except (TypeError, ValueError):
            tc = float("nan")
        expected_change = None
        if ts == symbol:
            expected_change = change
        elif ts == "QQQ" and isinstance(lq, dict):
            expected_change = lq.get("change_pct")
        if expected_change is not None:
            if not math.isfinite(tc) or abs(tc - float(expected_change)) > 0.03:
                problems.append(f"zmiana dzienna w tendencji {ts} jest niezgodna z wyświetlaną zmianą")

    refs = {}
    for item in checks:
        if item.get("ok") and item.get("expected") is not None:
            refs[key(item["symbol"], item["date"])] = {
                "symbol": item["symbol"], "date": item["date"],
                "value": item["expected"], "sources": item.get("sources") or []}
    if main_ref and main_ref.get("symbol") == "NQ=F cash":
        refs[key("NQ=F cash", main_ref["date"])] = dict(main_ref)
    # Keep previously verified references for other symbols; they are addressed by exact date.
    for k, v in STATE["previous"].items():
        if k not in refs and isinstance(v, dict):
            try:
                if (now.astimezone(u.NEW_YORK).date() - date.fromisoformat(v["date"])).days <= 10:
                    refs[k] = v
            except (KeyError, TypeError, ValueError):
                pass

    # Replace cash-close values retained by the older, less precise check.
    latest = latest_completed_cash_day(u, now)
    cash_key = key("NQ=F cash", latest)
    cash_saved = refs.get(cash_key)
    if isinstance(cash_saved, dict) and cash_saved.get("sources") != ["CNBC 1m"]:
        precise = cnbc_precise_futures(u, latest)
        if precise:
            refs[cash_key] = {"symbol": "NQ=F cash", "date": latest.isoformat(),
                              "value": precise, "sources": ["CNBC 1m"]}

    report = {
        "status": "error" if problems else "ok",
        "symbol": main_ref.get("symbol") if main_ref else symbol,
        "date": main_ref.get("date") if main_ref else None,
        "value": round(float(main_ref["value"]), 4) if main_ref else None,
        "checks": checks,
        "problems": problems,
        "references": refs,
    }
    return problems, report


def unavailable_market(u, market, now):
    """Hide unverified market values while allowing unrelated news to be published."""
    symbol = market.get("symbol") or "NQ=F"
    m = {
        "symbol": symbol,
        "label": f"US100 ({symbol} · brak potwierdzonych danych · nie XTB)",
        "price": 0.0, "prev_close": 0.0, "change_pct": 0.0,
        "market_open": bool(u.schedule_open(now)), "data_stale": True,
        "last_trade_time": market.get("last_trade_time") or now,
        "day_high": None, "day_low": None,
        "note": "Nie udało się potwierdzić poprzedniego zamknięcia. Brak potwierdzonych danych rynkowych; BRAK PRZEWAGI.",
    }
    t = {"status": u.TREND_NEUTRAL, "basis": "BRAK PRZEWAGI", "detail": "brak potwierdzonych danych",
         "confirmed": False, "edge_strong": False}
    return m, t


def stale_fallback(market, previous):
    """During an outage, keep the last saved price explicitly marked as stale.
    The caller refuses to do so if current sources contradict that saved reference.
    """
    pm = (previous or {}).get("market") or {}
    old = pm.get("reference_check") or {}
    if old.get("status") == "ok" and not offline_check({"market": pm}):
        report = json.loads(json.dumps(old))
        report["stale"] = True
        return report
    if not positive(pm.get("price")):
        return None
    basis = pm.get("change_basis") or {}
    ref = positive(basis.get("reference")) if basis else positive(pm.get("prev_close"))
    if not ref:
        return None
    sym = basis.get("symbol") or pm.get("change_from") or pm.get("symbol") or "NQ=F"
    checks = [{"symbol": sym, "ok": True, "expected": ref}]
    lq = pm.get("live_qqq")
    if isinstance(lq, dict) and sym != "QQQ":
        checks.append({"symbol": "QQQ", "ok": True, "expected": lq.get("prev_close")})
    return {"status": "ok", "stale": True, "legacy_unverified": True,
            "symbol": sym, "date": None, "value": ref, "checks": checks,
            "references": {}}


def require(u, radar):
    m = radar.get("market") or {}
    now = datetime.fromisoformat(radar["updated_at"]).astimezone(timezone.utc)
    carried = STATE.get("carried")
    if carried and m.get("data_ok") is False:
        if not offline_check({"market": dict(m, reference_check=carried)}):
            return carried
        raise ReferenceError_("Zablokowano publikację: zmienione wcześniejsze dane rynkowe")
    problems, report = validate(u, m, radar.get("trend"), now)
    if problems:
        raise ReferenceError_("Zablokowano publikację: niezgodne poprzednie zamknięcie; " + "; ".join(problems))
    return report


def offline_check(radar):
    """Workflow gate: the file about to be pushed must match its recorded validation."""
    if not isinstance(radar, dict):
        return ["niepoprawny radar.json"]
    m = radar.get("market") or {}
    if not positive(m.get("price")):
        return []
    report = m.get("reference_check") or {}
    if report.get("status") != "ok":
        return ["brak poprawnej kontroli poprzedniego zamknięcia"]
    basis = m.get("change_basis") or {}
    ref = positive(basis.get("reference")) if basis else positive(m.get("prev_close"))
    sym = basis.get("symbol") or m.get("change_from") or m.get("symbol") or "NQ=F"
    expected_sym = "NQ=F" if report.get("symbol") == "NQ=F cash" else report.get("symbol")
    if sym != expected_sym or not close_enough(ref, report.get("value"), sym):
        return ["punkt odniesienia zmienił się po kontroli"]
    lq = m.get("live_qqq")
    if isinstance(lq, dict):
        qref = None
        for c in report.get("checks") or []:
            if c.get("symbol") == "QQQ" and c.get("ok"):
                qref = c.get("expected")
        if not close_enough(lq.get("prev_close"), qref, "QQQ"):
            return ["punkt odniesienia QQQ zmienił się po kontroli"]
    return []


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "docs" / "radar.json"
    try:
        problems = offline_check(json.loads(path.read_text(encoding="utf-8")))
    except Exception as e:
        problems = [str(e)]
    if problems:
        print("[reference] Zablokowano publikację:", "; ".join(problems), file=sys.stderr)
        return 1
    print("[reference] Poprzednie zamknięcie jest zweryfikowane.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
