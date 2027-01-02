"""Konkretna analiza AI dla US100 Market Radar.

Liczy w kodzie fakty rynkowe (cena, zmiana, szczyt/dołek dnia z godzinami, ruch 30/60 min,
najbliższe wsparcie i opór, EMA, RSI, etykiety trendu i strzałki „teraz”, najnowsze ważne
wiadomości, najbliższe wydarzenie makro) i na ich podstawie:
- buduje prompt dla Gemini (2-3 krótkie zdania, bez ogólników, z informacją co się zmieniło),
- sprawdza odpowiedź (musi zawierać poziom z danych i nie może przeczyć etykiecie trendu),
- buduje konkretną analizę zapasową, gdy Gemini zawiedzie.
Wszystkie poziomy są w skali wyświetlanej ceny (nie XTB).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

import news_filter

ANALYSIS_VERSION = 8
WARSAW = None
pl_number = None
pl_pct = None


def init(warsaw, number_fn, pct_fn):
    global WARSAW, pl_number, pl_pct
    WARSAW, pl_number, pl_pct = warsaw, number_fn, pct_fn


def _w(ts) -> datetime:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone(WARSAW)


def _hhmm(ts) -> str:
    return _w(ts).strftime("%H:%M")


def frame_bars(frame) -> list:
    out = []
    if frame is None:
        return out
    try:
        for idx, row in frame.iterrows():
            try:
                t = int(idx.timestamp())
                c = float(row["Close"])
                if c != c:
                    continue
                h = float(row["High"]) if row["High"] == row["High"] else c
                l = float(row["Low"]) if row["Low"] == row["Low"] else c
                out.append({"t": t, "o": c, "h": max(h, c), "l": min(l, c), "c": c})
            except Exception:
                continue
    except Exception:
        return []
    return out


def price_at_minutes_ago(bars: list, minutes: int, tolerance_min: int = 12):
    if not bars:
        return None
    last_t = int(bars[-1]["t"])
    target = last_t - minutes * 60
    best = None
    for b in bars:
        if int(b["t"]) <= target:
            best = b
        else:
            break
    if best is None or target - int(best["t"]) > tolerance_min * 60:
        return None
    return float(best["c"]), int(best["t"])


def session_window(bars: list, symbol: str) -> list:
    if not bars:
        return []
    ref = _w(bars[-1]["t"])
    if symbol == "^NDX":
        from zoneinfo import ZoneInfo
        ny = ref.astimezone(ZoneInfo("America/New_York"))
        start = ny.replace(hour=9, minute=30, second=0, microsecond=0)
        if ny < start:
            start -= timedelta(days=1)
    else:
        start = ref.replace(hour=0, minute=0, second=0, microsecond=0)
    s = start.timestamp()
    sel = [b for b in bars if b["t"] >= s]
    return sel or bars[-1:]


def day_extremes(bars: list, symbol: str):
    sel = session_window(bars, symbol)
    if not sel:
        return None
    hi = max(sel, key=lambda b: b["h"])
    lo = min(sel, key=lambda b: b["l"])
    return {"high": float(hi["h"]), "high_time": _hhmm(hi["t"]),
            "low": float(lo["l"]), "low_time": _hhmm(lo["t"])}


def swing_levels(bars15: list, lookback: int = 64, k: int = 2) -> tuple[list, list]:
    b = (bars15 or [])[-lookback:]
    highs, lows = [], []
    for i in range(k, len(b) - k):
        h = b[i]["h"]
        l = b[i]["l"]
        if all(h >= b[j]["h"] for j in range(i - k, i + k + 1)):
            highs.append((float(h), int(b[i]["t"])))
        if all(l <= b[j]["l"] for j in range(i - k, i + k + 1)):
            lows.append((float(l), int(b[i]["t"])))
    return highs, lows


def _item_time(n: dict):
    t = n.get("_published")
    if not isinstance(t, datetime):
        try:
            t = datetime.fromisoformat(n.get("published_at"))
        except Exception:
            return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t


_CORE_MACRO = [
    (100, r"\bcpi\b|consumer price|\bpce\b|personal consumption|non[- ]?farm|\bnfp\b|payrolls?|jobs report|"
          r"fed(eral)? (funds|interest) rate|fomc|fed (rate )?decision|\bfed\b.{0,20}\brate\b"),
    (90, r"\bppi\b|producer price|\bgdp\b|\bpkb\b|retail sales|sprzedaż detaliczna|\bism\b"),
    (80, r"jobless claims|unemployment claims|initial claims|continuing claims|unemployment rate|\bjolts\b|wnioski o zasiłek"),
    (70, r"\bpmi\b"),
    (60, r"\badp\b|consumer confidence|consumer sentiment|university of michigan|\bmichigan\b"),
]

_DIRECT_TOPIC = re.compile(
    r"(\bnvidia\b|\bnvda\b|\bapple\b|\baapl\b|\bmicrosoft\b|\bmsft\b|\balphabet\b|\bgoogle\b|\bamazon\b|\bamzn\b|"
    r"\bmeta\b|\btesla\b|\btsla\b|\bspacex\b|\bopenai\b|\banthropic\b|\bclaude\b|\bgrok\b|\bbroadcom\b|\bamd\b|"
    r"\bmicron\b|\bnetflix\b|\bintel\b|\btsmc\b|\bai\b|artificial intelligence|\bsemiconductors?\b|\bchips?\b|"
    r"\bfed\b|federal reserve|\bfomc\b|\bpowell\b|\bwarsh\b|interest rates?|rate (cuts?|hikes?)|"
    r"\bcpi\b|\bpce\b|\bppi\b|inflation|payrolls?|\bgdp\b|\bpmi\b|\bism\b|retail sales|jobless|treasury yields?|"
    r"tariffs?|export (curbs?|controls?|restrictions?)|chip (bill|law)|trade war|trade deal|"
    r"sztuczn\w* inteligencj|półprzewodnik|cła|inflacj)", re.I)
_GEO_TOPIC = re.compile(
    r"(\btrump\b|\bputin\b|russia|ukraine|\bcuba|cuban|\biran\b|israel|\bgaza\b|taiwan|\bwar\b|military|"
    r"missile|airstrike|houthi|ceasefire|diplomatic|georgia|\bkorea\b|kuba|rosj|ukrain|wojn)", re.I)
_MAJOR_GEO = re.compile(
    r"(invad\w*|invasion|declares? war|nuclear (strike|attack|test|weapon)|"
    r"\b(us|u\.s\.|american|united states|israel\w*)\s+(forces\s+|military\s+)?(launch\w*|starts?|start\w*|begin\w*|begins|strike\w*|struck|attack\w*|bomb\w*|hit\w*)\b|"
    r"sever\w* diplomatic|clos\w* (the )?strait of hormuz|hormuz.{0,20}clos\w*|"
    r"(sign\w*|agree\w*|reach\w*).{0,20}ceasefire|ceasefire (deal|agreement) signed|"
    r"(nasdaq|s&p 500|us stocks|wall street).{0,30}(plung\w*|crash\w*|soar\w*))", re.I)
_ROUTINE = re.compile(
    r"(ahead of|before (the )?fed|await\w*|brace\w*|investors look|eyes? on|what to watch|"
    r"little changed|small moves|muted|follow live|przed publikacją|w oczekiwaniu|"
    r"at (the )?(us |u\.s\. )?(market )?open|(stocks|shares|futures|wall street).{0,30}\bopen(s|ed)?\b|"
    r"\b(ai stocks|tech stocks|stock market today)\b)", re.I)


def macro_priority(n: dict, ma: dict) -> int:
    title = (n.get("title_original") or n.get("title_pl") or ma.get("label_pl") or "").lower()
    if news_filter.is_minor_macro(title):
        return 0
    if news_filter.FOREIGN_ECON.search(title) and not news_filter.US_MARK.search(title):
        return 0
    if ma.get("secondary") or news_filter.HEADLINE_CRUDE.search(title):
        return 20 if int(ma.get("impact") or 0) >= 4 else 0
    if int(ma.get("impact") or n.get("impact") or 0) < 3:
        return 0
    for score, pat in _CORE_MACRO:
        if re.search(pat, title):
            return score
    return 30


def _macro_number(v) -> str:
    v = re.sub(r"\s+", "", str(v or "")).replace(".", ",")
    return re.sub(r"([KMB])$", lambda m: {"K": " tys.", "M": " mln", "B": " mld"}[m.group(1)], v)


def format_macro(ma: dict) -> str:
    label = ma.get("label_pl") or "Odczyt makro USA"
    details = []
    if not news_filter.missing_value(ma.get("forecast")):
        details.append("prognoza " + _macro_number(ma.get("forecast")))
    if not news_filter.missing_value(ma.get("previous")):
        details.append("poprzednio " + _macro_number(ma.get("previous")))
    text = label + ": " + _macro_number(ma.get("actual"))
    if details:
        text += " (" + ", ".join(details) + ")"
    if ma.get("surprise_pl") and not news_filter.missing_value(ma.get("forecast")):
        text += ", " + ma["surprise_pl"]
    if ma.get("secondary"):
        text += ", pośredni wpływ na US100"
    return news_filter.remove_missing_forecast(text)


def _headline_bucket(n: dict) -> int | None:
    title = (n.get("title_original") or n.get("title_pl") or "").strip()
    low = title.lower()
    imp = int(n.get("impact") or 0)
    import news_durable
    if (imp >= 2 and not n.get("_evergreen") and not n.get("synthetic")
            and not n.get("market_contradiction") and not n.get("stale_duplicate_push")
            and (news_durable.diplomatic_withdrawal(title) or news_durable.deescalation_statement(title))):
        return 1 if imp >= 4 else 2
    if imp < 3 or n.get("_evergreen") or n.get("synthetic"):
        return None
    if n.get("market_contradiction") or n.get("stale_duplicate_push"):
        return None
    if news_filter.is_minor_macro(title):
        return None
    ma = n.get("macro_actual")
    if isinstance(ma, dict):
        pr = macro_priority(n, ma)
        if pr <= 20:
            return None
    c = news_filter.classify(title) if title else {"keep": False, "topic": ""}
    topic = c.get("topic") or ""
    if news_filter.HEADLINE_CRUDE.search(low) and news_filter.DATA_PRINT.search(low):
        return None
    if topic == "ropa" and imp < 4:
        return None
    geo = topic in ("geopolityka", "deeskalacja") or bool(_GEO_TOPIC.search(low))
    major_geo = geo and (imp >= 5 or bool(_MAJOR_GEO.search(low)) or bool(c.get("shipping_location")))
    direct = bool(_DIRECT_TOPIC.search(low)) or topic in ("Fed/stopy", "makro USA", "megaspółka", "półprzewodniki", "cła/eksport")
    foreign = bool(news_filter.FOREIGN_ECON.search(low)) and not bool(
        re.search(r"\b(us|u\.s\.|united states|american|fed|nasdaq|wall street)\b", low)) and not news_filter.AI_LEADERS.search(low)
    if foreign and not major_geo and not c.get("keep"):
        return None
    routine = bool(_ROUTINE.search(low)) or bool(news_filter.market_colour(title))
    # Geopolityka niższa niż główne wydarzenie nie staje się ważniejsza tylko dlatego, że wspomina spółki.
    company = bool(news_filter.AI_LEADERS.search(low)) or bool(news_filter.MEGA.search(low))
    if topic in ("geopolityka", "deeskalacja") and not major_geo:
        direct = False
    if geo and not major_geo and not company and topic not in ("Fed/stopy", "makro USA", "cła/eksport"):
        direct = False
    foreign_macro = bool(news_filter.FOREIGN_ECON.search(low[:30])) and topic == "makro USA" and not news_filter.US_MARK.search(low)
    if foreign_macro:
        direct = False
    primary = (direct or major_geo) and not foreign_macro
    if primary and imp >= 4 and not routine:
        return 0
    if imp >= 4 and not geo:
        return 1
    if primary and not routine:
        return 1 if imp >= 4 else 2
    if geo and major_geo:
        return 1
    if geo:
        return 4 if imp >= 4 else 5
    if primary:
        return 3
    return 3 if imp >= 3 else None


def _indirect_geopolitical(n: dict) -> bool:
    low = str(n.get("title_original") or n.get("title_pl") or "").lower()
    import news_shipping
    import news_durable
    import news_20270102
    if news_20270102.announced_attack(low):
        return False
    if news_shipping.incident(low) or news_durable.diplomatic_withdrawal(low) or news_durable.deescalation_statement(low):
        return False
    if re.search(r"\btariffs?\b|\bfed\b|\bfomc\b|\bcpi\b|ceł|cła", low):
        return False
    return bool(re.match(r"\s*(?:factbox|explainer|timeline)[-: ]", low)) or (
        bool(_GEO_TOPIC.search(low)) and not bool(
            re.search(r"\bstocks?\b|\bmarkets?\b|\bnasdaq\b|\bbitcoin\b|\boil\b|wall street|futures|white house", low)))


def _reaction_comment(n: dict) -> bool:
    low = str(n.get("title_original") or n.get("title_pl") or "").lower()
    return bool(re.search(r"unjustified|condemns?|criticiz|criticis|slams|denounces", low))


def _fmt_pts(x: float) -> str:
    sign = "+" if x > 0 else ("-" if x < 0 else "")
    return sign + pl_number(abs(x), 0)


def futures_age(market: dict, now: datetime) -> tuple[int | None, str]:
    last = market.get("last_trade_time")
    if isinstance(last, (int, float)) and last > 0:
        last = datetime.fromtimestamp(last, tz=WARSAW)
    if not isinstance(last, datetime) and market.get("last_trade_ts"):
        last = datetime.fromtimestamp(float(market["last_trade_ts"]), tz=WARSAW)
    if not market.get("market_open"):
        if isinstance(last, datetime):
            return int(max(0, (now-last).total_seconds())//60), "ostatnie notowanie"
        return None, "ostatnie notowanie"
    if not isinstance(last, datetime):
        if market.get("data_stale"):
            return None, "nieaktualne dane"
        return None, "opóźnienie ok. 10 min"
    age = int(max(0, (now-last).total_seconds())//60)
    if market.get("data_stale") or age > 25:
        return age, f"nieaktualne dane z {last.astimezone(WARSAW):%H:%M}, sprzed {age} min"
    if market.get("price_provider") == "CNBC" or age > 15 or age < 5:
        return age, f"notowanie z {last.astimezone(WARSAW):%H:%M}, sprzed {age} min"
    return age, "opóźnienie ok. 10 min"


def _radar_module():
    import sys
    for name in ("update_radar", "__main__"):
        module = sys.modules.get(name)
        if module is not None and hasattr(module, "schedule_open") and hasattr(module, "US_CASH_HOLIDAYS"):
            return module
    return None


def change_suffix(m: dict) -> str:
    if m.get("change_from") == "QQQ":
        return " wg QQQ"
    session = m.get("closed_session_change")
    if session:
        try:
            d = datetime.fromisoformat(str(session))
            return f", sesja {d:%d.%m}"
        except ValueError:
            pass
    ref = str(m.get("change_reference") or "")
    if ref == "vs NQ=F na zamknięciu sesji USA":
        return " od zamknięcia sesji USA"
    if ref == "vs poprzednie rozliczenie NQ=F":
        return " od poprzedniego rozliczenia"
    if m.get("index_close_fallback"):
        return " w ostatniej sesji"
    return " dziś"


def closed_news_since(market: dict, now: datetime):
    """News after the US cash close remains relevant until the next cash session."""
    import sys
    from zoneinfo import ZoneInfo
    u = _radar_module()
    if u is None or not hasattr(u, "US_CASH_HOLIDAYS"):
        # Keep a conservative fallback for isolated use.
        last = market.get("last_trade_time")
        if not market.get("market_open") and isinstance(last, datetime):
            return min(last - timedelta(hours=1), now - timedelta(hours=3))
        return None
    import reference_close
    ny = now.astimezone(ZoneInfo("America/New_York"))
    d = ny.date()
    if reference_close.cash_day(u, d):
        opened = ny.replace(hour=9, minute=30, second=0, microsecond=0)
        if opened <= now < reference_close.close_time(u, d):
            return None
    close = reference_close.close_time(u, reference_close.latest_completed_cash_day(u, now))
    return max(close, now - timedelta(days=4))


def build_facts(market: dict, trend: dict, news: list, now: datetime, *, price_bars_1m: list | None,
                price_bars_15m: list | None, level_bars_15m: list | None, level_last_price: float | None,
                qqq_bars_1m: list | None, calendar: dict | None, prev_analysis: dict | None) -> dict:
    price = float(market.get("price") or 0.0)
    psym = market.get("symbol") or "NQ=F"
    tsrc = trend.get("source") or "NQ=F"
    label = str(market.get("label") or "")
    if psym == "^NDX" and market.get("index_close_fallback"):
        price_src = "^NDX (" + str(market.get("index_close_label") or "ostatnie zamknięcie") + ")"
    elif psym == "^NDX":
        price_src = "^NDX na żywo"
        last_index = market.get("last_trade_time")
        if market.get("data_stale") and isinstance(last_index, datetime):
            price_src = f"^NDX (ostatnie dostępne notowanie z {last_index.astimezone(WARSAW):%H:%M})"
    elif not market.get("market_open"):
        price_src = "NQ=F (ostatnie notowanie)"
        if market.get("price_provider"):
            price_src = f"NQ=F ({market['price_provider']}, ostatnie notowanie)"
    else:
        _, desc = futures_age(market, now)
        if market.get("price_provider"):
            desc = str(market["price_provider"]) + ", " + desc
        price_src = f"NQ=F ({desc})"
    f = {
        "now_pl": now.astimezone(WARSAW).strftime("%H:%M"),
        "_now_iso": now.isoformat(),
        "price": round(price, 2),
        "price_source": price_src,
        "price_symbol": psym,
        "change_pct": round(float(market.get("change_pct") or 0.0), 2),
        "change_reference": market.get("change_reference") or "",
        "change_from": market.get("change_from"),
        "prev_close": round(float(market["prev_close"]), 2) if market.get("prev_close") else None,
        "trend": trend.get("status"),
        "trend_source": tsrc,
        "rsi14": trend.get("rsi14"),
        "move_now": (trend.get("move_now") or {}).get("status"),
        "market_open": bool(market.get("market_open")),
    }
    f["day_range_source"] = psym
    if market.get("closed_session_change"):
        f["closed_session_change"] = market["closed_session_change"]
    if market.get("price_provider"):
        f["price_provider"] = market["price_provider"]
    age, _ = futures_age(market, now)
    if psym == "NQ=F":
        f["price_age_min"] = age
        f["price_stale"] = bool(market.get("market_open") and
                                (market.get("data_stale") or (age is not None and age > 25)))
    f["index_close_fallback"] = bool(market.get("index_close_fallback"))
    lq = market.get("live_qqq")
    if isinstance(lq, dict) and lq.get("change_pct") is not None:
        f["qqq_live_pct"] = lq.get("change_pct")
        f["qqq_live_time"] = lq.get("time_pl")

    base_bars = price_bars_1m or price_bars_15m or []
    if psym == "NQ=F" and market.get("market_open") is False:
        import sys
        _u = _radar_module()
        if _u is not None and hasattr(_u, "schedule_open"):
            import futures_fallback as _ff
            def _session_bars(bs):
                valid = [b for b in (bs or []) if _u.schedule_open(datetime.fromtimestamp(int(b["t"]), tz=timezone.utc))]
                if not valid:
                    return []
                session = _ff.futures_session_date(valid[-1]["t"])
                return [b for b in valid if _ff.futures_session_date(b["t"]) == session]
            price_bars_1m = _session_bars(price_bars_1m)
            price_bars_15m = _session_bars(price_bars_15m)
            base_bars = price_bars_15m or price_bars_1m
    if psym == "NQ=F" and market.get("market_open") is False and base_bars and (
            market.get("day_range_session") or _radar_module() is not None):
        _hi = max(base_bars, key=lambda b: b["h"])
        _lo = min(base_bars, key=lambda b: b["l"])
        def _when(ts):
            dt = _w(ts)
            return dt.strftime("%H:%M" if dt.date() == now.astimezone(WARSAW).date() else "%d.%m %H:%M")
        ext = {"high": float(_hi["h"]), "high_time": _when(_hi["t"]),
               "low": float(_lo["l"]), "low_time": _when(_lo["t"])}
    else:
        ext = day_extremes(base_bars, psym) if base_bars else None
    if ext:
        f["day_high"], f["day_high_time"] = round(ext["high"], 2), ext["high_time"]
        f["day_low"], f["day_low_time"] = round(ext["low"], 2), ext["low_time"]
    else:
        if market.get("day_high"):
            f["day_high"] = round(float(market["day_high"]), 2)
        if market.get("day_low"):
            f["day_low"] = round(float(market["day_low"]), 2)
    # Indeks ^NDX: oficjalne ekstremum sesji i bieżąca cena z Yahoo bywają szersze niż zapisane świece.
    if psym == "^NDX" and ext:
        try:
            for key, pick in (("day_high", max), ("day_low", min)):
                values = [float(v) for v in (market.get(key), price) if v and float(v) > 0]
                if not values:
                    continue
                v = pick(values)
                old = float(f[key])
                wider = v > old + 0.05 if key == "day_high" else v < old - 0.05
                if wider and abs(v / old - 1) < 0.03:
                    f[key] = round(v, 2)
                    if abs(v - price) <= 0.05:
                        when = market.get("last_trade_time") or now
                        f[key + "_time"] = when.astimezone(WARSAW).strftime("%H:%M")
                    elif abs(v - old) <= max(5.0, old * 0.0003):
                        # Oficjalny tick zwykle pochodzi ze świecy, w której zapisano ekstremum.
                        pass
                    else:
                        # Nie przypisuj oficjalnemu ekstremum godziny innego odczytu.
                        f.pop(key + "_time", None)
        except (TypeError, ValueError):
            pass

    if psym == "NQ=F" and market.get("day_range_provider") and market.get("day_high") and market.get("day_low"):
        times = market.get("day_range_times") or {}
        for key in ("day_high", "day_low"):
            value = float(market[key])
            old = f.get(key)
            old_time = f.get(key + "_time")
            f[key] = round(value, 2)
            f.pop(key + "_time", None)
            if times.get(key):
                f[key + "_time"] = times[key]
            elif old is not None and old_time and abs(float(old) - value) <= max(0.5, value * 0.00002):
                f[key + "_time"] = old_time
    if market.get("day_range_provider") and psym == "NQ=F":
        f["day_range_provider"] = market["day_range_provider"]

    mv_bars = price_bars_1m or price_bars_15m or []
    mv_src = psym
    if (psym != "^NDX" or f.get("index_close_fallback")) and qqq_bars_1m and tsrc == "QQQ":
        mv_bars = qqq_bars_1m
        mv_src = "QQQ"
    # Przy zamkniętym rynku nie przedstawiaj ruchu z końca sesji jako bieżącego.
    closed_for_moves = market.get("market_open") is False
    if closed_for_moves and mv_src in ("QQQ", "^NDX") and mv_bars:
        try:
            u_moves = _radar_module()
            phase = u_moves.us_session_phase(now) if u_moves is not None else "closed_day"
            age = now.timestamp() - int(mv_bars[-1]["t"])
            if phase in ("pre", "regular", "post") and -300 <= age <= 15 * 60:
                closed_for_moves = False
        except (KeyError, TypeError, ValueError):
            pass
    f["omit_recent_moves"] = closed_for_moves
    for mins in (() if closed_for_moves else (30, 60)):
        ref = price_at_minutes_ago(mv_bars, mins, 12 if (mv_bars and len(mv_bars) > 200) else 20)
        if ref and ref[0] and mv_bars:
            pct = (float(mv_bars[-1]["c"]) - ref[0]) / ref[0] * 100.0
            f["move_%dm_pct" % mins] = round(pct, 2)
            f["move_%dm_pts" % mins] = round(price * pct / 100.0, 1)
            f["move_%dm_from" % mins] = _hhmm(ref[1])
    f["move_source"] = mv_src
    # Nie opisuj starego ruchu jako ruchu z ostatnich minut.
    if market.get("market_open") and mv_bars and mv_src in ("NQ=F", "^NDX"):
        try:
            if (now.timestamp() - int(mv_bars[-1]["t"])) > 40 * 60:
                for mins in (30, 60):
                    for suffix in ("pct", "pts", "from"):
                        f.pop(f"move_{mins}m_{suffix}", None)
        except (KeyError, TypeError, ValueError):
            pass

    lb = level_bars_15m or []
    scale = 1.0
    if lb and tsrc != psym:
        last_level_close = float(level_last_price or lb[-1]["c"])
        if last_level_close > 0 and price > 0:
            scale = price / last_level_close
    f["levels_scaled_from"] = tsrc if abs(scale - 1.0) > 1e-6 else None
    cands = []

    def add(v, name):
        try:
            v = float(v)
        except Exception:
            return
        if v > 0:
            cands.append((v, name))

    if lb:
        highs, lows = swing_levels(lb)
        def level_time(t):
            d = _w(t)
            if d.date() != now.astimezone(WARSAW).date():
                return d.strftime("%d.%m %H:%M")
            return d.strftime("%H:%M")

        for h, t in highs[-8:]:
            add(h * scale, "lokalny szczyt 15m z " + level_time(t))
        for l, t in lows[-8:]:
            add(l * scale, "lokalny dołek 15m z " + level_time(t))
    add(f.get("day_high"), "szczyt dnia" + (" z " + f["day_high_time"] if f.get("day_high_time") else ""))
    add(f.get("day_low"), "dołek dnia" + (" z " + f["day_low_time"] if f.get("day_low_time") else ""))
    add(f.get("prev_close"), "poprzednie zamknięcie")
    for key, nm in (("ema20", "EMA20"), ("ema50", "EMA50")):
        if trend.get(key):
            v = float(trend[key]) * scale
            f[key + "_level"] = round(v, 1)
            add(v, nm)
    tol = max(price * 0.0002, 3.0)
    above = sorted([(v, n) for v, n in cands if v > price + tol], key=lambda x: x[0])
    below = sorted([(v, n) for v, n in cands if v < price - tol], key=lambda x: -x[0])

    def merge(lst):
        out = []
        for v, n in lst:
            if out and abs(out[-1][0] - v) <= tol * 2:
                if n not in out[-1][1] and len(out[-1][1]) < 2:
                    out[-1][1].append(n)
                if n.startswith(("dołek dnia", "szczyt dnia")):
                    # Połączony poziom ma dokładną wartość podanego szczytu lub dołka dnia.
                    out[-1] = (v, out[-1][1])
                continue
            out.append((v, [n]))
        return out

    f["resistance"] = [{"level": round(v, 1), "what": " / ".join(n)} for v, n in merge(above)[:2]]
    f["support"] = [{"level": round(v, 1), "what": " / ".join(n)} for v, n in merge(below)[:2]]

    prev_at = None
    if isinstance(prev_analysis, dict) and prev_analysis.get("generated_at"):
        try:
            prev_at = datetime.fromisoformat(prev_analysis["generated_at"])
        except Exception:
            prev_at = None
    items = []
    news_since = closed_news_since(market, now)
    for n in news or []:
        if n.get("_evergreen"):
            continue
        imp = int(n.get("impact") or 0)
        t = _item_time(n)
        if t is None:
            continue
        age = (now - t).total_seconds()
        retained = news_since is not None and t >= news_since
        if (age > 3 * 3600 and not retained) or age < -5 * 60:
            continue
        bucket = _headline_bucket(n)
        if bucket is None:
            continue
        items.append((bucket, t, imp, n))
    # Najpierw megaspółki/AI, makro i Fed (oraz bardzo ważna geopolityka); w grupie najnowsza wiadomość.
    pool = sorted(items, key=lambda x: (x[0], -x[1].timestamp(), -x[2]))
    if news_since is not None and items:
        # Prefer fresh news, then the most important events since the cash close.
        fresh_items = [x for x in items if (now - x[1]).total_seconds() <= 3 * 3600]
        if not fresh_items:
            pool = sorted(items, key=lambda x: (
                1 if _indirect_geopolitical(x[3]) else 0,
                1 if _reaction_comment(x[3]) else 0,
                x[0], -x[2], -x[1].timestamp()))
    # "Ostatnia ważna wiadomość" powinna opisywać najnowsze konkretne ważne wydarzenie.
    import news_durable
    pool = [x for x in pool if x[3].get("macro_actual") or not news_durable.reason(news_durable.item_title(x[3]))]
    primary_events = [
        x for x in pool
        if (x[2] >= 3 or (x[2] >= 2 and (news_durable.deescalation_statement(news_durable.item_title(x[3])) or news_durable.diplomatic_withdrawal(news_durable.item_title(x[3]))))) and x[0] <= 3
        and (now - x[1]).total_seconds() <= 36 * 3600
        and not _reaction_comment(x[3])
        and (not _indirect_geopolitical(x[3])
             or news_durable.diplomatic_withdrawal(news_durable.item_title(x[3]))
             or news_durable.deescalation_statement(news_durable.item_title(x[3])))
        and (news_durable.hard_event(news_durable.item_title(x[3]))
             or news_durable.deescalation_statement(news_durable.item_title(x[3]))
             or x[3].get("macro_actual"))
    ]
    if primary_events:
        latest = max(primary_events, key=lambda x: (x[1].timestamp(), x[2]))
        # Wyjątkowo ważne, nieco wcześniejsze wydarzenie może pozostać pierwsze tylko przez krótki czas.
        current = pool[0]
        if latest[1] > current[1]:
            recently_critical = (
                current[2] >= 5 and latest[2] <= 3
                and (latest[1] - current[1]).total_seconds() < 3 * 3600
            )
            if not recently_critical:
                pool = [latest] + [x for x in pool if x is not latest]
    # Poważny atak pozostaje ważniejszy od późniejszych wiadomości o mniejszej wadze przez 12 godzin.
    import news_20270102
    critical_attacks = [
        x for x in pool
        if x[2] >= 5 and not x[3].get("market_contradiction")
        and 0 <= (now - x[1]).total_seconds() <= 12 * 3600
        and news_20270102.announced_attack(news_durable.item_title(x[3]))
    ]
    if critical_attacks and pool:
        critical = max(critical_attacks, key=lambda x: x[1].timestamp())
        newer_major = any(
            x[1] > critical[1] and x[2] >= 4 and not _indirect_geopolitical(x[3])
            and not _reaction_comment(x[3])
            for x in pool
        )
        if not newer_major:
            pool = [critical] + [x for x in pool if x is not critical]

    heads = []
    seen_titles = set()
    for bucket, t, imp, n in pool:
        title = news_filter.remove_missing_forecast((n.get("title_pl") or "").strip())
        key = title.lower()[:40]
        if not title or key in seen_titles:
            continue
        seen_titles.add(key)
        # Gemini dostaje tylko wiadomości o tej samej wadze, żeby nie wracał do mniej istotnych tematów.
        if heads and bucket != heads[0].get("_bucket"):
            break
        local_t = t.astimezone(WARSAW)
        headline_time = local_t.strftime("%H:%M" if local_t.date() == now.astimezone(WARSAW).date() else "%d.%m %H:%M")
        heads.append({"time_pl": headline_time, "title_pl": title,
                      "impact": imp, "direction": n.get("direction"),
                      "sentiment": n.get("sentiment_pl"),
                      "new_since_prev": bool(prev_at is not None and t > prev_at),
                      "id": n.get("id"), "_bucket": bucket})
        if len(heads) >= 1:
            break
    f["headlines"] = heads
    for h in f["headlines"]:
        h.pop("_bucket", None)
    f["headline_ids_all"] = sorted({n.get("id") for _, _, imp, n in items if imp >= 4 and n.get("id")})

    st_val = f.get("trend") or "BRAK PRZEWAGI"
    trend_confirmed = st_val in ("WZROSTOWY", "SPADKOWY") and bool(trend.get("confirmed", True))
    if "edge_strong" in trend:
        trend_strong = bool(trend["edge_strong"]) and trend_confirmed
    else:
        gap_atr = trend.get("ema_gap_atr")
        rsi_v = f.get("rsi14")
        strength_v = trend.get("strength")
        chg_v = trend.get("source_change_pct") if trend.get("source_change_pct") is not None else f.get("change_pct")
        ema_aligned = (
            (st_val == "WZROSTOWY" and trend.get("ema20") is not None and trend.get("ema50") is not None and float(trend["ema20"]) > float(trend["ema50"]))
            or (st_val == "SPADKOWY" and trend.get("ema20") is not None and trend.get("ema50") is not None and float(trend["ema20"]) < float(trend["ema50"]))
        )
        strong_by_metrics = (
            rsi_v is not None and chg_v is not None
            and abs(float(rsi_v) - 50.0) >= 8.0 and abs(float(chg_v)) >= 0.25
            and ((gap_atr is not None and abs(float(gap_atr)) >= 0.45) or (gap_atr is None and ema_aligned))
        )
        strong_by_strength = (
            strength_v is not None
            and ((st_val == "WZROSTOWY" and float(strength_v) >= 65.0)
                 or (st_val == "SPADKOWY" and float(strength_v) <= 35.0))
        )
        trend_strong = bool(trend_confirmed and (strong_by_metrics or strong_by_strength))
    f["trend_confirmed"] = trend_confirmed
    f["trend_strong"] = trend_strong

    # Najważniejszy odczyt makro USA z ostatnich 2 godzin (nie po prostu najnowszy).
    latest_macro = None
    best_macro = None
    for n in news or []:
        ma = n.get("macro_actual")
        original = n.get("title_original") or ""
        if not isinstance(ma, dict):
            ma = news_filter.parse_macro_actual(original) if original else None
        if not isinstance(ma, dict):
            continue
        t = _item_time(n)
        if t is None:
            continue
        age_h = (now - t).total_seconds() / 3600.0
        if not (-0.1 <= age_h <= 2.0):
            continue
        priority = macro_priority(n, ma)
        if priority <= 0:
            continue
        forecast = "" if news_filter.missing_value(ma.get("forecast")) else ma.get("forecast")
        key = (1 if forecast else 0, priority, int(ma.get("impact") or 0), t.timestamp())
        if best_macro is None or key > best_macro:
            best_macro = key
            cleaned = dict(ma)
            if re.search(r"\bcontinu(?:ed|ing|ous)\s+(?:jobless\s+|unemployment\s+)?claims\b", original, re.I) and not re.search(r"\binitial\b", original, re.I):
                for key in ("label_pl", "title_pl"):
                    if isinstance(cleaned.get(key), str):
                        cleaned[key] = cleaned[key].replace(
                            "Wnioski o zasiłek dla bezrobotnych (USA)",
                            "Osoby nadal pobierające zasiłek dla bezrobotnych (USA)")
            cleaned["forecast"] = forecast
            if not cleaned.get("label_pl"):
                cleaned["label_pl"] = news_filter.remove_missing_forecast(n.get("title_pl") or "")
            title = format_macro(cleaned) if ma.get("actual") not in (None, "") else news_filter.remove_missing_forecast(n.get("title_pl") or ma.get("title_pl") or "")
            latest_macro = (t, {
                "time_pl": t.astimezone(WARSAW).strftime("%H:%M"),
                "label_pl": ma.get("label_pl") or n.get("title_pl"),
                "actual": ma.get("actual"),
                "forecast": forecast,
                "previous": ma.get("previous"),
                "surprise_pl": (ma.get("surprise_pl") or "") if forecast else "",
                "title_pl": title,
                "id": n.get("id"),
            })
    if latest_macro:
        f["latest_macro_actual"] = latest_macro[1]
        # Nie powtarzaj tego samego odczytu jako wiadomości, jeśli jest inna ważna wiadomość.
        if f["headlines"] and latest_macro[1].get("id") and f["headlines"][0].get("id") == latest_macro[1]["id"]:
            for bucket, t, imp, n in pool:
                if n.get("id") != latest_macro[1]["id"] and (n.get("title_pl") or "").strip() and bucket <= 3:
                    f["headlines"] = [{"time_pl": t.astimezone(WARSAW).strftime("%H:%M"),
                                       "title_pl": news_filter.remove_missing_forecast(n["title_pl"].strip()),
                                       "impact": imp, "direction": n.get("direction"),
                                       "sentiment": n.get("sentiment_pl"),
                                       "new_since_prev": bool(prev_at is not None and t > prev_at),
                                       "id": n.get("id")}]
                    break
            else:
                f["headlines"] = []

    ev = None
    macro_60 = []
    for e in ((calendar or {}).get("events") or []):
        try:
            t = datetime.fromisoformat(e.get("time_utc") or e.get("time_pl"))
        except Exception:
            continue
        dt_min = (t - now).total_seconds() / 60.0
        dt_h = dt_min / 60.0
        if e.get("importance") in ("wysoka", "średnia"):
            if 0 <= dt_min <= 60:
                macro_60.append((t, {
                    "title_pl": e.get("title_pl"),
                    "time_pl": t.astimezone(WARSAW).strftime("%H:%M"),
                    "importance": e.get("importance"),
                    "minutes": int(round(dt_min)),
                    "forecast": e.get("forecast") or "",
                }))
            if 0 <= dt_h <= 6:
                if ev is None or t < ev[0]:
                    ev = (t, e)
    if macro_60:
        macro_60.sort(key=lambda x: x[0])
        f["macro_next_60m"] = [x[1] for x in macro_60[:3]]
    if ev:
        t, e = ev
        f["next_event"] = {"title_pl": e.get("title_pl"), "time_pl": t.astimezone(WARSAW).strftime("%H:%M"),
                           "importance": e.get("importance"),
                           "minutes": int(round((t - now).total_seconds() / 60.0))}
    return f


def facts_for_prompt(f: dict) -> dict:
    def n(v, d=1):
        return pl_number(float(v), d) if v is not None else None
    out = {
        "godzina_pl": f["now_pl"],
        "cena": n(f["price"]),
        "zrodlo_ceny": f["price_source"] + ", nie XTB",
        "zmiana_dzis": pl_pct(f["change_pct"]) + (" (" + f["change_reference"] + ")" if f.get("change_reference") else ""),
        "poprzednie_zamkniecie": n(f.get("prev_close")),
        "zrodlo_szczytu_i_dolka": f.get("day_range_source") or f.get("price_symbol"),
        "skala_poziomow": (str(f.get("price_symbol")) +
                            (" (przeliczono z " + str(f.get("levels_scaled_from")) + ")" if f.get("levels_scaled_from") else "")),
        "szczyt_dnia": n(f.get("day_high")), "godzina_szczytu": f.get("day_high_time"),
        "dolek_dnia": n(f.get("day_low")), "godzina_dolka": f.get("day_low_time"),
        "tendencja_15m": f.get("trend"), "zrodlo_tendencji": f.get("trend_source"),
        "rsi14": ("%.0f" % float(f["rsi14"]) if f.get("rsi14") is not None else None),
        "ema20": n(f.get("ema20_level")), "ema50": n(f.get("ema50_level")),
        "opory_powyzej": [n(r["level"]) + " (" + r["what"] + ")" for r in f.get("resistance") or []],
        "wsparcia_ponizej": [n(s["level"]) + " (" + s["what"] + ")" for s in f.get("support") or []],
        "najnowsze_wazne_wiadomosci": [
            h["time_pl"] + " „" + h["title_pl"] + "” (wpływ " + str(h["impact"]) + "/5, " + str(h.get("sentiment") or h.get("direction") or "") + ")"
            + (" [nowa od poprzedniej analizy]" if h.get("new_since_prev") else "")
            for h in f.get("headlines") or []],
    }
    for m in (() if f.get("omit_recent_moves") else (30, 60)):
        if f.get("move_%dm_pts" % m) is not None:
            out["ruch_ostatnie_%d_min" % m] = _fmt_pts(f["move_%dm_pts" % m]) + " pkt (" + pl_pct(f["move_%dm_pct" % m]) + "), od " + f["move_%dm_from" % m]
    if f.get("move_source") == "QQQ":
        out["zrodlo_ruchu_30_60_min"] = "procent z QQQ na żywo, punkty przeliczone na skalę ceny"
    if f.get("levels_scaled_from") == "QQQ":
        out["uwaga_poziomy"] = "EMA i lokalne szczyty/dołki przeliczone z QQQ na skalę wyświetlanej ceny"
    if f.get("qqq_live_pct") is not None:
        out["qqq_na_zywo"] = pl_pct(float(f["qqq_live_pct"])) + " (" + str(f.get("qqq_live_time")) + ")"
    out["przewaga_potwierdzona"] = bool(f.get("trend_strong"))
    if f.get("macro_next_60m"):
        out["makro_za_60_min"] = [
            e["time_pl"] + " " + str(e["title_pl"]) + " (za " + str(e["minutes"]) + " min"
            + (", prognoza " + str(e["forecast"]) if not news_filter.missing_value(e.get("forecast")) else "") + ")"
            for e in f["macro_next_60m"]
        ]
    if f.get("latest_macro_actual"):
        m = f["latest_macro_actual"]
        out["ostatni_odczyt_makro"] = m["time_pl"] + " " + m["title_pl"]
    if f.get("next_event"):
        e = f["next_event"]
        out["najblizsze_wydarzenie_makro"] = e["time_pl"] + " " + str(e["title_pl"]) + " (ważność " + str(e["importance"]) + ", za " + str(e["minutes"]) + " min)"
    if not f.get("market_open"):
        out["rynek"] = "kontrakty CME teraz nieczynne"
    return {k: v for k, v in out.items() if v not in (None, [], "")}


def build_analysis_prompt(f: dict, prev_text: str | None) -> str:
    data = json.dumps(facts_for_prompt(f), ensure_ascii=False, indent=1)
    prev = strip_time_prefix((prev_text or "").strip()) or "(brak)"
    return (
        "Jesteś analitykiem US100 (Nasdaq 100) piszącym dla tradera, który gra śróddziennie na interwale 15m "
        "i często wchodzi w transakcje ok. 15:25 czasu polskiego.\n"
        "Napisz \"analysis_pl\": 2-3 KRÓTKIE zdania po polsku (razem maks. ok. 450 znaków), konkretne, z liczbami z danych poniżej:\n"
        "1) co zrobiła cena w ostatnich 30-60 minutach (ruch w punktach lub %, od której godziny),\n"
        "2) najbliższe wsparcie i opór (konkretne poziomy z list) i która strona ma przewagę, zgodnie z etykietą tendencja_15m,\n"
        "3) najnowsza ważna wiadomość z godziną oraz na co uważać dalej (np. najbliższe wydarzenie makro, wybicie poziomu).\n"
        "Zasady:\n"
        "- Używaj wyłącznie liczb z danych. Liczby po polsku: spacja jako separator tysięcy, przecinek dziesiętny (np. 27 746,2; -0,64%).\n"
        "- Nazwij źródło ceny dokładnie jak w polu zrodlo_ceny. Nigdy nie pisz, że cena jest z XTB.\n"
        "- Nie przecz etykietom i nie obiecuj przewagi bez potwierdzenia: NIGDY nie pisz, że kupujący albo sprzedający mają przewagę, "
        "jeśli tendencja_15m to BRAK PRZEWAGI/KONSOLIDACJA albo przewaga_potwierdzona = false; wtedy napisz wprost: „brak wyraźnej przewagi”. "
        "Przy tendencja_15m = SPADKOWY nie pisz o tendencji wzrostowej; przy WZROSTOWY odwrotnie.\n"
        "- Jeśli w danych jest pole makro_za_60_min, ZAWSZE wymień zaplanowane publikacje z godziną. "
        "Jeśli jest pole ostatni_odczyt_makro, podaj wynik i, tylko gdy podano prognozę, zaskoczenie względem prognozy. "
        "Nie wspominaj o brakującej prognozie.\n"
        "- Wiadomość w analizie ma być tą z pola najnowsze_wazne_wiadomosci, z jej godziną. "
        "Nie wracaj do wiadomości z poprzedniej analizy, których nie ma w aktualnych danych. "
        "Nie przedstawiaj zapasów ropy jako głównej przyczyny ruchu US100.\n"
        "- Bez ogólników typu „kierunek warto potwierdzić na wykresie”, „inwestorzy oceniają sytuację”. Bez rekomendacji kupna/sprzedaży.\n"
        "- Nie powtarzaj poprzedniej analizy; jeśli coś się zmieniło (cena, poziomy, nowa wiadomość), napisz co.\n"
        "- Nie używaj długich myślników. Pisz poprawną polszczyzną, np. „cena zyskała 16 pkt” lub „cena straciła 16 pkt”. Nie powtarzaj tej samej ceny ani opisu jej źródła.\n"
        "- Źródło ceny podawaj w nawiasie, np. „27 745,7 (^NDX na żywo, nie XTB)”, a nie jako podmiot zdania.\n"
        "- Podaj też szczyt i dołek dnia z godzinami, jeśli są w danych, i nazwij ich źródło z pola zrodlo_szczytu_i_dolka w tym samym zdaniu. Przy wsparciu i oporze podaj skalę ceny (NQ=F albo ^NDX). Nigdy nie podawaj szczytu NQ=F jako poziomu ^NDX. Jeśli zrodlo_ceny zawiera dostawcę (Yahoo Finance, CNBC, Stooq), podaj nazwę tego dostawcy. Nie przypisuj cenie standardowego opóźnienia ok. 10 min, jeśli zrodlo_ceny podaje inny wiek. Jeśli cena to zamknięcie ^NDX, napisz godzinę zamknięcia i podaj qqq_na_zywo, jeśli istnieje. NIE opisuj strzałki „teraz” ani krótkoterminowego ruchu „teraz” (nie pisz o strzałce, o ruchu w bok/w górę/w dół „teraz”): strzałka zmienia się co kilka minut, a analiza jest zapisywana na dłużej. Opisz tylko tendencję 15m.\n"
        "- Trzecie zdanie musi zawierać godzinę najnowszej ważnej wiadomości oraz co obserwować dalej (poziom albo wydarzenie makro).\n\n"
        "POPRZEDNIA ANALIZA:\n" + prev + "\n\n"
        "DANE (czas polski):\n" + data + "\n\n"
        "Zwróć wyłącznie JSON: {\"analysis_pl\": \"...\"}\n"
    )


_NUM_RE = re.compile(r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?")


def numbers_in(text: str) -> list:
    out = []
    for m in _NUM_RE.finditer(text or ""):
        s = m.group(0).replace("\u00a0", "").replace("\u202f", "").replace(" ", "").replace(",", ".")
        try:
            out.append(float(s))
        except Exception:
            pass
    return out


def level_values(f: dict) -> list:
    vals = []
    for k in ("price", "prev_close", "day_high", "day_low", "ema20_level", "ema50_level"):
        if f.get(k):
            vals.append(float(f[k]))
    for k in ("resistance", "support"):
        for x in f.get(k) or []:
            vals.append(float(x["level"]))
    return vals


def false_fed_mention(text: str, now: datetime) -> bool:
    """30.12.2026 Fed opublikował tylko protokół; nie było decyzji ani konferencji prasowej."""
    try:
        from zoneinfo import ZoneInfo
        day = now.astimezone(ZoneInfo("Europe/Warsaw")).date().isoformat()
    except Exception:
        return False
    if day != "2026-12-30":
        return False
    # Pomijaj cytowane nagłówki wiadomości.
    t = re.sub(r"„[^”]*”", " ", text or "")
    return bool(re.search(
        r"konferencj\w*\s+(prasow\w*\s+)?(fed\b|rezerwy|fomc|szefa fed|przewodnicz\w+)|"
        r"decyzj\w*\s+(fed\b|fomc|rezerwy federalnej)|"
        r"(fed|fomc)\s+.{0,25}(ogłosi|podejmie|poda)\s+.{0,15}decyzj",
        t, re.I))


def validate_analysis(text: str, f: dict) -> tuple[bool, str]:
    if not isinstance(text, str):
        return False, "brak tekstu"
    if f.get("_now_iso"):
        try:
            if false_fed_mention(text, datetime.fromisoformat(f["_now_iso"])):
                return False, "30.12.2026 Fed publikuje tylko protokół, nie ma decyzji ani konferencji prasowej"
        except ValueError:
            pass
    t = text.strip()
    if f.get("day_range_source"):
        import health_check
        market = {
            "symbol": f.get("price_symbol"), "market_open": f.get("market_open"),
            "data_stale": bool(f.get("price_stale")),
            "index_close_fallback": bool(f.get("index_close_fallback")),
        }
        if f.get("index_close_fallback"):
            market["index_close_label"] = str(f.get("price_source") or "").split(" (", 1)[-1].rstrip(")")
        checked_at = datetime.fromisoformat(f["_now_iso"]) if f.get("_now_iso") else datetime.now(timezone.utc)
        source_issues = health_check.source_age_issues(t, market, f, checked_at)
        if source_issues:
            return False, "; ".join(source_issues)
    if len(t) < 60:
        return False, "za krótka"
    if len(t) > 900:
        return False, "za długa"
    nums = numbers_in(t)
    lv = level_values(f)
    if lv and not any(abs(x - v) <= max(1.5, v * 0.0001) for x in nums for v in lv):
        return False, "brak poziomu z danych"
    low = t.lower()
    st = f.get("trend")
    up_claim = re.search(r"(tendencj\w*|trend\w*)\s+(jest\s+)?wzrostow|kupując\w*\s+mają\s+przewagę|przewagę\s+mają\s+kupując", low)
    down_claim = re.search(r"(tendencj\w*|trend\w*)\s+(jest\s+)?spadkow|sprzedając\w*\s+mają\s+przewagę|przewagę\s+mają\s+sprzedając", low)
    edge_up = re.search(r"kupując\w*\s+mają\s+przewagę|przewagę\s+mają\s+kupując", low)
    edge_down = re.search(r"sprzedając\w*\s+mają\s+przewagę|przewagę\s+mają\s+sprzedając", low)
    if st == "SPADKOWY" and up_claim:
        return False, "przeczy tendencji SPADKOWY"
    if st == "WZROSTOWY" and down_claim:
        return False, "przeczy tendencji WZROSTOWY"
    if st in ("KONSOLIDACJA", "BRAK PRZEWAGI") and (up_claim or down_claim):
        m = up_claim or down_claim
        frag = low[max(0, m.start() - 60):m.end() + 20]
        if "teraz" not in frag:
            return False, "przeczy tendencji " + str(st)
    if not f.get("trend_strong") and (edge_up or edge_down):
        return False, "twierdzi o przewadze mimo braku silnego potwierdzenia"
    if f.get("macro_next_60m"):
        if not any(e.get("time_pl") and e["time_pl"] in t for e in f["macro_next_60m"]):
            return False, "brak godziny nadchodzącego odczytu makro (za <= 60 min)"
    if news_filter.remove_missing_forecast(t) != t:
        return False, "brakująca prognoza w tekście"
    if re.search(r"cushing|zapas\w* (benzyny|destylat\w*|gazu)|\bsofr\b|efektywn\w* stop\w* fed", t, re.I):
        return False, "nieistotny odczyt makro"
    if re.search(r"\bXTB\b", t) and not re.search(r"nie\s+XTB", t):
        return False, "wspomina XTB"
    if "\u2014" in t:
        return False, "myślnik"
    heads = f.get("headlines") or []
    if heads and not any(h.get("time_pl") and h["time_pl"] in t for h in heads):
        if not (f.get("next_event") and f["next_event"].get("time_pl") in t):
            return False, "brak godziny najnowszej ważnej wiadomości"
    if f.get("trend_source") in ("^NDX", "QQQ") and "NQ=F" in t and f.get("price_symbol") != "NQ=F":
        return False, "złe źródło"
    if mentions_arrow(t):
        return False, "opisuje strzałkę „teraz”, która zmienia się częściej niż analiza"
    mv = f.get("move_now")
    if mv in ("WZROSTOWY", "SPADKOWY"):
        # krótkoterminowy ruch opisany słowami nie może przeczyć aktualnej strzałce
        if mv == "SPADKOWY" and re.search(r"krótko\w*terminow\w*.{0,30}(rośnie|wzrost|w górę)|teraz.{0,20}(rośnie|w górę)", low):
            return False, "przeczy strzałce SPADKOWY"
        if mv == "WZROSTOWY" and re.search(r"krótko\w*terminow\w*.{0,30}(spada|spadek|w dół)|teraz.{0,20}(spada|w dół)", low):
            return False, "przeczy strzałce WZROSTOWY"
    return True, "ok"


_ARROW_RE = re.compile(r"strzałk|\bteraz\b.{0,25}(pokazuje|wskazuje|sygnalizuje)|ruch w bok", re.I)


def mentions_arrow(text: str) -> bool:
    return bool(_ARROW_RE.search(text or ""))


def strip_arrow_mentions(text: str) -> str:
    """Usuwa z analizy człony opisujące strzałkę „teraz” (np. „, a strzałka „teraz” pokazuje konsolidację”)."""
    if not text or not mentions_arrow(text):
        return text
    prefix = ""
    m = re.match(r"^(\(\d{2}:\d{2}\)\s*)", text)
    if m:
        prefix, text = m.group(1), text[m.end():]
    out = []
    for sent in re.split(r"(?<=[.!?])\s+", text):
        if not mentions_arrow(sent):
            out.append(sent)
            continue
        # człon od przecinka/średnika/„choć” zawierający wzmiankę o strzałce do końca zdania
        new = re.sub(r"\s*[,;]\s*(?:a\s+|choć\s+|ale\s+|przy czym\s+)?[^,;.]*?(?:strzałk|ruch w bok)[^.]*\.", ".", sent, flags=re.I)
        if mentions_arrow(new):
            new = re.sub(r"[^.]*?(?:strzałk|ruch w bok)[^.]*\.?", "", new, flags=re.I).strip()
        new = re.sub(r"\s+\.", ".", new).strip()
        if new and new not in (".",):
            if not new.endswith((".", "!", "?")):
                new += "."
            out.append(new)
    res = " ".join(x for x in out if x).strip()
    res = re.sub(r"\s{2,}", " ", res)
    return prefix + res


# Daty zapisuje się z kropką; przecinek oznacza w języku polskim liczbę dziesiętną.
DATE_WITH_CLOCK = re.compile(
    r"(?<![\d.,])(?:0?[1-9]|[12]\d|3[01])[.,](?:0?[1-9]|1[0-2])"
    r"(?:[.,]20\d{2})?(?=\s*(?:(?:o|godz\.)\s*)?(?:[01]?\d|2[0-3]):[0-5]\d\b)"
)
DATE_CONTEXT = re.compile(
    r"(?P<prefix>\b(?:sesj(?:a|i|ę|ą)|dnia|dzień|zamknięcia z|zamknięciu z))\s+"
    r"(?P<date>(?:0?[1-9]|[12]\d|3[01])[.,](?:0?[1-9]|1[0-2])(?:[.,]20\d{2})?)"
    r"(?![\d%]|[.,]\d)", re.I
)

def preserve_analysis_dates(text: str) -> str:
    parts = re.split(r"(„[^”]*”)", text)
    def fix(s):
        s = DATE_WITH_CLOCK.sub(lambda m: m.group(0).replace(",", "."), s)
        return DATE_CONTEXT.sub(lambda m: m.group("prefix") + " " + m.group("date").replace(",", "."), s)
    return "".join(p if p.startswith("„") and p.endswith("”") else fix(p) for p in parts)


def normalize_pl_numbers(text: str) -> str:
    protected = []
    def protect(m):
        protected.append(m.group(0))
        return "\x00" + chr(0xE000 + len(protected) - 1) + "\x01"

    # Pełne daty oraz daty z godziną nie są liczbami dziesiętnymi.
    date_rx = re.compile(
        DATE_WITH_CLOCK.pattern
        + r"|(?<![\d.,])(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.20\d{2}(?!\d)"
    )
    def protect_dotted(m):
        return protect(m) if "." in m.group(0) else m.group(0)

    text = date_rx.sub(protect_dotted, text)
    def context(m):
        if "." not in m.group("date"):
            return m.group(0)
        protected.append(m.group("date"))
        return m.group("prefix") + " \x00" + chr(0xE000 + len(protected) - 1) + "\x01"
    text = DATE_CONTEXT.sub(context, text)

    def rep(m):
        s = m.group(0)
        if "," in s and "." in s:
            s = s.replace(",", "")
        if "." in s:
            whole, frac = s.split(".", 1)
            if len(frac) == 3:
                return m.group(0)
            s = whole + "," + frac
        if "," in s:
            whole, frac = s.split(",", 1)
        else:
            whole, frac = s, None
        if len(whole) >= 5 and whole.isdigit():
            whole = "{:,}".format(int(whole)).replace(",", " ")
        return whole + ("," + frac if frac is not None else "")
    result = re.sub(r"\d{1,3}(?:,\d{3})+\.\d+|\d+\.\d+|\b\d{5,6}\b", rep, text)
    return re.sub("\x00(.)\x01", lambda m: protected[ord(m.group(1)) - 0xE000], result)


def _edge_sentence(f: dict) -> str:
    st = f.get("trend")
    mv = f.get("move_now")
    res = f.get("resistance") or []
    sup = f.get("support") or []
    parts = []
    if sup:
        parts.append("wsparcie " + pl_number(sup[0]["level"], 1) + " (" + sup[0]["what"] + ")")
    if res:
        parts.append("opór " + pl_number(res[0]["level"], 1) + " (" + res[0]["what"] + ")")
    lv = ("Najbliższe poziomy" + (" w skali " + str(f["price_symbol"]) if f.get("price_symbol") else "") + ": " + ", ".join(parts) + ". ") if parts else ""
    if st == "SPADKOWY" and f.get("trend_strong"):
        edge = "Tendencja 15m jest spadkowa, przewagę mają sprzedający"
    elif st == "WZROSTOWY" and f.get("trend_strong"):
        edge = "Tendencja 15m jest wzrostowa, przewagę mają kupujący"
    elif st == "SPADKOWY":
        edge = "Tendencja 15m jest umiarkowanie spadkowa, ale bez wyraźnej przewagi sprzedających"
    elif st == "WZROSTOWY":
        edge = "Tendencja 15m jest umiarkowanie wzrostowa, ale bez wyraźnej przewagi kupujących"
    else:
        edge = "Tendencja 15m: brak wyraźnej przewagi żadnej ze stron"
    if f.get("rsi14") is not None:
        edge += " (RSI %.0f)" % float(f["rsi14"])
    return lv + edge + "."


def fallback_concrete(f: dict) -> str:
    src = f["price_source"]
    name = src.split(" (")[0]
    day_change = pl_pct(f["change_pct"]) + change_suffix(f)
    s1 = name + ": " + pl_number(f["price"], 1) + " (" + day_change + ")"
    if " (" in src:
        s1 += ", " + src.split(" (", 1)[1].rstrip(")")
    s1 += ", nie XTB"
    mv = []
    for m in (() if f.get("omit_recent_moves") else (30, 60)):
        if f.get("move_%dm_pts" % m) is not None:
            mv.append(_fmt_pts(f["move_%dm_pts" % m]) + " pkt w " + str(m) + " min")
    if mv:
        s1 += "; ostatnio " + ", ".join(mv)
    if f.get("index_close_fallback") and f.get("qqq_live_pct") is not None:
        s1 += "; QQQ na żywo " + pl_pct(float(f["qqq_live_pct"])) + " (" + str(f.get("qqq_live_time")) + ")"
    if f.get("day_high") and f.get("day_low"):
        range_name = ("zakres sesji " + datetime.fromisoformat(f["closed_session_change"]).strftime("%d.%m") + ":"
                      if f.get("closed_session_change") else "zakres dnia")
        s1 += "; " + range_name + " " + pl_number(f["day_low"], 1) + (" (" + f["day_low_time"] + ")" if f.get("day_low_time") else "") + \
              " do " + pl_number(f["day_high"], 1) + (" (" + f["day_high_time"] + ")" if f.get("day_high_time") else "")
        if f.get("price_symbol"):
            s1 += " według " + str(f.get("day_range_source") or f["price_symbol"])
    s1 += "."
    s2 = _edge_sentence(f)
    hs = f.get("headlines") or []
    lm = f.get("latest_macro_actual")
    if lm:
        s3 = "Ważny odczyt makro (" + lm["time_pl"] + "): " + news_filter.remove_missing_forecast(lm["title_pl"])
        if hs and hs[0]["title_pl"] != lm["title_pl"]:
            s3 += "; wiadomość (" + hs[0]["time_pl"] + "): „" + hs[0]["title_pl"] + "”"
    elif hs:
        h = hs[0]
        s3 = "Ostatnia ważna wiadomość (" + h["time_pl"] + "): „" + h["title_pl"] + "”"
    else:
        s3 = "Brak nowych ważnych wiadomości"
    m60 = f.get("macro_next_60m") or []
    if m60:
        ev_txt = ", ".join(str(e["title_pl"]) + " o " + e["time_pl"] for e in m60)
        s3 += "; w ciągu 60 min makro: " + ev_txt
    elif f.get("next_event"):
        e = f["next_event"]
        s3 += "; kolejne wydarzenie: " + str(e["title_pl"]) + " o " + e["time_pl"]
    else:
        lv = []
        if f.get("support"):
            lv.append("utrzymanie " + pl_number(f["support"][0]["level"], 1))
        if f.get("resistance"):
            lv.append("wybicie " + pl_number(f["resistance"][0]["level"], 1))
        if lv:
            s3 += "; dalej liczy się " + " lub ".join(lv)
    s3 += "."
    return " ".join([s1, s2, s3])


def analysis_provider_changed(analysis: dict | None, provider: str | None) -> bool:
    if not isinstance(analysis, dict) or not provider:
        return False
    sig = analysis.get("facts_sig") or {}
    previous = sig.get("price_provider")
    if previous:
        return previous != provider
    text = str(analysis.get("text_pl") or "")
    # Saved analyses from before provider tracking. Ignore quoted news headlines.
    text = re.sub("„[^”]*”", " ", text)
    for name in ("CNBC", "Yahoo Finance", "Stooq"):
        if name in text and name != provider:
            return True
    return provider == "CNBC" and "CNBC" not in text


def material_change(prev_analysis: dict | None, f: dict, now: datetime) -> tuple[bool, str]:
    if not isinstance(prev_analysis, dict) or not prev_analysis.get("facts_sig") or not prev_analysis.get("concrete"):
        return True, "brak poprzedniej konkretnej analizy"
    if prev_analysis.get("analysis_version") != ANALYSIS_VERSION:
        return True, "nowa wersja analizy"
    sig = prev_analysis.get("facts_sig") or {}
    try:
        age = (now - datetime.fromisoformat(prev_analysis.get("generated_at"))).total_seconds() / 60.0
    except Exception:
        age = 1e9
    if sig.get("trend") != f.get("trend"):
        return True, "zmiana tendencji"
    if sig.get("selected_news") is not None and sig.get("selected_news") != facts_sig(f).get("selected_news"):
        return True, "zmiana wybranej wiadomości"
    if sig.get("move_now") != f.get("move_now"):
        return True, "zmiana strzałki teraz"
    if sig.get("price_symbol") != f.get("price_symbol"):
        return True, "zmiana źródła ceny"
    if analysis_provider_changed(prev_analysis, f.get("price_provider")):
        return True, "zmiana dostawcy ceny"
    try:
        if sig.get("price") and abs(f["price"] - float(sig["price"])) / float(sig["price"]) * 100 >= 0.08:
            return True, "ruch ceny"
    except Exception:
        pass
    old_ids = set(sig.get("headline_ids") or [])
    if set(f.get("headline_ids_all") or []) - old_ids:
        return True, "nowa ważna wiadomość"
    if age >= 30:
        return True, "poprzednia analiza starsza niż 30 min"
    return False, "bez istotnych zmian"


def facts_sig(f: dict) -> dict:
    return dict(_facts_sig(f), **({"price_provider": f["price_provider"]} if f.get("price_provider") else {}))


def _facts_sig(f: dict) -> dict:
    return {"price": f.get("price"), "trend": f.get("trend"), "move_now": f.get("move_now"),
            "price_symbol": f.get("price_symbol"), "headline_ids": f.get("headline_ids_all") or [],
            "selected_news": [str(h.get("id") or h.get("title_pl")) for h in f.get("headlines") or []]
            + [str((f.get("latest_macro_actual") or {}).get("title_pl") or "")]}


_TYPOS = {"wzrosł": "wzrósł", "Wzrosł": "Wzrósł", "wzrosła ": "wzrosła ", "spadł ": "spadł "}


def fix_typos(text: str) -> str:
    import health_check
    text = health_check.normalize_text(text)
    for a, b in _TYPOS.items():
        text = re.sub(r"\b" + a.strip() + r"\b", b.strip(), text)
    return text


def strip_time_prefix(text: str) -> str:
    return re.sub(r"^\(\d{2}:\d{2}\)\s*", "", text or "")
