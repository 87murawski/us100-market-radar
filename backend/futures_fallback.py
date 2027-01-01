"""Zapasowe źródła kontraktów Nasdaq-100 oraz zamknięcie ^NDX, gdy kontrakty są nieaktualne."""
from __future__ import annotations

import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone


def num(v):
    try:
        if isinstance(v, str):
            v = v.replace(",", "").strip()
        x = float(v)
        return x if math.isfinite(x) and x > 0 else None
    except (TypeError, ValueError):
        return None


def frame_from_bars(bars):
    if not bars:
        return None
    import pandas as pd
    groups = {}
    for b in bars:
        k = int(b["t"]) // 900 * 900
        if k not in groups:
            groups[k] = [k, b["o"], b["h"], b["l"], b["c"]]
        else:
            g = groups[k]
            g[2] = max(g[2], b["h"])
            g[3] = min(g[3], b["l"])
            g[4] = b["c"]
    rows = []
    for k in sorted(groups):
        g = groups[k]
        rows.append((datetime.fromtimestamp(k, tz=timezone.utc), g[1], g[2], g[3], g[4]))
    return pd.DataFrame(rows, columns=["t", "Open", "High", "Low", "Close"]).set_index("t")


def last_frame_time(frame):
    if frame is None or len(frame) == 0:
        return None
    try:
        clean = frame.dropna(subset=["Close"])
        if len(clean) == 0:
            return None
        idx = clean.index[-1]
        d = idx.to_pydatetime()
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def feed_problem(u, market, now):
    """Powód, dla którego podstawowy kanał NQ=F nie nadaje się do wyświetlenia."""
    if not u.schedule_open(now):
        return ""
    if not num(market.get("price")):
        return "brak ceny NQ=F"
    last = market.get("last_trade_time")
    if u.futures_price_stale(now, last):
        age = int(max(0, (now - last).total_seconds()) // 60) if last else None
        return f"cena NQ=F z Yahoo ma {age} min" if age is not None else "brak czasu ceny NQ=F"
    if last and (last - now).total_seconds() > 300:
        return "cena NQ=F ma czas z przyszłości"
    bar = last_frame_time(market.get("m15"))
    if bar is None:
        return "Yahoo nie zwróciło świec NQ=F"
    # Świeca 15-minutowa ma czas początku; jej koniec może przypaść na przyszłość tylko pozornie.
    effective = min(now, bar + timedelta(minutes=15))
    if u.futures_price_stale(now, effective):
        age = int(max(0, (now - bar).total_seconds()) // 60)
        return f"świece 15m NQ=F z Yahoo są nieaktualne (ostatnia {age} min temu)"
    return ""


def yahoo_alt(u, host, interval, rng, now):
    url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/NQ%3DF"
           f"?interval={interval}&range={rng}&includePrePost=true")
    res = json.loads(u.http_get(url, timeout=8))["chart"]["result"][0]
    meta = res.get("meta") or {}
    if meta.get("symbol") and meta.get("symbol") != "NQ=F":
        raise ValueError("inny instrument")
    qs = ((res.get("indicators") or {}).get("quote") or [{}])
    q = qs[0] if qs else {}
    bars = []
    for i, t in enumerate(res.get("timestamp") or []):
        def val(k):
            a = q.get(k) or []
            return num(a[i]) if i < len(a) else None
        c = val("close")
        if c is None or not t or int(t) > now.timestamp() + 300:
            continue
        bars.append({"t": int(t), "o": val("open") or c, "h": max(val("high") or c, c),
                     "l": min(val("low") or c, c), "c": c})
    bars.sort(key=lambda b: b["t"])
    if not bars:
        raise ValueError("brak świec")
    p = num(meta.get("regularMarketPrice"))
    ts = num(meta.get("regularMarketTime"))
    if not p or not ts or ts > now.timestamp() + 300 or int(ts) < bars[-1]["t"]:
        # Cena z końca świecy; czas zachowuje początek tej świecy.
        p, ts = bars[-1]["c"], bars[-1]["t"]
    return {
        "provider": "Yahoo Finance",
        "detail": f"Yahoo {host} {interval}/{rng}",
        "price": float(p),
        "time": datetime.fromtimestamp(int(ts), tz=timezone.utc),
        "bars": bars,
        "prev_close": num(meta.get("previousClose")) or (num(meta.get("chartPreviousClose")) if rng == "1d" else None),
        "day_high": num(meta.get("regularMarketDayHigh")),
        "day_low": num(meta.get("regularMarketDayLow")),
    }


def _bar_in_session(u, t):
    schedule = getattr(u, "schedule_open", None)
    if schedule is None:
        return True
    return bool(schedule(datetime.fromtimestamp(int(t), tz=timezone.utc)))


def futures_session_date(t):
    """Data sesji CME: sesja zaczyna się o 18:00 ET poprzedniego dnia."""
    from zoneinfo import ZoneInfo
    dt = datetime.fromtimestamp(int(t), tz=timezone.utc) if not isinstance(t, datetime) else t
    ny = dt.astimezone(ZoneInfo("America/New_York"))
    if ny.hour >= 18:
        ny += timedelta(days=1)
    return ny.date()


def cnbc_bars(u, period, now):
    url = f"https://ts-api.cnbc.com/harmony/app/charts/{period}.json?symbol=%40ND.1"
    data = json.loads(u.http_get(url, timeout=10))
    out = {}
    for b in (data.get("barData") or {}).get("priceBars") or []:
        try:
            c = num(b.get("close"))
            t = int(int(b["tradeTimeinMills"]) / 1000)
        except (KeyError, TypeError, ValueError):
            continue
        if not c or t <= 0 or t > now.timestamp() + 300:
            continue
        # CNBC dopisuje po zamknięciu CME płaskie świece; to nie jest handel kontraktami.
        if not _bar_in_session(u, t):
            continue
        out[t] = {"t": t, "o": num(b.get("open")) or c,
                  "h": max(num(b.get("high")) or c, c),
                  "l": min(num(b.get("low")) or c, c), "c": c}
    if not out:
        raise ValueError("CNBC nie zwróciło świec")
    return [out[k] for k in sorted(out)]


def cnbc_quote(u, now):
    import health_check
    q = health_check.cnbc_quote("NQ=F")
    if not q:
        raise ValueError("brak notowania CNBC")
    t = health_check.parse(q.get("time"))
    if not t or t > now + timedelta(minutes=5):
        raise ValueError("niepoprawny czas CNBC")
    if hasattr(u, "schedule_open") and not u.schedule_open(t):
        raise ValueError("notowanie CNBC spoza sesji CME")
    return {"provider": "CNBC", "detail": "CNBC @ND.1", "price": float(q["price"]),
            "time": t, "bars": [], "prev_close": q.get("previous_close"),
            "day_high": None, "day_low": None}


def fresh(u, c, now):
    if not c or not num(c.get("price")):
        return False
    t = c.get("time")
    if not isinstance(t, datetime) or (t - now).total_seconds() > 300:
        return False
    if u.schedule_open(now):
        if u.futures_price_stale(now, t):
            return False
        # Po ponownym otwarciu tolerancja istniejącej funkcji pozostaje zachowana.
        return True
    return (now - t).total_seconds() < 5 * 86400


def find_futures(u, market, now):
    attempts = []
    jobs = {
        "Yahoo 5m/2d": lambda: yahoo_alt(u, "query1", "5m", "2d", now),
        "Yahoo 15m/1d query2": lambda: yahoo_alt(u, "query2", "15m", "1d", now),
        "CNBC 1m": lambda: _cnbc_chart(u, "1D", now),
        "CNBC notowanie": lambda: cnbc_quote(u, now),
    }
    results = {}
    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        futures = {name: ex.submit(fn) for name, fn in jobs.items()}
        for name, f in futures.items():
            try:
                c = f.result()
                results[name] = c
                ref = num(market.get("price"))
                if ref and abs(c["price"] / ref - 1) > 0.05:
                    attempts.append(f"{name}: cena niezgodna ze skalą")
                    results.pop(name)
                elif fresh(u, c, now):
                    attempts.append(f"{name}: aktualne")
                else:
                    attempts.append(f"{name}: nieaktualne ({c['time'].astimezone(u.WARSAW):%d.%m %H:%M})")
            except Exception as e:
                attempts.append(f"{name}: błąd {type(e).__name__}")

    usable = [(name, c) for name, c in results.items() if fresh(u, c, now)]
    original_time = market.get("last_trade_time")
    if not u.schedule_open(now) and original_time:
        usable = [(n, c) for n, c in usable if c["time"] >= original_time]
    if not usable:
        secondary, extra = secondary_futures(u, market, now)
        return secondary, attempts + extra

    # Najnowsze prawidłowe notowanie; przy tym samym czasie pierwszeństwo ma Yahoo.
    def score(item):
        _, c = item
        bars = c.get("bars") or []
        return (c["time"].timestamp(), c.get("provider") == "Yahoo Finance", bool(bars))

    _, chosen = max(usable, key=score)
    chosen = dict(chosen)
    if not valid_range(chosen.get("day_high"), chosen.get("day_low"), chosen.get("price")):
        for c in sorted(results.values(), key=lambda x: x["time"].timestamp(), reverse=True):
            if same_day(u, c.get("time"), chosen.get("time")) and valid_range(c.get("day_high"), c.get("day_low"), chosen.get("price")):
                chosen["day_high"], chosen["day_low"] = c["day_high"], c["day_low"]
                chosen["range_provider"] = c["provider"]
                break
    if chosen["provider"] == "CNBC":
        q = results.get("CNBC notowanie")
        chart = results.get("CNBC 1m")
        if chart:
            chosen["bars"] = chart["bars"]
        if q:
            chosen["prev_close"] = chosen.get("prev_close") or q.get("prev_close")
            if fresh(u, q, now) and q["time"] > chosen["time"]:
                chosen["price"], chosen["time"] = q["price"], q["time"]

    if len(chosen.get("bars") or []) < 60 or (
        frame_from_bars(chosen.get("bars") or []) is not None
        and len(frame_from_bars(chosen["bars"])) < 60
    ):
        if chosen["provider"] == "CNBC":
            try:
                older = cnbc_bars(u, "5D", now)
                merged = {b["t"]: b for b in older}
                # Dane minutowe są dokładniejsze; zastąp nimi pierwszy okres minutowy.
                if chosen["bars"]:
                    first = chosen["bars"][0]["t"]
                    merged = {k: v for k, v in merged.items() if k < first}
                merged.update({b["t"]: b for b in chosen["bars"]})
                chosen["bars"] = [merged[k] for k in sorted(merged)]
            except Exception as e:
                attempts.append(f"CNBC 5D: błąd {type(e).__name__}")
    return chosen, attempts


def _cnbc_chart(u, period, now):
    bars = cnbc_bars(u, period, now)
    last = bars[-1]
    if hasattr(u, "schedule_open") and not u.schedule_open(now):
        day = futures_session_date(last["t"])
        today = [b for b in bars if futures_session_date(b["t"]) == day]
    else:
        day = datetime.fromtimestamp(last["t"], tz=u.WARSAW).date()
        today = [b for b in bars if datetime.fromtimestamp(b["t"], tz=u.WARSAW).date() == day]
    return {
        "provider": "CNBC", "detail": f"CNBC @ND.1 {period}",
        "price": last["c"], "time": datetime.fromtimestamp(last["t"], tz=timezone.utc),
        "bars": bars, "prev_close": None,
        "day_high": max(b["h"] for b in today),
        "day_low": min(b["l"] for b in today),
    }


def ndx_close(u, ndx, now):
    """Ostatnie zamknięcie sesji kasowej ^NDX; czas to rzeczywista godzina zamknięcia."""
    candidates = [ndx] if isinstance(ndx, dict) else []
    for attempt in range(2):
        if attempt == 1:
            try:
                candidates.append(u.fetch_chart("^NDX", "5m", "5d"))
            except Exception:
                return None
        for c in candidates[attempt:attempt + 1]:
            got = _ndx_close_from(u, c, now)
            if got:
                return got
    return None


def _ndx_close_from(u, c, now):
    if not isinstance(c, dict):
        return None
    bars = c.get("bars") or []
    regular = []
    for b in bars:
        try:
            ny = datetime.fromtimestamp(int(b["t"]), tz=timezone.utc).astimezone(u.NEW_YORK)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        day = ny.date().isoformat()
        if ny.weekday() >= 5 or day in u.US_CASH_HOLIDAYS:
            continue
        close_h = 13 if day in u.US_CASH_EARLY_CLOSE else 16
        end = ny.replace(hour=close_h, minute=0, second=0, microsecond=0)
        start = ny.replace(hour=9, minute=30, second=0, microsecond=0)
        if start <= ny <= end and end <= now:
            regular.append((end, b))
    if not regular:
        return None
    end = regular[-1][0]
    session = [b for e, b in regular if e == end]
    last = session[-1]
    price = float(last["c"])
    # Oficjalne zamknięcie z metadanych, jeśli dotyczy tej samej sesji.
    mt = num(c.get("time"))
    mp = num(c.get("price"))
    if mt and mp:
        md = datetime.fromtimestamp(int(mt), tz=timezone.utc).astimezone(u.NEW_YORK)
        if md.date() == end.date() and abs(mp / price - 1) < 0.005:
            price = float(mp)
    if (now - end).total_seconds() < -60:
        return None
    # Nie pokazuj bardzo starego zamknięcia jako danych zastępczych.
    if (now - end) > timedelta(days=5):
        return None
    prev = num(c.get("prev_close"))
    if mt:
        md = datetime.fromtimestamp(int(mt), tz=timezone.utc).astimezone(u.NEW_YORK)
        if md.date() != end.date():
            # Metadane mogą już dotyczyć nowej sesji.
            prev = None
    import reference_close
    if reference_close.enabled():
        # Wyświetlane jest zamknięcie ostatniej sesji i zmiana tej właśnie sesji.
        d = reference_close.previous_cash_day(u, end.date())
        ref = reference_close.resolve(u, "^NDX", d)
        prev = ref["value"] if ref else None
    return {
        "price": price,
        "time": end.astimezone(timezone.utc),
        "prev_close": prev,
        "bars": bars,
        "day_high": max([float(b["h"]) for b in session] + ([num(c.get("day_high"))] if num(c.get("day_high")) and mt
                         and datetime.fromtimestamp(int(mt), tz=timezone.utc).astimezone(u.NEW_YORK).date() == end.date() else [])),
        "day_low": min([float(b["l"]) for b in session] + ([num(c.get("day_low"))] if num(c.get("day_low")) and mt
                        and datetime.fromtimestamp(int(mt), tz=timezone.utc).astimezone(u.NEW_YORK).date() == end.date() else [])),
    }


def close_label(t, now, warsaw):
    local = t.astimezone(warsaw)
    if local.date() == now.astimezone(warsaw).date():
        return "zamknięcie " + local.strftime("%H:%M")
    return "zamknięcie " + local.strftime("%d.%m %H:%M")


def use_candidate(u, market, now, out, chosen):
    bars = chosen.get("bars") or []
    f = frame_from_bars(bars)
    old = market.get("m15")
    if f is not None and len(f) >= 60:
        market["m15"] = f
    elif f is not None:
        # Nie łącz świec z różnych dostawców w jeden trend bez potrzeby.
        if old is not None and len(old) >= 60:
            market["m15"] = f if last_frame_time(old) is None or (last_frame_time(f) or now) >= last_frame_time(old) else old
        else:
            market["m15"] = f
    elif old is not None:
        market["m15"] = old
    price = float(chosen["price"])
    market.update({
        "symbol": "NQ=F", "price": price, "last_trade_time": chosen["time"],
        "day_high": chosen.get("day_high"), "day_low": chosen.get("day_low"),
        "data_stale": u.futures_price_stale(now, chosen["time"]),
        "price_provider": chosen["provider"],
    })
    if chosen.get("prev_close"):
        market["prev_close"] = float(chosen["prev_close"])
        market["change_pct"] = (price / float(chosen["prev_close"]) - 1.0) * 100.0
        market["change_reference"] = u.NQ_CHANGE_REF
    elif market.get("change_reference") != u.NQ_SESSION_CHANGE_REF or not market.get("prev_close"):
        cash = u.nq_cash_close_ref(market.get("m15"), now)
        if cash:
            market["prev_close"] = float(cash)
    if market.get("prev_close"):
        market["change_pct"] = (price / float(market["prev_close"]) - 1.0) * 100.0
    if bars:
        out["futures_1m"] = bars if "1D" in chosen.get("detail", "") or " 1m" in chosen.get("detail", "") else []

def sanitize_closed_market(u, market, now):
    """Usuwa z wykresu i czasu ostatniego notowania ślady dodane po zamknięciu CME."""
    if not market or market.get("index_close_fallback") or market.get("symbol") == "^NDX":
        return market
    last = market.get("last_trade_time")
    frame = market.get("m15")
    if frame is not None and len(frame):
        try:
            mask = []
            for idx in frame.index:
                dt = idx.to_pydatetime()
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                mask.append(bool(u.schedule_open(dt)))
            if not all(mask) and any(mask):
                frame = frame.loc[mask].copy()
                market["m15"] = frame
                market["_closed_bars_removed"] = True
                market["day_high"] = market["day_low"] = None
                market.pop("day_range_provider", None)
                market.pop("day_range_times", None)
        except Exception as e:
            u.log("Nie udało się oczyścić świec NQ=F:", repr(e))
    if isinstance(last, datetime) and not u.schedule_open(last):
        bars = []
        try:
            import analysis_concrete
            bars = [b for b in analysis_concrete.frame_bars(market.get("m15"))
                    if _bar_in_session(u, b["t"]) and b["t"] <= last.timestamp()]
        except Exception:
            bars = []
        if bars:
            b = bars[-1]
            market["last_trade_time"] = datetime.fromtimestamp(b["t"], tz=timezone.utc)
            market["price"] = float(b["c"])
            market["day_high"] = market["day_low"] = None
            market.pop("day_range_provider", None)
            market.pop("day_range_times", None)
            u.log("NQ=F: pominięto czas spoza sesji CME", last.isoformat())
    return market


def _apply_fallback(u, market, now, out, ndx, qqq):
    problem = feed_problem(u, market, now)
    last = market.get("last_trade_time")
    # W przerwie CME również można zastąpić starszą cenę nowszą ceną kontraktu z innego źródła.
    closed_old = (not u.schedule_open(now) and isinstance(last, datetime)
                  and (now - last).total_seconds() > 25 * 60)
    if not problem and not closed_old:
        market["price_provider"] = "Yahoo Finance"
        return market

    reason = problem or "podstawowe notowanie NQ=F jest starsze"
    chosen, attempts = find_futures(u, market, now)
    diag = {"problem": reason, "attempts": attempts, "resolved_by": None}
    market["futures_feed"] = diag
    u.log("Kontrola kanału NQ=F:", reason, "|", "; ".join(attempts))

    if chosen:
        use_candidate(u, market, now, out, chosen)
        diag["resolved_by"] = chosen["detail"]
        return market

    if problem and u.us_session_phase(now) != "regular":
        close = ndx_close(u, ndx, now)
        if close:
            t = close["time"]
            label = close_label(t, now, u.WARSAW)
            prev = close.get("prev_close")
            change = (close["price"] / prev - 1.0) * 100.0 if prev else None
            market.update({
                "symbol": "^NDX",
                "price": close["price"],
                "prev_close": float(prev) if prev else 0.0,
                "change_pct": float(change) if change is not None else 0.0,
                "change_reference": "zmiana ostatniej sesji ^NDX",
                "last_trade_time": t,
                "day_high": close["day_high"],
                "day_low": close["day_low"],
                "data_stale": False,
                "index_close_fallback": True,
                "index_close_label": label,
                "price_provider": "Yahoo Finance",
                "label": f"US100 (^NDX · {label} · nie XTB)",
            })
            market.pop("change_from", None)
            try:
                n15 = u.fetch_chart("^NDX", "15m", "5d")
                if n15.get("frame") is not None and len(n15["frame"]) > 0:
                    market["m15"] = n15["frame"]
                    out["index_15m"] = n15
                else:
                    market["m15"] = frame_from_bars(close["bars"])
            except Exception:
                market["m15"] = frame_from_bars(close["bars"])
            diag["resolved_by"] = "^NDX " + label
            return market
    return market


def initial_fallback(u, now):
    """Całkowita awaria Yahoo NQ=F: zbuduj dane od zera z CNBC albo z ^NDX."""
    empty = {"m15": None, "price": None, "prev_close": 0.0, "change_pct": 0.0,
             "last_trade_time": None, "market_open": bool(u.schedule_open(now)),
             "data_stale": True, "day_high": None, "day_low": None, "symbol": "NQ=F"}
    try:
        chosen, attempts = find_futures(u, empty, now)
        diag = {"problem": "Yahoo nie zwróciło danych NQ=F", "attempts": attempts, "resolved_by": None}
        if chosen:
            f = frame_from_bars(chosen.get("bars") or [])
            if f is not None and len(f) >= 2:
                price = float(chosen["price"])
                prev = num(chosen.get("prev_close"))
                ref = u.NQ_CHANGE_REF
                if not prev:
                    prev = u.nq_cash_close_ref(f, now)
                    ref = u.NQ_SESSION_CHANGE_REF
                if not prev:
                    prev = float(f["Close"].iloc[0])
                    ref = "vs wcześniejsze notowanie NQ=F"
                diag["resolved_by"] = chosen["detail"]
                empty.update({
                    "m15": f, "price": price, "prev_close": float(prev),
                    "change_pct": (price / float(prev) - 1) * 100,
                    "change_reference": ref, "last_trade_time": chosen["time"],
                    "data_stale": u.futures_price_stale(now, chosen["time"]),
                    "day_high": chosen.get("day_high"), "day_low": chosen.get("day_low"),
                    "price_provider": chosen["provider"], "futures_feed": diag,
                    "_initial_fallback": True,
                    "_initial_futures_1m": chosen.get("bars") or [] if chosen["provider"] == "CNBC" else [],
                })
                return empty

        phase = u.us_session_phase(now)
        ndx = u.fetch_chart("^NDX", "1m", "1d")
        n15 = u.fetch_chart("^NDX", "15m", "5d")
        if phase == "regular" and ndx.get("price") and n15.get("frame") is not None and len(n15["frame"]) >= 2:
            price = float(ndx["price"])
            prev = num(ndx.get("prev_close")) or price
            diag["resolved_by"] = "^NDX"
            empty.update({
                "m15": n15["frame"], "symbol": "^NDX", "price": price, "prev_close": prev,
                "change_pct": (price / prev - 1) * 100,
                "last_trade_time": datetime.fromtimestamp(int(ndx.get("last_bar_time") or ndx["time"]), tz=timezone.utc),
                "change_reference": u.NDX_CHANGE_REF,
                "day_high": ndx.get("day_high"), "day_low": ndx.get("day_low"),
                "futures_feed": diag, "_initial_fallback": True,
            })
            return empty
        close = ndx_close(u, ndx, now)
        if close and n15.get("frame") is not None and len(n15["frame"]) >= 2:
            prev = num(close.get("prev_close"))
            label = close_label(close["time"], now, u.WARSAW)
            diag["resolved_by"] = "^NDX " + label
            empty.update({
                "m15": n15["frame"], "symbol": "^NDX", "price": close["price"],
                "prev_close": float(prev) if prev else 0.0,
                "change_pct": (price_change(close["price"], prev)),
                "change_reference": "zmiana ostatniej sesji ^NDX",
                "last_trade_time": close["time"], "data_stale": False,
                "day_high": close["day_high"], "day_low": close["day_low"],
                "index_close_fallback": True, "index_close_label": label,
                "price_provider": "Yahoo Finance", "futures_feed": diag,
                "_initial_fallback": True,
            })
            return empty
    except Exception as e:
        u.log("Pełny zapas danych rynkowych niedostępny:", repr(e))
    return None


def price_change(price, prev):
    return (price / prev - 1) * 100 if prev else 0.0


def finish_index_close(u, market, now, out, choice, qqq):
    import analysis_concrete
    label = market["index_close_label"]
    market["symbol"] = "^NDX"
    market["label"] = f"US100 (^NDX · {label} · nie XTB)"
    market["market_open"] = u.schedule_open(now)
    market["data_stale"] = False
    market.pop("change_from", None)
    q = u.qqq_live_change(qqq, now)
    note = (f"Brak aktualnych danych kontraktów NQ=F. Wyświetlana jest cena ^NDX: {label}. "
            "Cena może różnić się od XTB.")
    if q:
        phase = {"pre": "przed sesją", "post": "po sesji"}.get(choice.get("phase"), "")
        note += f" QQQ na żywo{' ' + phase if phase else ''}: {u.pl_pct(float(q['change_pct']))} ({q['time_pl']})."
    market["note"] = note
    market["price_delay_note"] = label

    bars = []
    idx = out.get("index_15m")
    for c in (idx, out.get("ndx")):
        if isinstance(c, dict):
            bars = c.get("bars") or []
            if bars:
                break
    if not bars:
        bars = analysis_concrete.frame_bars(market.get("m15"))
    end = market["last_trade_time"]
    session_day = end.astimezone(u.NEW_YORK).date()
    selected = []
    for b in bars:
        d = datetime.fromtimestamp(int(b["t"]), tz=timezone.utc)
        ny = d.astimezone(u.NEW_YORK)
        if ny.date() == session_day and (ny.hour, ny.minute) >= (9, 30) and d <= end:
            selected.append(b)
    out["index_close_bars"] = selected

    if out.get("trend_obj") is not None and choice.get("trend") == "QQQ":
        out["source"] = "QQQ"
    else:
        tr = u.compute_trend(market["m15"], market["change_pct"], market["price"])
        tr.update({"source": "^NDX", "basis": f"Trend: ^NDX ({label}) · 15m",
                   "source_time_pl": end.astimezone(u.WARSAW).strftime("%H:%M")})
        out["trend_obj"] = tr
        out["source"] = "^NDX"
        out["trend_chart_15"] = {"bars": analysis_concrete.frame_bars(market["m15"]), "frame": market["m15"]}
        out["move_bars"] = None

def secondary_futures(u, market, now):
    """Dodatkowe notowania używane tylko wtedy, gdy główne źródła zapasowe zawiodą."""
    import csv
    import io

    def v7():
        data = json.loads(u.http_get("https://query2.finance.yahoo.com/v7/finance/quote?symbols=NQ%3DF", timeout=6))
        for q in data.get("quoteResponse", {}).get("result") or []:
            if q.get("symbol") == "NQ=F" and num(q.get("regularMarketPrice")) and num(q.get("regularMarketTime")):
                return {"provider": "Yahoo Finance", "detail": "Yahoo v7 quote",
                        "price": float(q["regularMarketPrice"]),
                        "time": datetime.fromtimestamp(int(q["regularMarketTime"]), tz=timezone.utc),
                        "bars": [], "prev_close": num(q.get("regularMarketPreviousClose")),
                        "day_high": num(q.get("regularMarketDayHigh")),
                        "day_low": num(q.get("regularMarketDayLow"))}
        raise ValueError("brak Yahoo v7")

    def spark():
        data = json.loads(u.http_get("https://query1.finance.yahoo.com/v7/finance/spark?symbols=NQ%3DF&range=1d&interval=5m", timeout=6))
        res = data["spark"]["result"][0]
        if res.get("symbol") != "NQ=F":
            raise ValueError("inny instrument")
        r = res["response"][0]
        meta = r.get("meta") or {}
        qs = (r.get("indicators") or {}).get("quote") or [{}]
        q = qs[0] or {}
        bars = []
        for i, t in enumerate(r.get("timestamp") or []):
            def val(k):
                arr = q.get(k) or []
                return num(arr[i]) if i < len(arr) else None
            c = val("close")
            if c and t and int(t) <= now.timestamp() + 300:
                bars.append({"t": int(t), "o": val("open") or c, "h": max(val("high") or c, c),
                             "l": min(val("low") or c, c), "c": c})
        bars.sort(key=lambda b: b["t"])
        p, ts = num(meta.get("regularMarketPrice")), num(meta.get("regularMarketTime"))
        if not p or not ts:
            raise ValueError("brak Yahoo spark")
        candidates = [(int(ts), p)]
        if bars and u.futures_price_stale(now, datetime.fromtimestamp(int(ts), tz=timezone.utc)):
            candidates.append((bars[-1]["t"], bars[-1]["c"]))
        ts, p = max(candidates)
        return {"provider": "Yahoo Finance", "detail": "Yahoo v7 spark",
                "price": float(p), "time": datetime.fromtimestamp(int(ts), tz=timezone.utc),
                "bars": bars, "prev_close": num(meta.get("previousClose")),
                "day_high": num(meta.get("regularMarketDayHigh")),
                "day_low": num(meta.get("regularMarketDayLow"))}

    def stooq():
        raw = u.http_get("https://stooq.pl/q/l/?s=nq.f&f=sd2t2ohlcv&h&e=csv", timeout=6).decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(raw)))
        if len(rows) < 2 or len(rows[1]) < 7:
            raise ValueError("brak Stooq")
        row = rows[1]
        if row[0].upper().replace(".F", "") not in ("NQ", "NQ.F"):
            raise ValueError("inny instrument Stooq")
        # Notowania Stooq w polskim serwisie są zapisywane w czasie Europe/Warsaw.
        t = datetime.strptime(row[1] + " " + row[2], "%Y-%m-%d %H:%M:%S").replace(tzinfo=u.WARSAW)
        price = num(row[6])
        if not price:
            raise ValueError("brak ceny Stooq")
        return {"provider": "Stooq", "detail": "Stooq nq.f", "price": price,
                "time": t.astimezone(timezone.utc), "bars": [], "prev_close": None,
                "day_high": num(row[4]), "day_low": num(row[5])}

    out, attempts = [], []
    jobs = {"Yahoo v7 quote": v7, "Yahoo v7 spark": spark, "Stooq nq.f": stooq}
    with ThreadPoolExecutor(max_workers=3) as ex:
        fs = {name: ex.submit(fn) for name, fn in jobs.items()}
        for name, f in fs.items():
            try:
                c = f.result()
                ref = num(market.get("price"))
                if ref and abs(c["price"] / ref - 1) > 0.05:
                    attempts.append(name + ": cena niezgodna ze skalą")
                elif not fresh(u, c, now):
                    attempts.append(name + ": nieaktualne")
                elif not u.schedule_open(now) and market.get("last_trade_time") and c["time"] < market["last_trade_time"]:
                    attempts.append(name + ": starsze od zapisanego")
                else:
                    attempts.append(name + ": aktualne")
                    out.append(c)
            except Exception as e:
                attempts.append(f"{name}: błąd {type(e).__name__}")
    if not out:
        return None, attempts
    return max(out, key=lambda c: (bool(c.get("bars")), c["time"])), attempts



def valid_range(high, low, price):
    high, low, price = num(high), num(low), num(price)
    if not high or not low or not price or high < low:
        return False
    return abs(high / price - 1) <= 0.10 and abs(low / price - 1) <= 0.10


def same_day(u, a, b):
    return isinstance(a, datetime) and isinstance(b, datetime) and a.astimezone(u.WARSAW).date() == b.astimezone(u.WARSAW).date()


def frame_day_range(u, frame, when, cme=False):
    bars = []
    if frame is None or not isinstance(when, datetime):
        return None
    try:
        import analysis_concrete
        day = when.astimezone(u.WARSAW).date()
        for b in analysis_concrete.frame_bars(frame):
            same = (futures_session_date(b["t"]) == futures_session_date(when) and _bar_in_session(u, b["t"])
                    if cme else datetime.fromtimestamp(b["t"], tz=u.WARSAW).date() == day)
            if same:
                bars.append(b)
    except Exception:
        return None
    if not bars:
        return None
    return {
        "bars": bars,
        "day_high": max(b["h"] for b in bars),
        "day_low": min(b["l"] for b in bars),
    }


def fill_futures_range(u, market, now, alternatives=None):
    if market.get("symbol") == "^NDX" or market.get("index_close_fallback"):
        return market
    price = num(market.get("price"))
    if not price:
        return market
    when = market.get("last_trade_time")
    provider = market.get("price_provider") or "Yahoo Finance"
    if hasattr(u, "schedule_open") and not u.schedule_open(now):
        derived = frame_day_range(u, market.get("m15"), when, cme=True)
        if derived and valid_range(derived["day_high"], derived["day_low"], price):
            bars = derived["bars"]
            high = max(float(derived["day_high"]), price)
            low = min(float(derived["day_low"]), price)
            # Dostawca może podawać szerszy, oficjalny zakres tej samej sesji.
            if (market.get("day_range_source_session") != "closed" and market.get("day_high")
                    and market.get("day_low") and valid_range(market["day_high"], market["day_low"], price)):
                hi, lo = float(market["day_high"]), float(market["day_low"])
                if hi >= high and lo <= low and hi / max(high, 1) < 1.03 and lo / max(low, 1) > 0.97:
                    high, low = hi, lo
            times = {}
            for key, value, source_key in (("day_high", high, "h"), ("day_low", low, "l")):
                for b in bars:
                    if abs(float(b[source_key]) - value) <= max(0.5, value * 0.00002):
                        dt = datetime.fromtimestamp(b["t"], tz=u.WARSAW)
                        local = now.astimezone(u.WARSAW)
                        times[key] = dt.strftime("%H:%M" if dt.date() == local.date() else "%d.%m %H:%M")
                        break
            market.update(day_high=high, day_low=low,
                          day_range_provider=market.get("day_range_provider") or provider,
                          day_range_times=times,
                          day_range_session=futures_session_date(when).isoformat())
            return market
    candidates = []
    if valid_range(market.get("day_high"), market.get("day_low"), price):
        candidates.append((market.get("day_high"), market.get("day_low"),
                           market.get("day_range_provider") or provider, None))
    for c in alternatives or []:
        if c and same_day(u, c.get("time"), when) and valid_range(c.get("day_high"), c.get("day_low"), price):
            candidates.append((c["day_high"], c["day_low"], c.get("provider") or "CNBC", c.get("bars")))
    if not candidates:
        derived = frame_day_range(u, market.get("m15"), when)
        if derived and valid_range(derived["day_high"], derived["day_low"], price):
            candidates.append((derived["day_high"], derived["day_low"], provider, derived["bars"]))
    if not candidates:
        return market
    high, low, source, bars = candidates[0]
    high, low = float(high), float(low)
    high, low = max(high, price), min(low, price)
    market["day_high"], market["day_low"] = high, low
    market["day_range_provider"] = source
    if not bars:
        frame = frame_day_range(u, market.get("m15"), when)
        bars = frame["bars"] if frame else []
    times = {}
    for key, value, source_key in (("day_high", high, "h"), ("day_low", low, "l")):
        for b in bars or []:
            if same_day(u, datetime.fromtimestamp(b["t"], tz=u.WARSAW), when) and abs(float(b[source_key]) - value) <= max(0.5, value * 0.00002):
                times[key] = datetime.fromtimestamp(b["t"], tz=u.WARSAW).strftime("%H:%M")
                break
    market["day_range_times"] = times
    return market


def apply_closed_quote_range(u, market, now, quote_range):
    """Use CNBC's complete range for the same completed CME session."""
    import analysis_concrete
    price = num(market.get("price"))
    hi, lo = num(quote_range.get("high")), num(quote_range.get("low"))
    if not valid_range(hi, lo, price):
        return market
    hi, lo = max(hi, price), min(lo, price)
    times = {}
    when = market.get("last_trade_time")
    fine = []
    try:
        fine = cnbc_bars(u, "1D", now)
    except Exception:
        pass
    for collection in (fine, analysis_concrete.frame_bars(market.get("m15"))):
        for key, value, source_key in (("day_high", hi, "h"), ("day_low", lo, "l")):
            if key in times or not isinstance(when, datetime):
                continue
            for b in collection:
                if (_bar_in_session(u, b["t"]) and futures_session_date(b["t"]) == futures_session_date(when)
                        and abs(float(b[source_key]) - value) <= max(0.5, value * 0.00002)):
                    dt = datetime.fromtimestamp(b["t"], tz=u.WARSAW)
                    times[key] = dt.strftime("%H:%M" if dt.date() == now.astimezone(u.WARSAW).date() else "%d.%m %H:%M")
                    break
    market.update(day_high=hi, day_low=lo, day_range_provider="CNBC", day_range_times=times)
    if isinstance(when, datetime):
        market["day_range_session"] = futures_session_date(when).isoformat()
    return market


def _cnbc_candidates(u, market, now):
    jobs = {
        "CNBC 1m": lambda: _cnbc_chart(u, "1D", now),
        "CNBC notowanie": lambda: cnbc_quote(u, now),
    }
    results = {}
    with ThreadPoolExecutor(max_workers=2) as ex:
        fs = {name: ex.submit(fn) for name, fn in jobs.items()}
        for name, f in fs.items():
            try:
                c = f.result()
                ref = num(market.get("price"))
                if ref and abs(c["price"] / ref - 1) > 0.05:
                    u.log("Porównanie źródeł:", name, "cena niezgodna ze skalą")
                    continue
                results[name] = c
            except Exception as e:
                u.log("Porównanie źródeł:", name, "błąd", type(e).__name__)
    chart = results.get("CNBC 1m")
    quote = results.get("CNBC notowanie")
    valid = [c for c in (chart, quote) if c and fresh(u, c, now)]
    if not valid:
        return None, results
    chosen = dict(max(valid, key=lambda c: (c["time"].timestamp(), bool(c.get("bars")))))
    if chart:
        chosen["bars"] = chart["bars"]
        # Wskaż, że dostępne są świece minutowe.
        chosen["detail"] = chart["detail"]
        chosen["day_high"] = chart.get("day_high")
        chosen["day_low"] = chart.get("day_low")
    if quote:
        chosen["prev_close"] = chosen.get("prev_close") or quote.get("prev_close")
    return chosen, results


def apply(u, market, now, out, ndx, qqq):
    problem = feed_problem(u, market, now)
    last = market.get("last_trade_time")
    closed_old = (not u.schedule_open(now) and isinstance(last, datetime)
                  and (now - last).total_seconds() > 25 * 60)
    original = {
        "provider": "Yahoo Finance",
        "time": last,
        "day_high": market.get("day_high"),
        "day_low": market.get("day_low"),
        "bars": [],
    }

    if problem or closed_old:
        _apply_fallback(u, market, now, out, ndx, qqq)
        if market.get("index_close_fallback"):
            return market
        alternatives = [original]
        if not valid_range(market.get("day_high"), market.get("day_low"), market.get("price")) and not valid_range(
                original["day_high"], original["day_low"], market.get("price")):
            _, results = _cnbc_candidates(u, market, now)
            alternatives.append(results.get("CNBC 1m"))
        return fill_futures_range(u, market, now, alternatives)

    market["price_provider"] = "Yahoo Finance"
    cnbc, results = _cnbc_candidates(u, market, now)
    selection = {
        "Yahoo Finance": last.astimezone(u.WARSAW).isoformat(timespec="seconds") if isinstance(last, datetime) else None,
        "CNBC": cnbc["time"].astimezone(u.WARSAW).isoformat(timespec="seconds") if cnbc else None,
        "selected": "Yahoo Finance",
    }
    if cnbc and (not isinstance(last, datetime) or cnbc["time"] > last):
        f = frame_from_bars(cnbc.get("bars") or [])
        if f is not None and len(f) < 60:
            try:
                older = cnbc_bars(u, "5D", now)
                first = cnbc["bars"][0]["t"]
                merged = {b["t"]: b for b in older if b["t"] < first}
                merged.update({b["t"]: b for b in cnbc["bars"]})
                cnbc["bars"] = [merged[k] for k in sorted(merged)]
            except Exception as e:
                u.log("CNBC 5D niedostępne:", type(e).__name__)
        use_candidate(u, market, now, out, cnbc)
        market["_futures_source_changed"] = True
        selection["selected"] = "CNBC"
    market["futures_selection"] = selection
    u.log("Wybór najnowszego notowania NQ=F:", selection)
    return fill_futures_range(u, market, now, [results.get("CNBC 1m"), original])


_use_candidate_base = use_candidate

def use_candidate(u, market, now, out, chosen):
    market.pop("day_range_provider", None)
    import reference_close
    if reference_close.enabled():
        chosen = dict(chosen)
        value = reference_close.futures_value(u, now)
        if value:
            chosen["prev_close"] = value
        else:
            cash = u.nq_cash_close_ref(market.get("m15"), now)
            if not cash:
                cash = u.nq_cash_close_ref(frame_from_bars(chosen.get("bars") or []), now)
            chosen["prev_close"] = cash
            market["prev_close"] = cash
            market["change_reference"] = u.NQ_SESSION_CHANGE_REF if cash else "vs wcześniejsze notowanie NQ=F"
    _use_candidate_base(u, market, now, out, chosen)
    if reference_close.enabled() and not reference_close.futures_value(u, now):
        cash = u.nq_cash_close_ref(market.get("m15"), now)
        if cash:
            market["prev_close"] = cash
            market["change_pct"] = (float(market["price"]) / cash - 1.0) * 100.0
            market["change_reference"] = u.NQ_SESSION_CHANGE_REF
    market["day_range_provider"] = chosen.get("range_provider") or chosen.get("provider") or "Yahoo Finance"
