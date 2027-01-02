#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
US100 MARKET RADAR - backend (GitHub Actions, darmowy).

1. Pobiera dane NQ=F (kontrakt futures na Nasdaq 100, NIE cena XTB) - świece 15m i dzienne.
2. Liczy tendencję na 15m: EMA20, EMA50, RSI14, ATR14 -> WZROSTOWY / SPADKOWY / KONSOLIDACJA.
3. Pobiera newsy z darmowych kanałów RSS i usuwa duplikaty.
4. Tłumaczy i ocenia newsy przez Google AI Studio (Gemini). Brak klucza lub błąd -> tryb zapasowy (reguły).
5. Zapisuje docs/radar.json, docs/seen_ids.json i docs/index.html (podgląd WWW).
6. Wysyła push przez ntfy.sh dla nowych newsów z wpływem >= 4/5.

Zmienne środowiskowe:
  GEMINI_API_KEY  - darmowy klucz z Google AI Studio (opcjonalny)
  GEMINI_MODEL    - np. gemini-2.5-flash (opcjonalny; są też modele zapasowe)
  NTFY_TOPIC      - nazwa tematu ntfy (opcjonalna)
  NTFY_SERVER     - domyślnie https://ntfy.sh
  NTFY_TOKEN      - opcjonalny token ntfy (dla chronionych tematów)
  RADAR_DRY_RUN   - "1" = nie wysyłaj push i nie zapisuj seen_ids (testy)
"""
from __future__ import annotations

import base64
import hashlib
import copy
import html
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import news_filter
import analysis_concrete
import impact_scale
import macro_release
import news_consistency
import reference_close

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
RADAR_PATH = DOCS / "radar.json"
SEEN_PATH = DOCS / "seen_ids.json"
HISTORY_PATH = DOCS / "history.json"
HISTORY_KEEP_DAYS = 30
INDEX_PATH = DOCS / "index.html"

WARSAW = ZoneInfo("Europe/Warsaw")
NEW_YORK = ZoneInfo("America/New_York")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
FENCE = chr(96) * 3

MAX_NEWS = 20
PREMARKET_TITLE_PAT = re.compile(r"pre-?market|premarket|pre-bell|before the bell|premkt", re.I)
NOTIFY_MIN_IMPACT = 4
NOTIFY_MAX_AGE_H = 6
SEEN_KEEP_DAYS = 10

RSS_FEEDS = [
    ("FinancialJuice", "https://www.financialjuice.com/feed.ashx?xy=rss"),
    ("Investing.com Economy", "https://www.investing.com/rss/news_14.rss"),
    ("Investing.com Stocks", "https://www.investing.com/rss/news_25.rss"),
    ("CNBC Top News", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
    ("CNBC Markets", "https://www.cnbc.com/id/20910258/device/rss/rss.html"),
    ("CNBC Finance", "https://www.cnbc.com/id/10000664/device/rss/rss.html"),
    ("MarketWatch", "https://feeds.marketwatch.com/marketwatch/topstories/"),
    ("MarketWatch Bulletins", "https://feeds.content.dowjones.io/public/rss/mw_bulletins"),
    ("Yahoo Finance NDX", "https://finance.yahoo.com/rss/headline?s=%5ENDX"),
    ("Yahoo Finance QQQ", "https://finance.yahoo.com/rss/headline?s=QQQ"),
    ("Yahoo Finance NVDA", "https://finance.yahoo.com/rss/headline?s=NVDA"),
    ("Yahoo Finance AAPL", "https://finance.yahoo.com/rss/headline?s=AAPL"),
    ("Yahoo Finance MSFT", "https://finance.yahoo.com/rss/headline?s=MSFT"),
    ("Google News Nasdaq", "https://news.google.com/rss/search?q=(%22Nasdaq%20100%22%20OR%20%22stock%20futures%22%20OR%20%22Wall%20Street%22%20OR%20%22S%26P%20500%22)%20when%3A1d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Fed", "https://news.google.com/rss/search?q=%22Federal%20Reserve%22%20OR%20inflation%20OR%20%22Wall%20Street%22%20when%3A1d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Big Tech", "https://news.google.com/rss/search?q=(Nvidia%20OR%20Apple%20OR%20Microsoft)%20(shares%20OR%20stocks%20OR%20chips)%20when%3A1d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Geopolitics", "https://news.google.com/rss/search?q=(stocks%20OR%20markets%20OR%20futures)%20(tariffs%20OR%20sanctions%20OR%20attack%20OR%20war%20OR%20strike)%20when%3A1d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Shipping", "https://news.google.com/rss/search?q=%28Hormuz%20OR%20UKMTO%20OR%20%22Red%20Sea%22%20OR%20tanker%20OR%20tankers%29%20%28attack%20OR%20attacked%20OR%20explosion%20OR%20projectile%20OR%20mines%20OR%20seized%20OR%20closes%29%20when%3A1d&hl=en-US&gl=US&ceid=US:en"),
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml"),
]


def log(*args):
    print("[radar]", *args, flush=True)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def http_get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_post_json(url: str, payload: dict, headers: dict, timeout: int = 60) -> dict:
    data = json.dumps(payload).encode("utf-8")
    h = {"Content-Type": "application/json", "User-Agent": UA}
    h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, obj) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


# ----------------------------------------------------------------------------
# Formatowanie po polsku
# ----------------------------------------------------------------------------

def pl_number(x: float, decimals: int = 1) -> str:
    s = f"{x:,.{decimals}f}"  # "28,272.5"
    return s.replace(",", " ").replace(".", ",")


def pl_pct(x: float) -> str:
    sign = "+" if x > 0 else ("-" if x < 0 else "")
    return sign + f"{abs(x):.2f}".replace(".", ",") + "%"


def pl_time(dt: datetime) -> str:
    return dt.astimezone(WARSAW).strftime("%H:%M")


def pl_datetime_short(dt: datetime, ref: datetime) -> str:
    d = dt.astimezone(WARSAW)
    r = ref.astimezone(WARSAW)
    if d.date() == r.date():
        return d.strftime("%H:%M")
    return d.strftime("%d.%m %H:%M")


# ----------------------------------------------------------------------------
# 1. Dane rynkowe NQ=F
# ----------------------------------------------------------------------------

CME_FULL_HOLIDAYS = {
    "2026-01-01", "2026-04-03", "2026-12-25",
    "2027-01-01", "2027-03-26", "2027-12-24",
}
CME_EARLY_CLOSE = {  # wcześniejsze zamknięcie ok. 13:15 ET
    "2026-11-27", "2026-12-24",
    "2027-11-26",
    "2028-07-03", "2028-11-24",
}
# Święta federalne: CME kończy handel o 13:00 ET i wznawia o 18:00 ET (zgodnie z Androidem).
CME_EARLY_CLOSE_1300 = {
    "2026-01-19", "2026-02-16", "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26",
    "2027-01-18", "2027-02-15", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25",
    "2028-01-17", "2028-02-21", "2028-05-29", "2028-06-19", "2028-07-04", "2028-09-04", "2028-11-23",
}
NQ_DELAYED_LABEL = "US100 (NQ=F · opóźnienie ok. 10 min · nie XTB)"
NQ_CLOSED_LABEL = "US100 (NQ=F · ostatnie notowanie · nie XTB)"
NQ_CHANGE_REF = "vs poprzednie rozliczenie NQ=F"
NDX_CHANGE_REF = "vs zamknięcie ^NDX"
QQQ_CHANGE_REF = "zmiana QQQ vs zamknięcie QQQ"
NQ_SESSION_CHANGE_REF = "vs NQ=F na zamknięciu sesji USA"
NQ_STALE_MIN = 25.0  # Yahoo opóźnia NQ=F o ok. 10 min


def cme_daily_break(now: datetime) -> bool:
    """Codzienna przerwa techniczna CME 17:00-18:00 ET (23:00-00:00 PL zimą), od poniedziałku do czwartku.
    W piątek o 17:00 ET zaczyna się weekend, a w święta rynek jest zamknięty na cały dzień."""
    ny = now.astimezone(NEW_YORK)
    day = ny.strftime("%Y-%m-%d")
    if ny.weekday() > 3 or day in CME_FULL_HOLIDAYS:
        return False
    minutes = ny.hour * 60 + ny.minute
    if not (17 * 60 <= minutes < 18 * 60):
        return False
    if day in CME_EARLY_CLOSE and minutes >= 13 * 60 + 15:
        return False
    if day in CME_EARLY_CLOSE_1300:
        return False
    # Przed świętem (np. 31.12.2026) kontrakty nie wracają do handlu po godzinnej przerwie.
    if not schedule_open(ny.replace(hour=18, minute=0, second=0, microsecond=0)):
        return False
    return True


def market_status_label(market: dict, now: datetime) -> str:
    """Wersja 1.13: otwarte kontrakty z opóźnioną ceną mają status "OTWARTY", nie alarmowy."""
    if market.get("market_open"):
        if market.get("data_stale"):
            return "STARE DANE"
        if market.get("index_close_fallback"):
            return "OTWARTY"
        if market.get("symbol") == "NQ=F":
            return "OTWARTY"
        return "NA ŻYWO"
    if cme_daily_break(now):
        return "PRZERWA"
    return "ZAMKNIĘTY"


def futures_price_stale(now: datetime, last_trade: datetime | None) -> bool:
    """NQ=F z Yahoo ma ok. 10 min opóźnienia. Zaraz po otwarciu o 18:00 ET opóźniony kanał
    przez kilka minut pokazuje jeszcze ostatnie notowanie sprzed przerwy."""
    if not schedule_open(now):
        return False
    if last_trade is None:
        return True
    age_min = max(0.0, (now - last_trade).total_seconds() / 60.0)
    if age_min <= NQ_STALE_MIN:
        return False
    ny = now.astimezone(NEW_YORK)
    m = ny.hour * 60 + ny.minute
    if 18 * 60 <= m < 18 * 60 + 20:
        # Ostatnia chwila otwarcia przed bieżącą sesją; szukamy najwyżej 5 dni wstecz.
        opened = ny.replace(hour=18, minute=0, second=0, microsecond=0)
        probe = opened - timedelta(minutes=1)
        for _ in range(5 * 24 * 4):
            if schedule_open(probe):
                return last_trade < probe - timedelta(minutes=NQ_STALE_MIN)
            probe -= timedelta(minutes=15)
    return True


def schedule_open(now: datetime) -> bool:
    """Przybliżony harmonogram CME Globex dla kontraktów na indeksy (czas Nowy Jork)."""
    ny = now.astimezone(NEW_YORK)
    wd = ny.weekday()  # 0=pon ... 6=niedz
    minutes = ny.hour * 60 + ny.minute
    day = ny.strftime("%Y-%m-%d")
    if day in CME_FULL_HOLIDAYS:
        return False
    # Wieczorna sesja należy do następnego dnia handlowego (np. 31.12 przed Nowym Rokiem).
    if minutes >= 18 * 60 and (ny + timedelta(days=1)).strftime("%Y-%m-%d") in CME_FULL_HOLIDAYS:
        return False
    if wd == 5:
        return False
    if wd == 6 and minutes < 18 * 60:
        return False
    if wd == 4 and minutes >= 17 * 60:
        return False
    if 17 * 60 <= minutes < 18 * 60:
        return False  # codzienna przerwa 17:00-18:00 ET
    if day in CME_EARLY_CLOSE and minutes >= 13 * 60 + 15:
        return False
    if day in CME_EARLY_CLOSE_1300 and 13 * 60 <= minutes < 18 * 60:
        return False
    return True


def _positive(v):
    try:
        f = float(v)
        return f if math.isfinite(f) and f > 0 else None
    except (TypeError, ValueError):
        return None


def futures_reference(meta: dict, last_price: float, daily_prev: float | None, fallback: float) -> tuple[float, str]:
    """Poprzednie rozliczenie NQ=F podawane przez Yahoo (previousClose), z zapasowymi odniesieniami."""
    prev = _positive(meta.get("previousClose"))
    if prev:
        return prev, NQ_CHANGE_REF
    try:
        ch = meta.get("regularMarketChangePercent")
        if ch is not None and math.isfinite(float(ch)) and float(ch) > -100:
            derived = _positive(last_price / (1.0 + float(ch) / 100.0))
            if derived:
                return derived, NQ_CHANGE_REF
    except (TypeError, ValueError):
        pass
    if _positive(daily_prev):
        return float(daily_prev), "vs poprzednie zamknięcie NQ=F"
    return float(fallback), "vs wcześniejsze notowanie NQ=F"


def recover_stale_nq_meta(meta: dict, m15, now: datetime) -> dict:
    """Yahoo czasem zwraca HTTP 200 ze starym notowaniem NQ=F i poprzednim rozliczeniem.
    Sprawdź inne odpowiedzi tego samego Yahoo tylko wtedy, gdy główne notowanie jest stare."""
    if not schedule_open(now):
        return meta

    def quote(m):
        if not isinstance(m, dict):
            return None
        price = _positive(m.get("regularMarketPrice"))
        ts = _positive(m.get("regularMarketTime"))
        if not price or not ts:
            return None
        try:
            dt = datetime.fromtimestamp(int(ts), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
        if dt > now + timedelta(minutes=5):
            return None
        return dt

    current = quote(meta)
    behind_bars = False
    try:
        if current is not None and m15 is not None and len(m15):
            bar_time = m15.index[-1].to_pydatetime().astimezone(timezone.utc)
            if bar_time <= now and bar_time > current:
                behind_bars = True
    except Exception:
        pass

    if current is not None and not futures_price_stale(now, current) and not behind_bars:
        return meta

    candidates = [
        ("query2", "15m", "1d"),
        ("query1", "1m", "1d"),
        ("query2", "1m", "1d"),
        ("query1", "15m", "1d"),
    ]
    best = meta if current is not None else {}
    best_time = current
    for host, interval, range_ in candidates:
        url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/NQ=F"
               f"?interval={interval}&range={range_}&_t={int(time.time())}")
        try:
            alt = json.loads(http_get(url, timeout=8))["chart"]["result"][0]["meta"]
            dt = quote(alt)
        except Exception as e:  # noqa
            log("chart meta zapas błąd:", host, interval, e)
            continue
        if dt is None or futures_price_stale(now, dt):
            continue
        if best_time is not None and dt <= best_time:
            continue
        # Całe notowanie pochodzi z jednej odpowiedzi, razem z odniesieniem zmiany dziennej.
        if not _positive(alt.get("previousClose")):
            continue
        best, best_time = alt, dt
        log("Cena NQ=F: pobrano nowsze notowanie z zapasowej odpowiedzi Yahoo:", host, interval,
            pl_time(dt))
        return best
    return best if best else (meta if isinstance(meta, dict) else {})


def futures_fallback_age(market: dict, now: datetime) -> tuple[int | None, str]:
    import analysis_concrete as ac
    return ac.futures_age(market, now)


def fetch_market() -> dict:
    market = _fetch_market_any()
    if reference_close.enabled():
        reference_close.correct_futures_market(sys.modules[__name__], market)
    return market


def _fetch_market_any() -> dict:
    try:
        return _fetch_market_primary()
    except Exception as primary_error:  # noqa
        log("yfinance NQ=F niedostępne, używam zapasowego API wykresów:", primary_error)
        try:
            return _fetch_market_chart_fallback()
        except Exception as fallback_error:  # noqa
            log("Zapasowe API wykresów NQ=F niedostępne:", fallback_error)
            import futures_fallback
            market = futures_fallback.initial_fallback(sys.modules[__name__], now_utc())
            if market is not None:
                return market
            raise primary_error


def _fetch_market_chart_fallback() -> dict:
    chart = fetch_chart("NQ=F", "15m", "5d")
    frame = chart.get("frame")
    if frame is None or len(frame) < 60 or not chart.get("price"):
        raise RuntimeError("Brak zapasowych danych 15m NQ=F")
    now = now_utc()
    quote = dict(chart)
    # chartPreviousClose z zakresu 5d dotyczy początku całego zakresu.
    quote["prev_close"] = None
    try:
        intraday = fetch_chart("NQ=F", "1m", "1d")
        quote["prev_close"] = intraday.get("prev_close")
        if intraday.get("price") and intraday.get("time", 0) >= chart.get("time", 0):
            for k in ("price", "time", "day_high", "day_low"):
                quote[k] = intraday.get(k)
    except Exception as e:  # noqa
        log("Zapasowe API NQ=F 1m niedostępne:", e)
    price = float(quote["price"])
    last = datetime.fromtimestamp(int(quote.get("time") or chart["last_bar_time"]), tz=timezone.utc)
    prev = _positive(quote.get("prev_close"))
    ref = NQ_CHANGE_REF
    if not prev:
        prev = nq_cash_close_ref(frame, now)
        ref = NQ_SESSION_CHANGE_REF
    if not prev:
        raise RuntimeError("Brak poziomu odniesienia dla zapasowej ceny NQ=F")
    return {
        "m15": frame,
        "price": price,
        "prev_close": float(prev),
        "change_pct": (price - float(prev)) / float(prev) * 100.0,
        "change_reference": ref,
        "last_trade_time": last,
        "market_open": bool(schedule_open(now)),
        "data_stale": futures_price_stale(now, last),
        "day_high": quote.get("day_high"),
        "day_low": quote.get("day_low"),
        "fallback_fetch": True,
    }


def _fetch_market_primary() -> dict:
    import yfinance as yf

    t = yf.Ticker("NQ=F")
    m15 = None
    for _ in range(3):
        try:
            m15 = t.history(period="10d", interval="15m", auto_adjust=False)
            if m15 is not None and len(m15) > 60:
                break
        except Exception as e:  # noqa
            log("yfinance 15m błąd:", e)
        time.sleep(3)
    if m15 is None or len(m15) < 60:
        raise RuntimeError("Brak danych 15m NQ=F z Yahoo Finance")
    m15 = m15.dropna(subset=["Close"])

    daily = None
    try:
        daily = t.history(period="1mo", interval="1d", auto_adjust=False).dropna(subset=["Close"])
    except Exception as e:  # noqa
        log("yfinance 1d błąd:", e)

    meta = {}
    try:
        raw = http_get("https://query1.finance.yahoo.com/v8/finance/chart/NQ=F?interval=15m&range=1d")
        meta = json.loads(raw)["chart"]["result"][0]["meta"]
    except Exception as e:  # noqa
        log("chart meta błąd:", e)

    meta = recover_stale_nq_meta(meta, m15, now_utc())

    last_price = float(meta.get("regularMarketPrice") or m15["Close"].iloc[-1])
    if meta.get("regularMarketTime"):
        last_trade_time = datetime.fromtimestamp(int(meta["regularMarketTime"]), tz=timezone.utc)
    else:
        last_trade_time = m15.index[-1].to_pydatetime().astimezone(timezone.utc)

    prev_close = None
    if daily is not None and len(daily) >= 2:
        last_daily_date = daily.index[-1].date()
        last_trade_ny_date = last_trade_time.astimezone(NEW_YORK).date()
        if last_daily_date >= last_trade_ny_date:
            prev_close = float(daily["Close"].iloc[-2])
        else:
            prev_close = float(daily["Close"].iloc[-1])
    prev_close, change_reference = futures_reference(meta, last_price, prev_close, float(m15["Close"].iloc[0]))
    change_pct = (last_price - prev_close) / prev_close * 100.0 if prev_close else 0.0

    now = now_utc()
    sched_open = schedule_open(now)
    data_stale = futures_price_stale(now, last_trade_time)

    return {
        "m15": m15,
        "price": last_price,
        "prev_close": prev_close,
        "change_pct": change_pct,
        "change_reference": change_reference,
        "last_trade_time": last_trade_time,
        "market_open": bool(sched_open),
        "data_stale": data_stale,
        "day_high": meta.get("regularMarketDayHigh"),
        "day_low": meta.get("regularMarketDayLow"),
    }


# ----------------------------------------------------------------------------
# 2. Tendencja techniczna (15m)
# ----------------------------------------------------------------------------

def ema(series, span):
    return series.ewm(span=span, adjust=False).mean()


def rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, float("nan"))
    out = 100.0 - 100.0 / (1.0 + rs)
    return out.fillna(100.0)


def atr(df, period=14):
    import pandas as pd
    high, low, close = df["High"], df["Low"], df["Close"]
    prev = close.shift(1)
    tr = pd.concat([(high - low), (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()



TREND_NEUTRAL = "BRAK PRZEWAGI"


def guard_trend_status(status: str, ema20: float, ema50: float, close: float, rsi14: float, session_change_pct: float) -> str:
    """Wersja 1.10/1.14: nie pokazuj WZROSTOWY w wyraźnie spadkowy dzień tylko dlatego, że cena wyszła nad EMA20.

    - EMA20 < EMA50 i zmiana sesji <= -0,3%: WZROSTOWY najwyżej BRAK PRZEWAGI (odbicie w spadkowym dniu),
      a SPADKOWY, gdy cena wróciła pod EMA20 albo RSI <= 46.
    - EMA20 > EMA50 i zmiana sesji >= +0,3%: SPADKOWY najwyżej BRAK PRZEWAGI.
    - Ostry spadek: zmiana sesji <= -0,5% i cena pod EMA20 -> od razu SPADKOWY.
    """
    if status == "KONSOLIDACJA":
        status = TREND_NEUTRAL
    if ema20 < ema50 and session_change_pct <= -0.3 and status == "WZROSTOWY":
        status = "SPADKOWY" if (close < ema20 or rsi14 <= 46.0) else TREND_NEUTRAL
    if ema20 > ema50 and session_change_pct >= 0.3 and status == "SPADKOWY":
        status = TREND_NEUTRAL
    if session_change_pct <= -0.5 and close < ema20:
        status = "SPADKOWY"
    if session_change_pct >= 0.5 and close > ema20 and status == "SPADKOWY" and ema20 > ema50:
        status = TREND_NEUTRAL
    return status


def compute_trend(m15, session_change_pct: float = 0.0, live_price: float | None = None) -> dict:
    """Wersja 1.14: stabilna tendencja 15m z histerezą i potwierdzeniem (min. 2 kolejne świece 15m).
    Przy małym rozstępie EMA, RSI ok. 45-55 lub śladowej zmianie dziennej zwraca uczciwie BRAK PRZEWAGI."""
    m15 = m15.copy()
    for col in ("High", "Low", "Close"):
        m15[col] = m15[col].astype(float)
    if live_price is not None and live_price > 0 and len(m15) > 0:
        m15.iloc[-1, m15.columns.get_loc("Close")] = float(live_price)
        m15.iloc[-1, m15.columns.get_loc("High")] = max(float(m15["High"].iloc[-1]), float(live_price))
        m15.iloc[-1, m15.columns.get_loc("Low")] = min(float(m15["Low"].iloc[-1]), float(live_price))
    close = m15["Close"]
    e5 = ema(close, 5)
    e20 = ema(close, 20)
    e50 = ema(close, 50)
    r = rsi(close, 14)
    a = atr(m15, 14)

    n = len(m15)
    start = max(0, n - 30)
    state = TREND_NEUTRAL
    pending = None
    pending_count = 0

    for i in range(start, n):
        ci = float(close.iloc[i])
        v20i = float(e20.iloc[i])
        v50i = float(e50.iloc[i])
        vrsii = float(r.iloc[i])
        vatri = float(a.iloc[i])
        if math.isnan(vatri) or vatri <= 0:
            vatri = float((m15["High"] - m15["Low"]).iloc[max(0, i - 13): i + 1].mean())
        vatri = max(vatri, 0.25)
        slope20i = float(e20.iloc[i] - e20.iloc[max(0, i - 4)])
        gap_atri = (v20i - v50i) / vatri
        slope_atri = slope20i / vatri
        c_vs_ema20_atri = (ci - v20i) / vatri
        is_last = (i == n - 1)
        chg = float(session_change_pct) if is_last else 0.0

        cand_up = gap_atri >= 0.30 and ci >= v20i and vrsii >= 55.0 and slope_atri >= 0.0
        cand_down = gap_atri <= -0.30 and ci <= v20i and vrsii <= 45.0 and slope_atri <= 0.0
        if is_last:
            if abs(chg) < 0.15:
                cand_up = False
                cand_down = False
            if chg <= -0.15:
                cand_up = False
            if chg >= 0.15:
                cand_down = False

        sharp_down = (
            (c_vs_ema20_atri <= -0.70 and vrsii <= 42.0 and gap_atri <= 0.0 and (not is_last or chg <= -0.20))
            or (is_last and c_vs_ema20_atri <= -1.20 and vrsii <= 40.0 and chg <= -0.40)
            or (is_last and chg <= -0.50 and ci < v20i and vrsii <= 44.0)
        )
        sharp_up = (
            (c_vs_ema20_atri >= 0.70 and vrsii >= 58.0 and gap_atri >= 0.0 and (not is_last or chg >= 0.20))
            or (is_last and c_vs_ema20_atri >= 1.20 and vrsii >= 60.0 and chg >= 0.40 and gap_atri >= 0.0)
            or (is_last and chg >= 0.50 and ci > v20i and vrsii >= 56.0 and gap_atri >= 0.0)
        )

        if state == "WZROSTOWY":
            hold_up = gap_atri >= 0.15 and ci >= v20i - 0.15 * vatri and vrsii >= 48.0 and (not is_last or chg >= 0.10)
            if sharp_down:
                state, pending, pending_count = "SPADKOWY", None, 0
            elif not hold_up:
                state, pending, pending_count = TREND_NEUTRAL, None, 0
        elif state == "SPADKOWY":
            hold_down = gap_atri <= -0.15 and ci <= v20i + 0.15 * vatri and vrsii <= 52.0 and (not is_last or chg <= -0.10)
            if sharp_up:
                state, pending, pending_count = "WZROSTOWY", None, 0
            elif not hold_down:
                state, pending, pending_count = TREND_NEUTRAL, None, 0
        else:
            if sharp_down:
                state, pending, pending_count = "SPADKOWY", None, 0
            elif sharp_up:
                state, pending, pending_count = "WZROSTOWY", None, 0
            else:
                cand = "WZROSTOWY" if cand_up else ("SPADKOWY" if cand_down else None)
                if cand is None:
                    pending, pending_count = None, 0
                elif cand == pending:
                    pending_count += 1
                    if pending_count >= 2:
                        state, pending, pending_count = cand, None, 0
                else:
                    pending, pending_count = cand, 1

    c = float(close.iloc[-1])
    v5 = float(e5.iloc[-1])
    v20 = float(e20.iloc[-1])
    v50 = float(e50.iloc[-1])
    vrsi = float(r.iloc[-1])
    vatr = float(a.iloc[-1])
    if math.isnan(vatr) or vatr <= 0:
        vatr = float((m15["High"] - m15["Low"]).tail(14).mean())
    vatr = max(vatr, 0.25)
    slope20 = float(e20.iloc[-1] - e20.iloc[max(0, n - 5)])
    gap = v20 - v50
    gap_atr = gap / vatr

    status = guard_trend_status(state, v20, v50, c, vrsi, session_change_pct)
    confirmed = status in ("WZROSTOWY", "SPADKOWY")
    edge_strong = bool(
        confirmed
        and abs(gap_atr) >= 0.45
        and abs(vrsi - 50.0) >= 8.0
        and abs(float(session_change_pct)) >= 0.25
    )

    rel = ">" if gap > 0 else ("<" if gap < 0 else "=")
    detail = f"EMA20 {rel} EMA50 · RSI {vrsi:.0f}"
    strength = 50.0 if not confirmed else max(0.0, min(100.0, 50.0 + gap_atr * 25.0 + (vrsi - 50.0)))

    return {
        "status": status,
        "basis": "15m · EMA5/20/50 + RSI",
        "detail": detail,
        "ema5": round(v5, 2),
        "ema20": round(v20, 2),
        "ema50": round(v50, 2),
        "rsi14": round(vrsi, 1),
        "atr14": round(vatr, 2),
        "ema_gap_atr": round(gap_atr, 3),
        "ema20_slope_1h": round(slope20, 2),
        "close_15m": round(c, 2),
        "strength": round(strength),
        "confirmed": confirmed,
        "edge_strong": edge_strong,
        "interval": "15m",
    }


# ----------------------------------------------------------------------------
# 2b. Strzałka bieżącego ruchu "teraz" (wersja 1.10: świece 1m, ostatnie ok. 25 min, także bieżąca świeca)
# Ta sama logika co w aplikacji: CurrentMove.kt. Ogólna tendencja 15m pozostaje osobno.
# ----------------------------------------------------------------------------

MOVE_UP = "WZROSTOWY"
MOVE_DOWN = "SPADKOWY"
MOVE_FLAT = "KONSOLIDACJA"
MOVE_WINDOW = 25          # świece 1m, ok. 25 min
MOVE_MIN_BARS = 8
MOVE_BAR_SEC = 60
MOVE_SESSION_GAP_SEC = 2 * 3600
MOVE_CONFIRM_BARS = 3
MOVE_MIN_HOLD_BARS = 8   # ok. 8 min, żeby nie mrugała przy 1-2 świecach
MOVE_SHARP_PCT = 0.25    # ruch >= 0,25% w ostatnich 10 min zmienia strzałkę od razu
MOVE_SHARP_LOOKBACK_MIN = 10
MOVE_MIN_DIRECTION_RATIO = 0.40
MOVE_MIN_EFFICIENCY = 0.20
MOVE_MIN_SLOPE_RATIO = 0.35


def move_closed_only(bars: list, last_trade_sec: int) -> list:
    """Wersja 1.10: zostawia także bieżącą (tworzącą się) świecę, żeby nagły ruch był widoczny od razu."""
    by_t = {}
    for b in bars:
        t = int(b["t"])
        if t > 0:
            by_t[t] = b
    return [by_t[t] for t in sorted(by_t)]


def move_segment(bars: list) -> list:
    start = 0
    for i in range(1, len(bars)):
        if bars[i]["t"] - bars[i - 1]["t"] > MOVE_SESSION_GAP_SEC:
            start = i
    if len(bars) - start >= MOVE_MIN_BARS:
        return bars[start:]
    return bars


def move_raw_state(seg: list) -> str:
    hi = max(b["h"] for b in seg)
    lo = min(b["l"] for b in seg)
    rng = hi - lo
    if rng <= 0:
        return MOVE_FLAT
    net = seg[-1]["c"] - seg[0]["o"]
    path = sum(abs(seg[k]["c"] - seg[k - 1]["c"]) for k in range(1, len(seg)))
    eff = abs(net) / path if path > 0 else 0.0
    n = len(seg)
    mx = (n - 1) / 2.0
    my = sum(b["c"] for b in seg) / n
    num = sum((x - mx) * (seg[x]["c"] - my) for x in range(n))
    den = sum((x - mx) * (x - mx) for x in range(n))
    slope = num / den * (n - 1) if den > 0 else 0.0
    pos = (seg[-1]["c"] - lo) / rng
    if (abs(net) / rng >= MOVE_MIN_DIRECTION_RATIO and eff >= MOVE_MIN_EFFICIENCY
            and abs(slope) / rng >= MOVE_MIN_SLOPE_RATIO):
        if net > 0 and slope > 0 and pos >= 0.55:
            return MOVE_UP
        if net < 0 and slope < 0 and pos <= 0.45:
            return MOVE_DOWN
    return MOVE_FLAT


def move_change_pct(bars: list, i: int, minutes: int = MOVE_SHARP_LOOKBACK_MIN) -> float:
    """Zmiana ceny w % od świecy sprzed ok. `minutes` minut do świecy i."""
    t_ref = bars[i]["t"] - minutes * 60
    ref = None
    for k in range(i, -1, -1):
        if bars[k]["t"] <= t_ref:
            ref = bars[k]
            break
    if ref is None or ref["c"] <= 0:
        return 0.0
    return (bars[i]["c"] - ref["c"]) / ref["c"] * 100.0


def move_breakout(bars: list, i: int):
    return None


def compute_move_now(bars_in: list):
    """Strzałka 'teraz' na świecach 1m (włącznie z bieżącą). Odtwarza stan świeca po świecy."""
    bars = move_segment(move_closed_only(bars_in, 0))
    if len(bars) < MOVE_MIN_BARS:
        return None
    state = None
    pending = None
    pending_count = 0
    held = 999
    for i in range(len(bars)):
        if i + 1 < MOVE_MIN_BARS:
            continue
        seg = bars[max(0, i - MOVE_WINDOW + 1): i + 1]
        cand = move_raw_state(seg)
        sharp = move_change_pct(bars, i)
        override = False
        if sharp <= -MOVE_SHARP_PCT:
            cand = MOVE_DOWN
            override = True
        elif sharp >= MOVE_SHARP_PCT:
            cand = MOVE_UP
            override = True
        if state is None:
            state = cand
        elif cand == state:
            pending = None
            pending_count = 0
        else:
            if pending == cand:
                pending_count += 1
            else:
                pending = cand
                pending_count = 1
            need = 1 if override else MOVE_CONFIRM_BARS
            hold = 0 if override else MOVE_MIN_HOLD_BARS
            if pending_count >= need and held >= hold:
                state = cand
                pending = None
                pending_count = 0
                held = 0
        held += 1
    win = bars[max(0, len(bars) - MOVE_WINDOW):]
    return {
        "status": state or MOVE_FLAT,
        "label": "teraz",
        "basis": "1m · ostatnie 25 min",
        "bar_ts": int(bars[-1]["t"]),
        "range_high": round(max(b["h"] for b in win), 2),
        "range_low": round(min(b["l"] for b in win), 2),
    }


def fetch_bars_5m() -> list:
    raw = None
    last_err = None
    for host in ("query1", "query2"):
        try:
            raw = http_get(f"https://{host}.finance.yahoo.com/v8/finance/chart/NQ=F?interval=5m&range=5d&includePrePost=true")
            break
        except Exception as e:  # noqa
            last_err = e
    if raw is None:
        raise RuntimeError(f"Brak świec 5m NQ=F: {last_err}")
    res = json.loads(raw)["chart"]["result"][0]
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    bars = []
    for i, t in enumerate(ts):
        c = q["close"][i]
        if c is None:
            continue
        o = q["open"][i] if q["open"][i] is not None else c
        h = q["high"][i] if q["high"][i] is not None else c
        l = q["low"][i] if q["low"][i] is not None else c
        bars.append({"t": int(t), "o": float(o), "h": max(float(h), float(c)), "l": min(float(l), float(c)), "c": float(c)})
    return bars




# ----------------------------------------------------------------------------
# Wersja 1.10: źródła na żywo QQQ (pre-market, sesja, after-hours) i ^NDX (sesja USA).
# NQ=F z Yahoo ma ok. 10 min opóźnienia, więc zostaje tylko ceną w pre-markecie i zapasem w nocy.
# ----------------------------------------------------------------------------

QQQ_FRESH_SEC = 5 * 60
NDX_FRESH_SEC = 3 * 60


def fetch_chart(symbol: str, interval: str, range_: str) -> dict:
    last_err = None
    sym = urllib.parse.quote(symbol, safe="")
    res = None
    for host in ("query1", "query2"):
        try:
            raw = http_get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}?interval={interval}&range={range_}&includePrePost=true")
            candidate = json.loads(raw)["chart"]["result"][0]
            if not isinstance(candidate, dict):
                raise ValueError("niepoprawna odpowiedź Yahoo")
            meta = candidate.get("meta") or {}
            got = meta.get("symbol")
            if got and str(got).upper() != symbol.upper():
                raise ValueError(f"Yahoo zwróciło inny instrument: {got} zamiast {symbol}")
            q = candidate["indicators"]["quote"][0]
            if not isinstance(q, dict) or not isinstance(q.get("close"), list):
                raise ValueError("brak notowań w odpowiedzi Yahoo")
            res = candidate
            break
        except Exception as e:  # noqa
            last_err = e
    if res is None:
        raise RuntimeError(f"Brak danych {symbol} {interval}: {last_err}")
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    by_time = {}
    now_ts = now_utc().timestamp()

    def val(key, i):
        arr = q.get(key) or []
        return _positive(arr[i]) if i < len(arr) else None

    for i, t in enumerate(ts):
        c = val("close", i)
        if c is None:
            continue
        try:
            ti = int(t)
        except (TypeError, ValueError, OverflowError):
            continue
        if ti <= 0 or ti > now_ts + 300:
            continue
        o = val("open", i) or c
        h = val("high", i) or c
        l = val("low", i) or c
        by_time[ti] = {"t": ti, "o": o, "h": max(h, c), "l": min(l, c), "c": c}
    bars = [by_time[k] for k in sorted(by_time)]
    rows = [(datetime.fromtimestamp(b["t"], tz=timezone.utc), b["o"], b["h"], b["l"], b["c"]) for b in bars]
    meta = res.get("meta") or {}
    price = _positive(meta.get("regularMarketPrice"))
    stamp = _positive(meta.get("regularMarketTime"))
    tsec = int(stamp) if stamp and stamp <= now_ts + 300 else None
    if price is None and bars:
        price = bars[-1]["c"]
        tsec = bars[-1]["t"]
    if not tsec and bars:
        tsec = bars[-1]["t"]
    prev = _positive(meta.get("previousClose")) or _positive(meta.get("chartPreviousClose"))
    change = None
    if price and prev:
        change = (float(price) - float(prev)) / float(prev) * 100.0
    if meta.get("regularMarketChangePercent") is not None and interval == "1d":
        try:
            v = float(meta["regularMarketChangePercent"])
            if math.isfinite(v):
                change = v
        except (TypeError, ValueError):
            pass
    frame = None
    if rows:
        import pandas as pd
        frame = pd.DataFrame(rows, columns=["t", "Open", "High", "Low", "Close"]).set_index("t")
    chart = {
        "symbol": symbol,
        "bars": bars,
        "frame": frame,
        "price": float(price) if price else None,
        "time": int(tsec) if tsec else 0,
        "prev_close": float(prev) if prev else None,
        "change_pct": change,
        "day_high": _positive(meta.get("regularMarketDayHigh")),
        "day_low": _positive(meta.get("regularMarketDayLow")),
        # wersja 1.11: ostatnia świeca (także pre-market / after-hours); regularMarketTime QQQ stoi na zamknięciu sesji
        "last_bar_time": int(bars[-1]["t"]) if bars else 0,
        "last_bar_price": float(bars[-1]["c"]) if bars else None,
        "fullday_price": _positive(meta.get("fulldayPrice")),
    }
    return reference_close.correct_chart(sys.modules[__name__], chart)


def chart_age_sec(chart: dict | None, now: datetime) -> float:
    if not chart or not chart.get("time"):
        return 1e9
    age = now.timestamp() - float(chart["time"])
    return 1e9 if age < -300 else max(0.0, age)


def bar_age_sec(chart: dict | None, now: datetime) -> float:
    """Wiek ostatniej świecy (działa też w pre-markecie i po sesji, gdy regularMarketTime stoi)."""
    if not chart or not chart.get("last_bar_time"):
        return 1e9
    age = now.timestamp() - float(chart["last_bar_time"])
    return 1e9 if age < -300 else max(0.0, age)


US_CASH_HOLIDAYS = {
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03",
    "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05",
    "2027-09-06", "2027-11-25", "2027-12-24",
    "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19", "2028-07-04",
    "2028-09-04", "2028-11-23", "2028-12-25",
}
US_CASH_EARLY_CLOSE = {"2026-11-27", "2026-12-24", "2027-11-26", "2028-07-03", "2028-11-24"}  # zamknięcie 13:00 ET


def us_session_phase(now: datetime) -> str:
    """Wersja 1.11: faza sesji akcji USA według czasu Nowy Jork (poprawnie przy zmianie czasu).

    "regular"    09:30-16:00 ET (15:30-22:00 PL zimą) -> ^NDX na żywo
    "pre"        04:00-09:30 ET (10:00-15:30 PL)      -> QQQ na żywo (także o 15:25 PL)
    "post"       16:00-20:00 ET (22:00-02:00 PL)      -> QQQ na żywo
    "overnight"  pozostałe godziny dnia sesyjnego     -> NQ=F
    "closed_day" weekend lub święto                   -> NQ=F
    """
    ny = now.astimezone(NEW_YORK)
    day = ny.strftime("%Y-%m-%d")
    if ny.weekday() >= 5 or day in US_CASH_HOLIDAYS:
        return "closed_day"
    m = ny.hour * 60 + ny.minute
    close_m = 13 * 60 if day in US_CASH_EARLY_CLOSE else 16 * 60
    if 4 * 60 <= m < 9 * 60 + 30:
        return "pre"
    if 9 * 60 + 30 <= m < close_m:
        return "regular"
    if close_m <= m < 20 * 60:
        return "post"
    return "overnight"


def choose_live_sources(qqq: dict | None, ndx: dict | None, now: datetime) -> dict:
    """Zwraca źródło trendu/strzałki i źródło wyświetlanej ceny.

    Wersja 1.13: wybór według fazy sesji (czas Nowy Jork); świeżość QQQ według ostatniej świecy 1m,
    bo regularMarketTime QQQ zatrzymuje się na 16:00 ET (zamknięcie), także w after-hours.
    """
    phase = us_session_phase(now)
    qqq_live = qqq is not None and bar_age_sec(qqq, now) <= QQQ_FRESH_SEC + 3 * 60
    ndx_live = ndx is not None and bool(ndx.get("price")) and (
        chart_age_sec(ndx, now) <= NDX_FRESH_SEC + 2 * 60 or bar_age_sec(ndx, now) <= NDX_FRESH_SEC + 2 * 60)
    if phase == "regular":
        if ndx_live:
            return {"trend": "^NDX", "price": "^NDX", "qqq_live": qqq_live, "ndx_live": True, "phase": phase}
        if qqq_live:
            return {"trend": "QQQ", "price": "NQ=F", "qqq_live": True, "ndx_live": False, "phase": phase}
        return {"trend": "NQ=F", "price": "NQ=F", "qqq_live": False, "ndx_live": False, "phase": phase}
    # Wersja 1.13: poza sesją USA cena to zawsze NQ=F (także 16:00-17:00 ET i po 18:00 ET).
    # W przerwie, weekend i święta zostaje ostatnie notowanie NQ=F.
    if phase in ("pre", "post") and qqq_live:
        return {"trend": "QQQ", "price": "NQ=F", "qqq_live": True, "ndx_live": False, "phase": phase}
    return {"trend": "NQ=F", "price": "NQ=F", "qqq_live": False, "ndx_live": False, "phase": phase}

# ----------------------------------------------------------------------------
# 3. Newsy RSS
# ----------------------------------------------------------------------------

def strip_html(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def parse_date(s):
    if not s:
        return None
    s = s.strip()
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def parse_feed(source: str, xml_bytes: bytes) -> list:
    items = []
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        txt = xml_bytes.decode("utf-8", errors="ignore")
        start = txt.find("<")
        try:
            root = ET.fromstring(txt[start:].encode("utf-8"))
        except Exception:
            return items
    for el in root.iter():
        if local(el.tag) not in ("item", "entry"):
            continue
        title = link = desc = date = None
        item_source = source
        for ch in el:
            cn = local(ch.tag)
            if cn == "title" and ch.text:
                title = strip_html(ch.text)
            elif cn == "link":
                if ch.text and ch.text.strip():
                    link = ch.text.strip()
                elif ch.get("href"):
                    link = ch.get("href")
            elif cn in ("description", "summary", "content") and not desc:
                desc = strip_html(ch.text or "".join(ch.itertext()))
            elif cn in ("pubDate", "published", "updated", "date") and ch.text and not date:
                date = ch.text
        if not title or not link:
            continue
        if source == "FinancialJuice":
            title = news_filter.strip_wire_prefix(title)
            if not title:
                continue
        if item_source.startswith("Google News") and " - " in title:
            head, _, tail = title.rpartition(" - ")
            if head and len(tail) < 40:
                title = head.strip()
                item_source = item_source + " / " + tail.strip()
        items.append({
            "source": item_source,
            "title": title,
            "url": link,
            "desc": (desc or "")[:400],
            "published": parse_date(date),
        })
    return items


def norm_url(u: str) -> str:
    try:
        p = urllib.parse.urlsplit(u)
        return (p.netloc.lower().replace("www.", "") + p.path.rstrip("/")).lower()
    except Exception:
        return u.lower()


def norm_title(t: str) -> str:
    t = t.lower()
    t = re.sub(r"[^a-z0-9ąćęłńóśźż ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def item_id(it: dict) -> str:
    key = norm_title(it["title"]) or norm_url(it["url"])
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


RELEVANCE = [
    (5, r"\bnasdaq\b|\bndx\b|\bqqq\b"),
    (4, r"\bnvidia\b|\bnvda\b|\bapple\b|\baapl\b|\bmicrosoft\b|\bmsft\b|\balphabet\b|\bgoogle\b|\bamazon\b|\bmeta\b|\btesla\b|\bspacex\b|\bopenai\b|\banthropic\b|\bbroadcom\b|\bamd\b|\bmicron\b"),
    (4, r"\bfed\b|federal reserve|\bpowell\b|\bfomc\b|interest rates?|rate (cut|hike)s?"),
    (4, r"\bcpi\b|inflation|\bpce\b|payrolls?|jobs report|unemployment|\bgdp\b|\bpmi\b|retail sales|jobless claims"),
    (3, r"\bstocks?\b|wall street|s&p 500|futures|\btech\b|technology|semiconductor|chips?\b|\bai\b|artificial intelligence"),
    (3, r"tariffs?|trade war|china|trump|treasury|yields?|bond|dollar"),
    (2, r"earnings|shares|market|investor|economy|economic"),
]
NOISE = r"\b(recipe|horoscope|celebrity|nfl|nba|movie|travel|credit card|best savings|personal finance|retirement|moneyist|secret santa|dividend|declares)\b"
CLICKBAIT = r"(history says|if a crash|usually costs|analytics: price dynamics|historical data for|price dynamics|quarterly returns|stock forum|i asked chatgpt|according to wall street|what to expect|\b(?!20\d{2}\b)\d+ (\w+ ){0,3}stocks\b|stocks to|bargain|better buy|stock forum|buy ratings|moats|upside|growth stock|reasons why|could surge|could rally|analysts think|analysts believe|takeaways|i'm buying|i’d add|i'd add|favorite stock|momentum stock|incredible|should you buy|prediction:|\bstocks? to (buy|watch|own)|reasons to buy|best \d+ stocks|in \d+ years|what a \$|here.s what|is .* fully valued|could grow into|price target|according to history|opinion:|forget |\?$)"
SOURCE_BONUS = {
    "Investing.com": 4,
    "CNBC": 3,
    "MarketWatch Bulletins": 3,
    "Google News": 2,
    "Federal Reserve": 1,
    # wersja 1.9: szybkie depesze; premię dostają tylko te, które przeszły filtr istotności (niżej)
    "FinancialJuice": 0,
}


def relevance(it: dict) -> int:
    text = (it["title"] + " " + it.get("desc", "")).lower()
    score = 0
    for w, pat in RELEVANCE:
        if re.search(pat, text):
            score += w
    for prefix, bonus in SOURCE_BONUS.items():
        if it["source"].startswith(prefix):
            score += bonus
            break
    if it["source"].startswith("Yahoo Finance"):
        score -= 1
    score += 3 * driver_score(it)
    if re.search(CLICKBAIT, it["title"].lower()):
        score -= 6
    if is_evergreen(it["title"]):
        score -= 10
    if re.search(NOISE, text):
        score -= 8
    if it["source"] == "Federal Reserve" and re.search(r"enforcement action|invites comment|fixed-dollar", text):
        score -= 8
    if re.search(r"stocks (lower|higher) at close of trade|israel|turkey|morocco|sensex|nifty|kospi", it["title"].lower()):
        score -= 6
    return score


# Wszystkie warianty nagłówków, także usunięte przy łączeniu kanałów.
# Telefon dopasowuje blokady do dokładnego tekstu, dlatego trzeba znać jego wersję.
PHONE_FEED_VARIANTS = []
PHONE_UA = ("Mozilla/5.0 (Linux; Android 14; Mobile) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36")


def phone_feed_variants(source, data, items):
    out = [dict(it) for it in items]
    if not source.startswith("Google News"):
        return out
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, TypeError, ValueError):
        try:
            txt = data.decode("utf-8", errors="ignore")
            root = ET.fromstring(txt[txt.find("<"):])
        except Exception:
            return out
    for el in root.iter():
        if el.tag.split("}")[-1] not in ("item", "entry"):
            continue
        fields = {}
        for ch in el:
            name = ch.tag.split("}")[-1]
            if name not in fields and ch.text:
                fields[name] = ch.text
        original = strip_html(fields.get("title") or "")
        stamp = parse_date(fields.get("pubDate") or fields.get("published") or fields.get("date"))
        if not original or stamp is None:
            continue
        titles = {original}
        idx = original.rfind(" - ")
        if idx > 10 and len(original) - idx < 45:
            titles.add(original[:idx].strip())
        for t in titles:
            out.append({"source": source, "title": t, "url": fields.get("link") or "",
                        "published": stamp})
    unique = {}
    for it in out:
        unique.setdefault(it.get("title"), it)
    return list(unique.values())


def refresh_phone_feed_variants():
    """Google News zwraca zmienne zestawy nagłówków; pobierz końcowy zestaw dla telefonu."""
    feeds = [(source, url) for source, url in RSS_FEEDS if source.startswith("Google News")]

    def one(pair):
        source, url = pair
        try:
            req = urllib.request.Request(url, headers={"User-Agent": PHONE_UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = resp.read()
            return phone_feed_variants(source, data, parse_feed(source, data))
        except Exception as e:
            log("Kanał telefonu: końcowe pobranie nieudane:", source, type(e).__name__)
            return []

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as pool:
        return [it for batch in pool.map(one, feeds) for it in batch]


FALLBACK_NEWS_FEEDS = [
    ("CNBC World", "https://www.cnbc.com/id/100727362/device/rss/rss.html"),
    ("Google News Wires", "https://news.google.com/rss/search?" + urllib.parse.urlencode({
        "q": "(site:reuters.com OR site:apnews.com OR site:bloomberg.com) "
             "(Iran OR tariffs OR Fed OR \"Federal Reserve\" OR stocks OR oil OR ceasefire OR Nvidia OR sanctions) when:1d",
        "hl": "en-US", "gl": "US", "ceid": "US:en"})),
]


def feed_closed_notice(it: dict) -> bool:
    t = str(it.get("title") or "")
    return bool(re.search(
        r"\b(?:this\s+)?(?:rss\s+)?feed\s+(?:has\s+(?:been\s+)?closed|is\s+(?:closed|discontinued)|"
        r"has\s+been\s+(?:discontinued|retired)|is\s+no\s+longer\s+available)\b", t, re.I))


def fetch_news():
    all_items = []
    status = []
    PHONE_FEED_VARIANTS.clear()
    variants = []
    def _one(pair):
        source, url = pair
        try:
            data = http_get(url, timeout=12)
            items = parse_feed(source, data)
            closed = any(feed_closed_notice(it) for it in items)
            if closed:
                items = [it for it in items if not feed_closed_notice(it)]
            variants.extend(phone_feed_variants(source, data, items))
            if closed:
                return source, items, f"{source}: BLAD RSS zamknięty"
            return source, items, f"{source}: {len(items)}"
        except Exception as e:  # noqa
            return source, [], f"{source}: BLAD {type(e).__name__}"

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as pool:
        for source, items, st in pool.map(_one, RSS_FEEDS):
            status.append(st)
            all_items.extend(items)
        fj = next((i for i, st in enumerate(status) if st.startswith("FinancialJuice: BLAD")), None)
        if fj is not None:
            working = 0
            for source, items, st in pool.map(_one, FALLBACK_NEWS_FEEDS):
                if "BLAD" not in st and items:
                    working += 1
                # Źródła zastępcze mają dostarczać przede wszystkim ważne wydarzenia,
                # bez dodatkowych wiadomości o niskiej wadze.
                filtered = []
                for it in items:
                    if source.startswith("Google News") and not news_filter.is_major_wire(it):
                        continue
                    scored = impact_scale.base_score({
                        "title_original": it["title"], "source": it["source"],
                        "impact": news_filter.classify(it["title"]).get("impact", 0)})
                    if int(scored[0] or 0) >= 4:
                        filtered.append(it)
                items = filtered
                status.append(st)
                all_items.extend(items)
            if working:
                reason = "RSS zamknięty" if "zamknięty" in status[fj] else "brak odpowiedzi"
                status[fj] = f"FinancialJuice: 0 ({reason}; źródła zastępcze aktywne)"
    now = now_utc()
    seen_urls, seen_titles = set(), set()
    uniq = []
    for it in all_items:
        if it["published"] is None:
            it["published"] = now
            it["published_missing"] = True
        age_h = (now - it["published"]).total_seconds() / 3600.0
        if age_h > 72 or age_h < -2:
            continue
        nu, nt = norm_url(it["url"]), norm_title(it["title"])
        if nu in seen_urls or nt in seen_titles or len(nt) < 8:
            if len(nt) >= 8 and news_filter.is_major_wire(it):
                for idx, previous in enumerate(uniq):
                    if norm_title(previous["title"]) == nt and news_filter.is_aggregator(previous):
                        it["id"] = item_id(it)
                        it["relevance"] = relevance(it)
                        it["age_h"] = age_h
                        if previous["published"] < it["published"] and not previous.get("published_missing"):
                            it["published"] = previous["published"]
                            it["age_h"] = (now - it["published"]).total_seconds() / 3600.0
                        uniq[idx] = it
                        seen_urls.add(nu)
                        break
            continue
        seen_urls.add(nu)
        seen_titles.add(nt)
        it["id"] = item_id(it)
        it["relevance"] = relevance(it)
        it["age_h"] = age_h
        uniq.append(it)
    PHONE_FEED_VARIANTS.extend(
        it for it in variants
        if it.get("published") is not None
        and -2 <= (now - it["published"]).total_seconds() / 3600 <= 36)
    return uniq, status


# ----------------------------------------------------------------------------
# Wersja 1.6.1: wojskowe "strike" w tłumaczeniu maszynowym oraz podobne nagłówki
# ----------------------------------------------------------------------------

_STRIKE_PLACES = (
    "cuba|havana|iran|tehran|israel|gaza|lebanon|beirut|syria|damascus|yemen|houthi|houthis|iraq|baghdad|ukraine|kyiv|kiev|"
    "russia|moscow|taiwan|venezuela|caracas|korea|afghanistan|pakistan|india|libya|sudan|somalia|qatar|saudi|targets|target|"
    "sites|site|facilities|facility|bases|base|positions|ships|vessels|refinery|nuclear|port|capital|rebels|militants|forces|"
    "troops|infrastructure"
)
_STRIKE_COUNTRIES = _STRIKE_PLACES.split("|targets")[0]
_STRIKE_ACTORS = r"u\.?s\.?|us|american|israeli|russian|ukrainian|iranian|military|drone|missile|air|precision|retaliatory|deadly|joint"
_LABOR_STRIKE_PAT = re.compile(
    r"(\bworkers?\b|\bunions?\b|\blabou?r\b|\bemployees\b|walkout|\bwages?\b|\bpay\b|pickett?|\bcontract\b|industrial action|"
    r"\bon strike\b|strike action|\bstriking\b|\bstrikes? over\b|teachers|pilots|nurses|dockworkers|autoworkers|\buaw\b|teamsters|"
    r"\brail\w*|\bwriters\b|\bactors\b|\bstaff\b|\bjobs? action\b|general strike|nationwide strike|strike vote|threaten(s|ed)? to strike|plan(s|ned)? to strike)",
    re.I,
)
_MILITARY_WORD_PAT = re.compile(
    r"(\bmilitary\b|\bmissile|\bdrones?\b|\bairstrikes?\b|air strikes?|\battack|\bwar\b|\bnavy\b|pentagon|\bbombs?\b|\btroops\b|\barmy\b|retaliat)",
    re.I,
)
_PLACE_STRIKE_PAT = re.compile(r"\b(" + _STRIKE_PLACES + r")\s+(strikes?|struck)\b", re.I)
_STRIKE_ON_PLACE_PAT = re.compile(r"\b(strikes?|struck)\s+(on|against)\s+(the\s+)?(" + _STRIKE_PLACES + r")\b", re.I)
_ACTOR_STRIKE_PAT = re.compile(r"\b(" + _STRIKE_ACTORS + r")\s+(strikes?|struck)\b", re.I)
_STRUCK_PLACE_PAT = re.compile(r"\bstruck\s+(the\s+)?(" + _STRIKE_PLACES + r")\b", re.I)
_AIRSTRIKE_PAT = re.compile(r"\bair[ -]?strikes?\b", re.I)


def is_military_strike(text: str) -> bool:
    """Czy 'strike' w tekście oznacza uderzenie wojskowe (a nie strajk pracowniczy)."""
    t = (text or "").lower()
    if not re.search(r"\b(strikes?|struck|airstrikes?)\b", t):
        return False
    if _AIRSTRIKE_PAT.search(t):
        return True
    anchored = bool(_PLACE_STRIKE_PAT.search(t) or _STRIKE_ON_PLACE_PAT.search(t) or _ACTOR_STRIKE_PAT.search(t)
                    or _STRUCK_PLACE_PAT.search(t))
    # wersja 1.11: kontekst geopolityczny (kraj, wojsko, Kongres przed atakiem) ma pierwszeństwo przed słowami o strajku pracowniczym
    geo_context = bool(re.search(r"\b(" + _STRIKE_COUNTRIES + r")\b", t) or _MILITARY_WORD_PAT.search(t)
                       or _GEO_STRIKE_CONTEXT_PAT.search(t))
    if anchored:
        return True
    if geo_context:
        if _LABOR_STRIKE_PAT.search(t) and not _MILITARY_WORD_PAT.search(t):
            return False
        return True
    return False


_GEO_STRIKE_CONTEXT_PAT = re.compile(
    r"(before (the )?strikes|after (the )?strikes|more (us |u\.s\. )?strikes|strikes were|further strikes|new strikes|"
    r"congress\w* .{0,40}strikes|strikes? against|military strike|precision strike)",
    re.I,
)


def _keep_case(original: str, replacement: str) -> str:
    return replacement[:1].upper() + replacement[1:] if original[:1].isupper() else replacement


def prepare_for_translation(text: str) -> str:
    """Tekst dla tłumacza: doprecyzowanie pojęć finansowych i militarnych."""
    import news_quality_evening
    prepared = news_quality_evening.prepare(text)
    if not is_military_strike(text):
        return prepared
    s = re.sub(r"\bair[ -]?strikes\b", "air attacks", prepared, flags=re.I)
    s = re.sub(r"\bair[ -]?strike\b", "air attack", s, flags=re.I)
    s = re.sub(r"\bstrikes\b", lambda m: _keep_case(m.group(0), "attacks"), s, flags=re.I)
    s = re.sub(r"\bstrike\b", lambda m: _keep_case(m.group(0), "attack"), s, flags=re.I)
    s = re.sub(r"\bstruck\b", lambda m: _keep_case(m.group(0), "attacked"), s, flags=re.I)
    return s




_STRAJK_FORMS = [
    ("strajkami", "atakami"), ("strajkach", "atakach"), ("strajkiem", "atakiem"), ("strajków", "ataków"),
    ("strajkom", "atakom"), ("strajku", "ataku"), ("strajki", "ataki"), ("strajk", "atak"),
]


_PL_GEO_PAT = re.compile(
    r"\b(kub[aiyęą]?|kubań\w*|iran\w*|izrael\w*|gaz[aęyie]|ukrain\w*|rosj\w*|rosyj\w*|tajwan\w*|"
    r"wenezuel\w*|jemen\w*|syri\w*|liban\w*|irak\w*)\b",
    re.I,
)
_PL_LABOR_PAT = re.compile(
    r"(pracown|związk|zwiazk|wynagrodz|\bpłac|protest pracown|strajk\w* (generaln|pracownicz)|związki zawodowe)",
    re.I,
)


def fix_military_strike_pl(original: str, polish: str) -> str:
    """Poprawia polskie tłumaczenie, jeśli wojskowe 'strike' zostało przetłumaczone jako 'strajk'.

    Wersja 1.10: także liczba mnoga 'strajki'/'strajków' w kontekście geopolitycznym (np. 'strajki w sprawie Kuby'),
    nawet gdy brak oryginalnego angielskiego tytułu.
    """
    if not polish or "strajk" not in polish.lower():
        return polish
    orig = original or ""
    military = bool(orig) and is_military_strike(orig)
    geo_pl = bool(_PL_GEO_PAT.search(polish)) and not _PL_LABOR_PAT.search(polish)
    # wersja 1.11: "przed strajkami" w depeszy o ataku bez nazwy kraju - kontekst militarny w oryginale
    geo_orig = bool(orig) and bool(_GEO_STRIKE_CONTEXT_PAT.search(orig)) and not _PL_LABOR_PAT.search(polish)
    if orig and _LABOR_STRIKE_PAT.search(orig) and not military and not geo_pl and not geo_orig:
        return polish
    if not military and not geo_pl and not geo_orig:
        return polish
    s = polish
    for bad, good in _STRAJK_FORMS:
        s = re.sub(r"\b" + bad + r"\b", lambda m, g=good: _keep_case(m.group(0), g), s, flags=re.I)
    return s


_EVENT_STOP = set(
    "the a an of to in on after as and for with from by at is are was were be been that this its it their about into over up "
    "down nearly almost today says said say stock stocks future futures market markets nasdaq dow jones wall street share shares "
    "investor investors trader traders premarket pre index indices us american trading week session open close fall falls falling "
    "fell drop drops slide slides sliding lower higher gain gains rise rises rising extend extends loss losses weigh weighs hit hits "
    "sentiment jitters worries worry falter falters deepen deepens unsettle unsettles amid following statement announces announced "
    "launch launches than more how why what will could can may new news live update updates report reports exclusive dec december "
    "day morning ahead before while but not has have had his her who which when off out all top big here you your".split()
)
_EVENT_SYNONYMS = {
    "struck": "strike", "strikes": "strike", "attack": "strike", "attacks": "strike", "attacked": "strike",
    "airstrike": "strike", "airstrikes": "strike", "tension": "strike", "tensions": "strike",
    "havana": "cuba", "cuban": "cuba", "curbs": "curb", "restrictions": "curb", "restriction": "curb",
    "controls": "curb", "chips": "chip",
    # wersja 1.12: "biggest enemy" i "most dangerous enemy" to ten sam cytat Trumpa o Fed
    "biggest": "dangerou", "greatest": "dangerou",
}
_GEO_ANCHORS = {
    "cuba", "iran", "israel", "gaza", "lebanon", "syria", "yemen", "houthi", "iraq", "ukraine", "russia", "taiwan",
    "venezuela", "korea", "afghanistan", "pakistan", "india", "libya", "sudan", "somalia", "qatar", "saudi", "greenland",
    "canada", "mexico", "europe",
}
_MILITARY_FAMILY = {"strike", "military", "missile", "drone", "war", "invasion", "bomb", "bombing", "retaliation"}
_PL_EVENT_SYNONYMS = {
    "kubę": "cuba", "kuby": "cuba", "kubie": "cuba", "kuba": "cuba", "kubą": "cuba", "hawanie": "cuba",
    "atak": "strike", "ataku": "strike", "ataki": "strike", "ataków": "strike", "uderzenie": "strike",
    "uderzeniu": "strike", "uderzenia": "strike", "uderzył": "strike", "uderzyły": "strike", "strajk": "strike",
    "strajku": "strike", "strajkiem": "strike", "napięcia": "strike",
}
EVENT_WINDOW_H = 18.0


def event_keywords(title: str) -> set:
    t = (title or "").lower().replace("’", "'")
    t = t.replace("u.s.", "us").replace("air strike", "airstrike").replace("air-strike", "airstrike")
    out = set()
    for raw in re.findall(r"[a-ząćęłńóśźż]+", t):
        w = _PL_EVENT_SYNONYMS.get(raw, raw)
        w = _EVENT_SYNONYMS.get(w, w)
        if w in _EVENT_STOP or len(w) < 3:
            continue
        if len(w) > 4 and w.endswith("s") and w.isascii() and not w.endswith("ss"):
            w = w[:-1]
        w = _EVENT_SYNONYMS.get(w, w)
        if w in _EVENT_STOP:
            continue
        out.add(w)
    return out


def same_event(a: str, b: str) -> bool:
    """Czy dwa nagłówki opisują to samo wydarzenie (na podstawie słów kluczowych)."""
    ka, kb = event_keywords(a), event_keywords(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    ga = {w for w in ka if w in _GEO_ANCHORS}
    gb = {w for w in kb if w in _GEO_ANCHORS}
    # różne miejsca albo miejsce tylko w jednym nagłówku: nie łączymy (np. atak na Kubę vs ograniczenia chipów)
    inter = ka & kb
    # to samo miejsce + to samo działanie wojskowe (np. Kuba + atak), nawet jeśli jeden nagłówek wspomina też inny kraj
    if (ga & gb & inter) and (inter & _MILITARY_FAMILY):
        return True
    if ga != gb:
        return False
    if len(inter) < 3:
        return False
    jaccard = len(inter) / len(ka | kb)
    overlap = len(inter) / min(len(ka), len(kb))
    return jaccard >= 0.5 or overlap >= 0.8


def _news_title_for_match(n: dict) -> str:
    return n.get("title_original") or n.get("title_pl") or ""


def _news_time(n: dict):
    t = n.get("_published")
    if isinstance(t, datetime):
        return t if t.tzinfo else t.replace(tzinfo=WARSAW)
    try:
        t = datetime.fromisoformat(str(n.get("published_at")))
        return t if t.tzinfo else t.replace(tzinfo=WARSAW)
    except Exception:
        return None


def _representative_priority(n: dict) -> tuple:
    gemini = 1 if n.get("ai") == "gemini" else 0
    bad = 1 if ("strajk" in (n.get("title_pl") or "").lower() and is_military_strike(_news_title_for_match(n))) else 0
    t = _news_time(n)
    return (gemini, -bad, int(n.get("impact") or 0), t.timestamp() if t else 0.0)


def cluster_similar_news(news: list, window_h: float = EVENT_WINDOW_H) -> list:
    """Zostawia po jednym reprezentancie z grupy podobnych nagłówków o tym samym wydarzeniu.
    Reprezentant: tłumaczenie Gemini, potem poprawne tłumaczenie, wyższy wpływ, nowszy. Kolejność listy bez zmian."""
    order = sorted(range(len(news)), key=lambda i: _representative_priority(news[i]), reverse=True)
    reps = []
    for i in order:
        ti = _news_time(news[i])
        matched = False
        for r in reps:
            tr = _news_time(news[r])
            if ti is not None and tr is not None and abs((ti - tr).total_seconds()) > window_h * 3600:
                continue
            if same_event(_news_title_for_match(news[i]), _news_title_for_match(news[r])):
                matched = True
                break
        if not matched:
            reps.append(i)
    keep = set(reps)
    return [n for i, n in enumerate(news) if i in keep]


def fix_news_strike_translations(news: list) -> int:
    fixed = 0
    for n in news:
        orig = n.get("title_original") or ""
        for key in ("title_pl", "summary_pl"):
            cur = n.get(key) or ""
            new = fix_military_strike_pl(orig, cur)
            if new != cur:
                n[key] = new
                fixed += 1
    return fixed

# ----------------------------------------------------------------------------
# 4a. Tryb zapasowy (bez AI)
# ----------------------------------------------------------------------------

MACRO_PAT = r"\bfed\b|federal reserve|powell|fomc|interest rates?|rate (cut|hike)|\bcpi\b|inflation|\bpce\b|payrolls?|jobs report|unemployment|\bgdp\b|\bpmi\b|retail sales|jobless claims|treasury|yields?|economy|economic|tariffs?|trade|central bank|ecb"
IMPORTANT_PAT = r"\b(breaking|emergency|crash|crashes|plunge|plunges|soar|soars|surge|surges|selloff|sell-off|rout|record high|all-time high|halt|halts|war|attack|attacks|sanctions?|shutdown|crisis|surprise|shock)\b|retaliation|countermeasures"
BULL_PAT = r"\b(surge|surges|soar|soars|rally|rallies|jump|jumps|gain|gains|rise|rises|record high|all-time high|beat|beats|optimism|rate cut|cuts rates|boost|higher)\b"
BEAR_PAT = r"\b(plunge|plunges|crash|falls?|drop|drops|sink|sinks|slump|selloff|sell-off|rout|tumble|tumbles|miss|misses|fear|fears|recession|rate hike|hikes rates|tariffs?|lower|warns?)\b"

# Prosty słownik dla trybu zapasowego (bez AI nagłówki są tłumaczone tylko częściowo).
GLOSSARY = [
    (r"\bFederal Reserve\b", "Fed"), (r"\bstocks\b", "akcje"), (r"\bstock\b", "akcje"),
    (r"\bshares\b", "akcje"), (r"\bmarkets\b", "rynki"), (r"\bmarket\b", "rynek"),
    (r"\bfutures\b", "kontrakty terminowe"), (r"\binflation\b", "inflacja"),
    (r"\binterest rates\b", "stopy procentowe"), (r"\brate cut\b", "obniżka stóp"),
    (r"\brate hike\b", "podwyżka stóp"), (r"\bearnings\b", "wyniki"),
    (r"\bjobs report\b", "raport z rynku pracy"), (r"\bunemployment\b", "bezrobocie"),
    (r"\btariffs\b", "cła"), (r"\btariff\b", "cła"), (r"\btrade war\b", "wojna handlowa"),
    (r"\byields\b", "rentowności"), (r"\btech stocks\b", "spółki technologiczne"),
    (r"\bsurges\b", "mocno rośnie"), (r"\bsoars\b", "gwałtownie rośnie"), (r"\bjumps\b", "rośnie"),
    (r"\brises\b", "rośnie"), (r"\bgains\b", "zyskuje"), (r"\brally\b", "rajd"),
    (r"\bfalls\b", "spada"), (r"\bdrops\b", "spada"), (r"\bplunges\b", "gwałtownie spada"),
    (r"\btumbles\b", "mocno spada"), (r"\brecord high\b", "rekordowy szczyt"),
    (r"\binvestors\b", "inwestorzy"), (r"\bsays\b", "mówi"), (r"\bafter\b", "po"),
    (r"\bamid\b", "wśród"), (r"\band\b", "i"), (r"\bwhy\b", "dlaczego"), (r"\bhow\b", "jak"),
    (r"\bdata\b", "dane"), (r"\breport\b", "raport"), (r"\btoday\b", "dziś"),
    (r"\bChina\b", "Chiny"), (r"\bU\.S\.\b", "USA"),
]



# ----------------------------------------------------------------------------
# Tłumaczenie zapasowe (bez klucza), gdy Gemini jest niedostępny
# ----------------------------------------------------------------------------

def _looks_polish(text: str) -> bool:
    return bool(re.search(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]", text or ""))


def _translate_google(text: str) -> str | None:
    url = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=pl&dt=t&q="
           + urllib.parse.quote(prepare_for_translation(text)))
    try:
        raw = http_get(url, timeout=6).decode("utf-8", errors="ignore")
        data = json.loads(raw)
        parts = [seg[0] for seg in data[0] if seg and seg[0]]
        out = "".join(parts).strip()
        return out or None
    except Exception:
        return None


def _translate_mymemory(text: str) -> str | None:
    url = ("https://api.mymemory.translated.net/get?langpair=en%7Cpl&q=" + urllib.parse.quote(prepare_for_translation(text)))
    try:
        raw = http_get(url, timeout=8).decode("utf-8", errors="ignore")
        data = json.loads(raw)
        if str(data.get("responseStatus")) != "200":
            return None
        out = html.unescape(str((data.get("responseData") or {}).get("translatedText") or "")).strip()
        if not out or out.upper().startswith("MYMEMORY WARNING") or "QUERY LENGTH LIMIT" in out.upper():
            return None
        return out
    except Exception:
        return None


_TRANSLATE_CACHE: dict = {}
_TRANSLATE_STATE = {"google_fails": 0, "mm_fails": 0}


def title_needs_translation(n: dict) -> bool:
    """True, jeśli wyświetlany tytuł nie jest polskim tłumaczeniem."""
    cur = str(n.get("title_pl") or "").strip()
    orig = str(n.get("title_original") or "").strip()
    if not cur:
        return True
    words = set(re.findall(r"[a-z]+(?:'[a-z]+)?", cur.lower().replace("’", "'")))
    strong_en = {
        "the", "and", "after", "before", "with", "without", "from", "says", "said", "stocks",
        "shares", "will", "have", "are", "is", "its", "that", "this", "into", "about",
        "could", "would", "their", "were", "was", "not", "but", "investors", "losses",
        "led", "falls", "rises", "drops", "surges", "amid", "of", "for", "by", "as",
        "why", "how", "what", "new", "announces", "launches", "reaches", "hits",
        "market", "markets", "higher", "lower", "over", "ahead", "following",
    }
    en = len(words & strong_en)
    pl_words = set(re.findall(r"[a-ząćęłńóśźż]+", cur.lower())) & _PL_WORDS
    if en >= 2 and en > len(pl_words):
        return True
    if is_polish_text(cur):
        return False
    if orig and norm_title(cur) == norm_title(orig):
        return True
    if en:
        return True
    # Poprawne polskie zdanie może nie zawierać znaków diakrytycznych.
    if n.get("ai") in ("gemini", "macro") or n.get("translated_by") in ("mt", "gemini", "manual"):
        return False
    return True


def _valid_translation(source: str, out: str | None) -> bool:
    if not out or not out.strip():
        return False
    if norm_title(out) == norm_title(source):
        return is_polish_text(source) and not title_needs_translation({"title_pl": source})
    return not title_needs_translation({
        "title_pl": out.strip(), "title_original": source, "translated_by": "mt"})


# Dokładne tłumaczenia najważniejszych nagłówków na wypadek niedostępności translatora.
KNOWN_TRANSLATIONS = {
    "us drops its biggest non-nuclear bomb in escalating iran war":
        "USA zrzucają największą bombę niejądrową w eskalującej wojnie z Iranem",
    "us military drops 'mother of all bombs' on irgc-held iranian island":
        "Armia USA zrzuca „matkę wszystkich bomb” na irańską wyspę kontrolowaną przez IRGC",
    "us launches missile and drone strikes in iran, trump says":
        "Trump: USA rozpoczęły ataki rakietowe i dronowe w Iranie",
    "trump says the u.s. has launched new airstrikes against iran, as tehran retaliates":
        "Trump mówi, że USA rozpoczęły nowe naloty na Iran, a Teheran odpowiada atakami",
    "us and israel launch joint campaign against iran as unpopular war intensifies again":
        "USA i Izrael rozpoczynają wspólną kampanię przeciwko Iranowi, a niepopularna wojna znów się nasila",
}


def known_translation(text: str) -> str | None:
    t = (text or "").strip().replace("’", "'").replace("‘", "'").lower()
    if t in KNOWN_TRANSLATIONS:
        return KNOWN_TRANSLATIONS[t]
    base, sep, suffix = t.rpartition(" - ")
    if sep and suffix in ("reuters", "bloomberg", "bloomberg.com", "ap", "ap news", "cnbc"):
        return KNOWN_TRANSLATIONS.get(base)
    return None


def translate_to_polish(text: str) -> str:
    """Google Translate, następnie MyMemory. Przy błędzie zwraca oryginał; taki tytuł nie jest publikowany."""
    text = (text or "").strip()
    if not text:
        return text
    prepared_translation = known_translation(text)
    if prepared_translation:
        return prepared_translation
    if is_polish_text(text) and not title_needs_translation({"title_pl": text}):
        return text
    cached = _TRANSLATE_CACHE.get(text)
    if cached and _valid_translation(text, cached):
        return fix_military_strike_pl(text, cached)
    _TRANSLATE_CACHE.pop(text, None)

    def fetch(fn):
        try:
            out = fn(text)
        except Exception:
            return None
        return out if _valid_translation(text, out) else None

    out = None
    # Google bywa chwilowo niedostępny dla pojedynczych zapytań, więc wyłączamy go dopiero po 3 porażkach z rzędu.
    if _TRANSLATE_STATE["google_fails"] < 3:
        out = fetch(_translate_google)
        _TRANSLATE_STATE["google_fails"] = 0 if out else _TRANSLATE_STATE["google_fails"] + 1
    if out is None and _TRANSLATE_STATE["mm_fails"] < 3:
        out = fetch(_translate_mymemory)
        if out:
            _TRANSLATE_STATE["mm_fails"] = 0
        else:
            time.sleep(1.0)
            out = fetch(_translate_mymemory)
            _TRANSLATE_STATE["mm_fails"] = 0 if out else _TRANSLATE_STATE["mm_fails"] + 1
    if out:
        out = fix_military_strike_pl(text, out.replace(" ,", ",").strip())
        _TRANSLATE_CACHE[text] = out
        return out
    return text


def ensure_published_polish(items: list, stored: list | None = None) -> list:
    """Zwraca tylko wiadomości z polskim tytułem; nieprzetłumaczone wpisy pomija."""
    saved = {}
    for old in stored or []:
        if isinstance(old, dict) and old.get("title_original") and not title_needs_translation(old):
            saved[old["title_original"]] = old
    out = []
    retry_reset = False
    for n in items or []:
        if not title_needs_translation(n):
            out.append(n)
            continue
        src = str(n.get("title_original") or n.get("title_pl") or "").strip()
        old = saved.get(src)
        if old is not None:
            n["title_pl"] = old["title_pl"]
            n["translated_by"] = old.get("translated_by") or ("gemini" if old.get("ai") == "gemini" else "mt")
            out.append(n)
            continue
        pl = translate_to_polish(src) if src else ""
        if src and not _valid_translation(src, pl) and not retry_reset:
            retry_reset = True
            if _TRANSLATE_STATE["google_fails"] >= 3 or _TRANSLATE_STATE["mm_fails"] >= 3:
                _TRANSLATE_STATE["google_fails"] = 0
                _TRANSLATE_STATE["mm_fails"] = 0
                pl = translate_to_polish(src)
        if src and _valid_translation(src, pl):
            n["title_pl"] = news_filter.fix_market_translation(src, fix_translation_artifacts(pl))[:800]
            n["translated_by"] = "mt"
        if title_needs_translation(n):
            log("Pominięto wiadomość bez polskiego tłumaczenia:", src)
            continue
        out.append(n)
    return out


def sort_news_newest(items: list) -> list:
    """Kolejność wyświetlania według czasu publikacji; wpisy bez daty na końcu."""
    def key(n):
        t = _push_dt(n.get("published_at")) or _push_dt(n.get("_published"))
        return t.timestamp() if t is not None else float("-inf")
    return sorted(items or [], key=key, reverse=True)


def apply_political_direction(items: list) -> None:
    for n in items or []:
        if not isinstance(n, dict) or n.get("synthetic"):
            continue
        title = n.get("title_original") or n.get("title_pl") or ""
        old = n.get("direction") or "NEUTRALNY"
        new = news_filter.political_direction(title, old)
        if new != old:
            n["direction"] = new
            n["sentiment_pl"] = sentiment_label(new)
            n["summary_pl"] = "Niejednoznaczna wiadomość polityczna; nie wskazuje wyraźnego kierunku dla US100."
        elif old == "NEUTRALNY" and n.get("id") in ("9c368ced8dc51468", "f09f32654bf2b6d5"):
            n["sentiment_pl"] = "NEUTRALNA"
            n["summary_pl"] = "Niejednoznaczna wiadomość polityczna; nie wskazuje wyraźnego kierunku dla US100."


def rule_translate(title: str) -> str:
    # Bez AI nie tlumaczymy slowo po slowie (dawalo mieszanke PL/EN).
    # Zostawiamy oryginalny naglowek; opis pod nim jest po polsku.
    return title.strip()


EVERGREEN_PAT = (
    r"(history says|if an? (\w+ ){0,3}crash|usually costs|analytics: price dynamics|historical data for|price dynamics|"
    r"quarterly returns|stock forum|i asked chatgpt|in decades|over the past|what happens next|tend to|"
    r"history on (their|its) side|\bstocks? to (buy|watch|own)|\b(?!20\d{2}\b)\d+ (\w+ ){0,3}stocks\b|best \d+ stocks|"
    r"reasons to buy|should you buy|better buy|\bis .{0,40} a buy\b|prediction:|could double|could surge|could soar|"
    r"investment opportunity|what a \$|here.s (why|what)|in \d+ years|by the end of|motley fool|zacks|simply wall st|"
    r"analysts? (think|believe)|price target|how the world.s super rich|why is .{0,40} stock (sliding|moving|falling|rising|up|down)|"
    r"viral .{0,20}forecast|could gain \d|experts?:|forecast puts|what.s moving markets|stocks making|"
    r"(\w+ )?stocks? (to buy|that could)|top \d+ |dividend)"
)

# Wydarzenia, które realnie ruszają US100.
DRIVER_GEO_PAT = r"(\bstrikes?\b|\bstruck\b|\battacks?\b|attacked|\bwar\b|invasion|missiles?|air ?strikes?|military|sanctions?|retaliat\w*|escalat\w*|blockade|cuba|iran|taiwan)"
DRIVER_POLICY_PAT = r"(tariffs?|export (curbs?|controls?|restrictions?|bans?)|chip (curbs?|export|ban|restrictions?|bill)|\bcurbs?\b|trade war|trade deal)"
DRIVER_MACRO_PAT = r"(\bfed\b|federal reserve|\bfomc\b|powell|\bcpi\b|inflation|\bpce\b|payrolls?|jobs report|unemployment|\bgdp\b|\bpmi\b|retail sales|rate (cut|hike)s?|interest rates?)"
DRIVER_MEGA_PAT = r"(\bnvidia\b|\bapple\b|\bmicrosoft\b|\balphabet\b|\bgoogle\b|\bamazon\b|\bmeta\b|\btesla\b|\bbroadcom\b|\bamd\b|\bmicron\b)"
DRIVER_MARKET_PAT = r"(futures|nasdaq|s&p|\bdow\b|stocks?\b|wall street|shares|markets?\b|equit)"
DRIVER_MOVE_PAT = r"(\bfall|\bdrop|slump|\bsink|plunge|tumble|\bslide|sliding|selloff|sell-off|sell off|lower|losses|rout\b|rally|rallies|\bsurge|\bjump|\bgains?\b|\brise|record high|rebound|unsettle|weigh)"


def is_evergreen(title: str) -> bool:
    t = (title or "").lower().strip()
    if not t:
        return False
    if re.search(EVERGREEN_PAT, t):
        return True
    # poradnikowe pytania bez konkretnego wydarzenia
    if t.endswith("?") and not re.search(DRIVER_GEO_PAT, t):
        return True
    return False


def driver_score(it: dict) -> int:
    """0 = brak, 1 = słaby, 2 = istotny, 3 = główny czynnik rynkowy."""
    title = (it.get("title") or it.get("title_original") or "")
    t = title.lower()
    if is_evergreen(title):
        return 0
    geo = bool(re.search(DRIVER_GEO_PAT, t))
    policy = bool(re.search(DRIVER_POLICY_PAT, t))
    macro = bool(re.search(DRIVER_MACRO_PAT, t))
    mega = bool(re.search(DRIVER_MEGA_PAT, t))
    market = bool(re.search(DRIVER_MARKET_PAT, t))
    move = bool(re.search(DRIVER_MOVE_PAT, t))
    score = 0
    if (geo or policy) and (market or mega) and move:
        score = 3
    elif (geo or policy) and (market or mega or move):
        score = 2
    elif geo or policy:
        score = 1
    if macro and market and move:
        score = max(score, 2)
    elif macro:
        score = max(score, 1)
    if mega and move:
        score = max(score, 2)
    if market and move and re.search(r"(futures|nasdaq|s&p 500)", t):
        score = max(score, 2)
    return score


def rule_classify(it: dict) -> dict:
    text = (it["title"] + " " + it.get("desc", "")).lower()
    is_macro = bool(re.search(MACRO_PAT, text))
    is_important = bool(re.search(IMPORTANT_PAT, text))
    evergreen = is_evergreen(it["title"])
    if evergreen:
        is_important = False
    drv = driver_score(it)
    rel = it.get("relevance", 0)
    impact = 2
    if rel >= 5:
        impact = 3
    if is_important and rel >= 4:
        impact = 4
    if is_important and rel >= 8:
        impact = 5
    if drv >= 3:
        impact = max(impact, 5)
    elif drv == 2:
        impact = max(impact, 4)
    if it.get("age_h", 0) > 24:
        impact = min(impact, 3)
    if it.get("age_h", 0) > 12:
        impact = min(impact, 4)
    if evergreen:
        impact = min(impact, 2)
    if is_important and impact >= 4:
        cat = "WAŻNE"
    elif is_macro:
        cat = "MAKRO"
    else:
        cat = "RYNEK"
    bull = len(re.findall(BULL_PAT, text))
    bear = len(re.findall(BEAR_PAT, text))
    direction = "WZROSTOWY" if bull > bear else ("SPADKOWY" if bear > bull else "NEUTRALNY")
    src = it["source"]
    if cat == "MAKRO":
        summary = f"Informacja makroekonomiczna ({src}), która może wpłynąć na nastroje na Nasdaq 100."
    elif cat == "WAŻNE":
        summary = f"Istotna wiadomość rynkowa ({src}) – warto obserwować reakcję US100."
    else:
        summary = f"Wiadomość rynkowa ({src}) dotycząca spółek lub nastrojów na giełdzie USA."
    return {
        "title_pl": rule_translate(it["title"]),
        "summary_pl": summary,
        "category": cat,
        "impact": impact,
        "direction": direction,
    }


# ----------------------------------------------------------------------------
# 4b. Gemini (Google AI Studio)
# ----------------------------------------------------------------------------

def gemini_models() -> list:
    env = (os.environ.get("GEMINI_MODEL") or "").strip()
    models = [env] if env else []
    for m in ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-flash-latest"]:
        if m not in models:
            models.append(m)
    return models


_GEMINI_LIMITS: dict = {}


def _minutes_since(iso, now: datetime) -> float:
    try:
        return (now - datetime.fromisoformat(iso)).total_seconds() / 60.0
    except Exception:
        return 1e9


def gemini_generate(prompt: str, api_key: str):
    last_err = ""
    current = now_utc()
    for model in list(_GEMINI_LIMITS):
        if _minutes_since(_GEMINI_LIMITS[model], current) >= 15:
            _GEMINI_LIMITS.pop(model, None)
    for model in gemini_models():
        if model in _GEMINI_LIMITS:
            last_err = f"{model}: HTTP 429 (przerwa po przekroczeniu limitu)"
            continue
        url = "https://generativelanguage.googleapis.com/v1beta/models/" + urllib.parse.quote(model) + ":generateContent"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
        }
        for attempt in range(2):
            try:
                resp = http_post_json(url, payload, {"x-goog-api-key": api_key}, timeout=90)
                text = resp["candidates"][0]["content"]["parts"][0]["text"].strip()
                if text.startswith(FENCE):
                    text = re.sub("^" + FENCE + r"(?:json)?\s*|\s*" + FENCE + "$", "", text)
                parsed = json.loads(text)
                # wersja 1.12: Gemini czasem zwraca listę zamiast obiektu - wtedy bierzemy pierwszy obiekt
                if isinstance(parsed, list):
                    parsed = next((x for x in parsed if isinstance(x, dict)), None)
                if not isinstance(parsed, dict):
                    last_err = f"{model}: odpowiedź nie jest obiektem JSON"
                    break
                return parsed, model
            except urllib.error.HTTPError as e:
                body = ""
                try:
                    body = e.read().decode("utf-8", errors="ignore")[:200]
                except Exception:
                    pass
                last_err = f"{model}: HTTP {e.code} {body}"
                log("Gemini błąd:", last_err)
                if e.code in (401, 403) or (e.code == 400 and ("API_KEY_INVALID" in body or "API key not valid" in body)):
                    return None, last_err
                if e.code == 429:
                    # Nie ponawiaj natychmiast modelu, który przekroczył limit.
                    _GEMINI_LIMITS[model] = now_utc().isoformat(timespec="seconds")
                    break
                if e.code in (500, 503) and attempt == 0:
                    time.sleep(4)
                    continue
                break
            except Exception as e:  # noqa
                last_err = f"{model}: {type(e).__name__} {e}"
                log("Gemini błąd:", last_err)
                break
    return None, last_err


def build_prompt(candidates: list, trend: dict, market: dict) -> str:
    lines = []
    for it in candidates:
        pub = it["published"].astimezone(WARSAW).strftime("%d.%m %H:%M")
        lines.append(json.dumps({
            "id": it["id"], "source": it["source"], "time_pl": pub,
            "title": it["title"], "desc": it.get("desc", "")[:250],
        }, ensure_ascii=False))
    news_block = "\n".join(lines)
    trend_block = json.dumps({
        "tendencja_15m": trend["status"], "opis": trend.get("detail"), "rsi14": trend.get("rsi14"),
        "ema20": trend.get("ema20"), "ema50": trend.get("ema50"), "atr14": trend.get("atr14"),
        "zrodlo_tendencji": trend.get("source") or "NQ=F",
        "zrodlo_ceny": market.get("symbol") or "NQ=F",
        "cena": market["price"], "zmiana_dzienna_pct": round(market["change_pct"], 2),
        "rynek_otwarty": market["market_open"],
    }, ensure_ascii=False)
    return f"""Jesteś analitykiem rynku Nasdaq 100 (US100). Piszesz po polsku, naturalnie i zwięźle.
Tłumacz dokładnie: zachowaj, który kraj lub instytucja podjęła decyzję, i nie dodawaj podstaw porównania (r/r, m/m), których nie ma w oryginale. Rosnąca inflacja i rosnące prawdopodobieństwo podwyżki stóp są zwykle niekorzystne dla US100.
Poniżej lista nagłówków (JSON per linia). Wybierz maksymalnie {MAX_NEWS} najważniejszych dla indeksu US100 / Nasdaq 100
(pomijaj tematy niezwiązane z rynkiem, np. lifestyle, sport). Nie powtarzaj tej samej informacji z różnych źródeł.
Priorytet mają wydarzenia, które realnie ruszają US100 dzisiaj: geopolityka i działania wojenne (np. ataki, uderzenia, sankcje),
decyzje i wypowiedzi Fed, zaskoczenia w danych makro, cła i ograniczenia eksportu (np. chipów), ważne informacje o megaspółkach
(Nvidia, Apple, Microsoft, Alphabet, Amazon, Meta, Tesla) oraz wyraźne ruchy kontraktów terminowych.
Obniżaj artykuły poradnikowe i ponadczasowe (np. "jeśli dojdzie do krachu", "akcje, które warto kupić", listy, prognozy na kolejne lata,
"dlaczego akcje X dziś spadają"): impact najwyżej 2, nawet jeśli w tytule jest słowo "krach".

Dla każdej wybranej pozycji zwróć:
- id: dokładnie to samo id co w danych wejściowych
- title_pl: naturalne tłumaczenie nagłówka na polski (krótko)
- summary_pl: 1 krótkie zdanie po polsku, co to oznacza dla US100 (max 140 znaków)
- category: "WAŻNE" (pilne wydarzenie o dużym znaczeniu), "MAKRO" (dane makro, Fed, stopy, inflacja, cła, polityka gospodarcza) albo "RYNEK" (spółki, sektory, nastroje giełdowe)
- impact: liczba całkowita 1-5, jak mocno news może ruszyć US100 (5 = bardzo mocno, np. decyzja Fed, CPI; 1 = marginalnie)
- direction: "WZROSTOWY", "SPADKOWY" albo "NEUTRALNY" - prawdopodobny kierunek wpływu na US100

Dodatkowo napisz "analysis_pl": dokładnie 2 zwięzłe zdania po polsku łączące techniczną tendencję (źródło podane w danych: pole zrodlo_tendencji (^NDX, QQQ albo NQ=F), interwał 15m, EMA20/50, RSI) z najważniejszymi newsami. W pierwszym zdaniu analizy nazwij wyłącznie instrument z pola zrodlo_tendencji.
Drugie zdanie analizy ma wymieniać 1-2 najważniejsze aktualne czynniki rynkowe z ostatnich godzin (np. atak, cła, Fed, dane makro), a nie artykuły poradnikowe.
Nie podawaj rekomendacji kupna/sprzedaży. Jeśli rynek jest zamknięty, możesz to zaznaczyć.

DANE TECHNICZNE:
{trend_block}

NAGŁÓWKI:
{news_block}

Zwróć wyłącznie JSON w formacie:
{{"items": [{{"id": "...", "title_pl": "...", "summary_pl": "...", "category": "...", "impact": 3, "direction": "..."}}], "analysis_pl": "..."}}
"""


def clamp_impact(v) -> int:
    try:
        i = int(round(float(v)))
    except Exception:
        i = 2
    return max(1, min(5, i))


def clean_cat(v) -> str:
    v = str(v or "").upper().strip().replace("WAZNE", "WAŻNE")
    return v if v in ("WAŻNE", "RYNEK", "MAKRO") else "RYNEK"


def sentiment_label(direction) -> str:
    d = clean_dir(direction)
    return {"WZROSTOWY": "KORZYSTNA", "SPADKOWY": "NIEKORZYSTNA"}.get(d, "NEUTRALNA")


def clean_dir(v) -> str:
    v = str(v or "").upper().strip()
    return v if v in ("WZROSTOWY", "SPADKOWY", "NEUTRALNY") else "NEUTRALNY"


def fallback_analysis(trend: dict, market: dict, news: list) -> str:
    st = trend["status"]
    detail = trend.get("detail", "")
    src = trend.get("source") or "NQ=F"
    src_name = {"^NDX": "indeks Nasdaq 100 (^NDX)", "QQQ": "fundusz QQQ (na żywo)"}.get(src, "kontrakt NQ=F")
    if st == "WZROSTOWY":
        s1 = f"Na interwale 15m {src_name} pokazuje tendencję wzrostową ({detail}), kupujący mają przewagę."
    elif st == "SPADKOWY":
        s1 = f"Na interwale 15m {src_name} pokazuje tendencję spadkową ({detail}), sprzedający mają przewagę."
    else:
        s1 = f"Na interwale 15m {src_name} jest w konsolidacji ({detail}), bez wyraźnej przewagi żadnej ze stron."
    now = now_utc()
    drivers = [n for n in news if not n.get("_evergreen") and (n.get("_driver", 0) >= 2 or (n.get("impact") or 0) >= 4)]
    drivers.sort(key=lambda n: (n.get("_driver", 0), n.get("impact", 0), n["_published"].timestamp()), reverse=True)
    recent = [n for n in drivers if (now - n["_published"]).total_seconds() <= 18 * 3600]
    drivers = recent or drivers
    if len(drivers) >= 2:
        a, b = drivers[0], drivers[1]
        s2 = (f"Najważniejsze czynniki: „{a['title_pl']}” (wpływ {a['impact']}/5) oraz „{b['title_pl']}” "
              f"(wpływ {b['impact']}/5); kierunek warto potwierdzić na wykresie.")
    elif drivers:
        top = drivers[0]
        s2 = f"Najważniejszy czynnik: „{top['title_pl']}” (wpływ {top['impact']}/5); kierunek warto potwierdzić na wykresie."
    elif news:
        top = next((n for n in news if not n.get("_evergreen")), news[0])
        s2 = f"Wśród informacji wyróżnia się: „{top['title_pl']}” (wpływ {top['impact']}/5); kierunek warto potwierdzić na wykresie."
    else:
        s2 = "Brak świeżych istotnych informacji; kierunek warto potwierdzić na wykresie."
    if not market["market_open"]:
        s2 += " Rynek kontraktów jest obecnie zamknięty."
    return s1 + " " + s2


# ----------------------------------------------------------------------------
# 6. ntfy push
# ----------------------------------------------------------------------------

analysis_concrete.init(WARSAW, pl_number, pl_pct)


STALE_ANALYSIS_MIN = 10


def _analysis_direction_conflict(text: str, trend_status: str, strong: bool) -> bool:
    low = analysis_concrete.strip_time_prefix(text or "").lower()
    up = re.search(r"(tendencj\w*|trend\w*)\s+(jest\s+)?wzrostow|kupując\w*\s+mają\s+przewagę|przewagę\s+mają\s+kupując", low)
    down = re.search(r"(tendencj\w*|trend\w*)\s+(jest\s+)?spadkow|sprzedając\w*\s+mają\s+przewagę|przewagę\s+mają\s+sprzedając", low)
    edge = re.search(r"(kupując|sprzedając)\w*\s+mają\s+przewagę|przewagę\s+mają\s+(kupując|sprzedając)", low)
    if trend_status == "SPADKOWY" and up:
        return True
    if trend_status == "WZROSTOWY" and down:
        return True
    if trend_status in ("KONSOLIDACJA", "BRAK PRZEWAGI") and (up or down):
        return True
    if not strong and edge:
        return True
    return False


def reconcile_analysis_with_live(analysis: dict, facts: dict | None, trend: dict, market: dict, now: datetime) -> dict:
    if not isinstance(analysis, dict) or not isinstance(analysis.get("text_pl"), str):
        return analysis
    analysis = dict(analysis)
    text = analysis["text_pl"]
    if analysis_concrete.mentions_arrow(text):
        cleaned = analysis_concrete.strip_arrow_mentions(text)
        if cleaned != text:
            log("Analiza: usunięto opis strzałki „teraz”")
        analysis["text_pl"] = cleaned
        text = cleaned
    if not facts or not facts.get("price"):
        return analysis
    sig = analysis.get("facts_sig") or {}
    if analysis_concrete.analysis_provider_changed(analysis, facts.get("price_provider")):
        body = analysis_concrete.strip_arrow_mentions(analysis_concrete.fallback_concrete(facts))
        gen_pl = pl_time(now)
        log("Analiza: zmienił się dostawca ceny, przeliczono bez Gemini")
        return {
            "text_pl": f"({gen_pl}) {analysis_concrete.strip_time_prefix(body)}",
            "source": "fallback",
            "generated_at_pl": gen_pl,
            "generated_at": now.isoformat(timespec="seconds"),
            "concrete": True,
            "analysis_version": analysis_concrete.ANALYSIS_VERSION,
            "facts_sig": analysis_concrete.facts_sig(facts),
            "refresh_reason": "zmiana dostawcy ceny",
        }
    # Analiza automatyczna nie zużywa limitu Gemini: aktualizuj jej liczby przy każdym przebiegu.
    if analysis.get("source") == "fallback" and analysis.get("concrete"):
        body = analysis_concrete.strip_arrow_mentions(analysis_concrete.fallback_concrete(facts))
        gen_pl = pl_time(now)
        refreshed = dict(analysis)
        refreshed.pop("verified_levels", None)
        refreshed.update({
            "text_pl": f"({gen_pl}) {analysis_concrete.strip_time_prefix(body)}",
            "generated_at_pl": gen_pl,
            "generated_at": now.isoformat(timespec="seconds"),
            "facts_sig": analysis_concrete.facts_sig(facts),
        })
        return refreshed
    age = _minutes_since(analysis.get("generated_at"), now)
    arrow_now = (trend.get("move_now") or {}).get("status")
    arrow_changed = bool(sig) and sig.get("move_now") != facts.get("move_now")
    price_moved = False
    try:
        if sig.get("price"):
            price_moved = abs(float(facts["price"]) / float(sig["price"]) - 1.0) * 100.0 >= 0.3
    except Exception:
        price_moved = False
    conflict = _analysis_direction_conflict(text, str(trend.get("status") or ""), bool(trend.get("edge_strong")))
    stale_material = age > STALE_ANALYSIS_MIN and (arrow_changed or price_moved)
    if not (conflict or stale_material):
        return analysis
    body = analysis_concrete.strip_arrow_mentions(analysis_concrete.fallback_concrete(facts))
    gen_pl = pl_time(now)
    why = "sprzeczność z tendencją" if conflict else ("zmiana strzałki teraz" if arrow_changed else "ruch ceny >= 0,3%")
    log(f"Analiza: nieaktualna ({age:.0f} min) lub sprzeczna, przeliczono bez Gemini ({why}); strzałka {arrow_now}")
    return {
        "text_pl": f"({gen_pl}) {analysis_concrete.strip_time_prefix(body)}",
        "source": "fallback",
        "generated_at_pl": gen_pl,
        "generated_at": now.isoformat(timespec="seconds"),
        "concrete": True,
        "analysis_version": analysis_concrete.ANALYSIS_VERSION,
        "facts_sig": analysis_concrete.facts_sig(facts),
        "refresh_reason": "uzgodnienie z aktualnym stanem: " + why,
    }


def align_analysis_source(analysis: dict, trend: dict, market: dict, news: list) -> dict:
    text = analysis.get("text_pl") if isinstance(analysis, dict) else None
    if not isinstance(text, str) or not text.strip():
        return analysis
    src = trend.get("source")
    if src not in ("^NDX", "QQQ", "NQ=F"):
        return analysis
    parts = re.split(r"(?<=[.!?])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])", text.strip(), maxsplit=1)
    first = parts[0]
    named = set()
    if re.search(r"\^NDX|\bNDX\b|indeks\w* Nasdaq(?: 100)?(?!\s*\()", first, re.I) or re.search(r"indeks\w* Nasdaq(?: 100)?\s*\(\^NDX\)", first, re.I):
        named.add("^NDX")
    if re.search(r"\bQQQ\b", first, re.I):
        named.add("QQQ")
    if re.search(r"NQ=F", first, re.I):
        named.add("NQ=F")
    if named and named != {src}:
        base = fallback_analysis(trend, market, [])
        technical = re.split(r"(?<=[.!?])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])", base, maxsplit=1)[0]
        out = dict(analysis)
        out["text_pl"] = technical + (" " + parts[1] if len(parts) > 1 else "")
        return out
    return analysis


# ----------------------------------------------------------------------------
# Kontrola jakości i twarde zabezpieczenie powiadomień
# ----------------------------------------------------------------------------
TARGET_1635_ID = "92523ab9abe548bf"
_PUSH_CONTEXT: dict | None = None
_PUSH_SENT_PROCESS: list = []
_NTFY_FAILED: set = set()


def is_target_1635(n: dict) -> bool:
    if n.get("id") == TARGET_1635_ID:
        return True
    t = _news_time(n)
    if t is None or t.astimezone(WARSAW).date().isoformat() != "2026-12-30":
        return False
    for key in ("title_original", "title_pl", "title"):
        s = norm_title(str(n.get(key) or ""))
        if s.startswith("ai stocks rally at us market open") or s.startswith("akcje ai rosną na otwarciu") or (
                "crowdstrike" in s and ("rally akcji" in s or "ai stocks rally" in s)):
            return True
    return False


def news_market_state(market: dict, live_info: dict | None, now: datetime) -> dict:
    li = live_info if isinstance(live_info, dict) else {}
    ndx = li.get("ndx") if isinstance(li.get("ndx"), dict) else {}
    day = None
    bars = []
    phase = us_session_phase(now)
    if phase in ("regular", "post") and ndx:
        day = ndx.get("change_pct")
        if day is None and ndx.get("price") and ndx.get("prev_close"):
            day = (float(ndx["price"]) / float(ndx["prev_close"]) - 1.0) * 100.0
        bars = ndx.get("bars") or []
    if day is None:
        day = market.get("change_pct")
    if not bars:
        bars = li.get("move_bars") or []
    today = now.astimezone(WARSAW).date()
    bars = sorted(
        [b for b in bars if isinstance(b, dict) and b.get("t") and b.get("c")
         and datetime.fromtimestamp(int(b["t"]), tz=timezone.utc).astimezone(WARSAW).date() == today],
        key=lambda b: int(b["t"]))
    move30 = None
    if bars and now.timestamp() - int(bars[-1]["t"]) <= 30 * 60:
        last = bars[-1]
        target = int(last["t"]) - 30 * 60
        before = [b for b in bars if int(b["t"]) <= target]
        ref = before[-1] if before else bars[0]
        if ref is not last and ref.get("c"):
            end = float(last["c"])
            if phase in ("regular",) and ndx.get("price") and ndx.get("bars"):
                end = float(ndx["price"])
            move30 = (end / float(ref["c"]) - 1.0) * 100.0
    try:
        day = float(day) if day is not None else None
    except (TypeError, ValueError):
        day = None
    return {"day_pct": day, "move30_pct": move30}


def _news_evidence(raw: list) -> list:
    out = []
    for it in raw or []:
        if not isinstance(it, dict):
            continue
        p = it.get("published")
        out.append({
            "id": it.get("id"), "source": it.get("source"), "url": it.get("url"),
            "title_original": it.get("title") or "", "_published": p,
        })
    return out


def apply_news_quality(items: list, now: datetime, state: dict | None = None, evidence: list | None = None,
                       historical: bool = False) -> None:
    wires = [e for e in list(evidence or []) + list(items or [])
             if isinstance(e, dict) and news_filter.is_major_wire(e) and not e.get("synthetic")]
    for n in items or []:
        if not isinstance(n, dict) or n.get("synthetic"):
            continue
        title = n.get("title_original") or n.get("title_pl") or ""
        colour = news_filter.market_colour(title)
        if not colour and n.get("title_pl"):
            colour = news_filter.market_colour(n.get("title_pl"))
        cap = bool(colour)
        if news_filter.is_aggregator(n):
            t = _news_time(n)
            corroboration = None
            for w in wires:
                if w is n:
                    continue
                wt = _news_time(w)
                if t is None or wt is None or abs((t - wt).total_seconds()) > 12 * 3600:
                    continue
                other = _news_title_for_match(w)
                if not other:
                    continue
                # Wymagaj zgodności samych nagłówków; szeroka kategoria tematu nie jest potwierdzeniem.
                ka, kb = event_keywords(title), event_keywords(other)
                union = ka | kb
                similarity = len(ka & kb) / len(union) if union else 0.0
                if norm_title(title) == norm_title(other) or (same_event(title, other) and similarity >= 0.5):
                    d1 = news_filter.classify(title).get("direction")
                    d2 = news_filter.classify(other).get("direction")
                    if d1 != d2:
                        continue
                    corroboration = news_filter.source_publisher(w)
                    break
            if corroboration:
                n["corroborated_by"] = corroboration
            else:
                n.pop("corroborated_by", None)
                cap = True
        if cap:
            n["impact"] = min(int(n.get("impact") or 3), 3)
            if n.get("category") == "WAŻNE":
                n["category"] = "MAKRO" if n.get("macro_actual") else "RYNEK"
            if isinstance(n.get("macro_actual"), dict):
                n["macro_actual"] = dict(n["macro_actual"])
                n["macro_actual"]["impact"] = min(int(n["macro_actual"].get("impact") or 3), 3)

        import news_cleanup_midday
        stable_rule = news_cleanup_midday.matched(title)
        if stable_rule and stable_rule.get("name") in news_cleanup_midday.STABLE:
            news_cleanup_midday.apply_direction(n)
            colour = ""

        contradiction = False
        if colour and state:
            day, m30 = state.get("day_pct"), state.get("move30_pct")
            rising = colour == "WZROSTOWY" or n.get("direction") == "WZROSTOWY"
            falling = colour == "SPADKOWY" or n.get("direction") == "SPADKOWY"
            if rising and ((day is not None and day < -0.3) or (m30 is not None and m30 < 0)):
                contradiction = True
            elif falling and not rising and day is not None and day > 0.3 and m30 is not None and m30 > 0:
                contradiction = True
        target = is_target_1635(n)
        if target:
            n.update({
                "impact": min(int(n.get("impact") or 3), 3),
                "category": "RYNEK",
                "direction": "NEUTRALNY",
                "sentiment_pl": "NEUTRALNA",
                "no_push": True,
                "stale_duplicate_push": True,
                "correction_note": "Skorygowano: spóźnione i zdublowane powiadomienie o otwarciu sesji; opis niezgodny z późniejszym spadkiem ^NDX.",
            })
            orig = norm_title(n.get("title_original") or "")
            if orig.startswith("ai stocks rally at us market open") and "crowdstrike" in orig:
                n["title_pl"] = "Akcje AI rosły na otwarciu sesji w USA; na czele wzrostów sektor cyberbezpieczeństwa, CrowdStrike +3,67%"
                n["translated_by"] = "manual"
            n["summary_pl"] = "Opis ruchu z otwarcia sesji. Później indeks Nasdaq 100 spadał; wiadomość nie wskazuje obecnego kierunku rynku."
            n["market_contradiction"] = True
        elif contradiction:
            n["direction"] = "NEUTRALNY"
            n["sentiment_pl"] = "NEUTRALNA"
            n["market_contradiction"] = True
            n["summary_pl"] = "Ogólny opis ruchu rynku z chwili publikacji; nie odpowiada obecnemu ruchowi indeksu."
        elif n.get("market_contradiction"):
            # Nie przywracaj starego korzystnego opisu tylko dlatego, że brak danych lub wpis jest historyczny.
            if historical or not state:
                n["direction"] = "NEUTRALNY"
                n["sentiment_pl"] = "NEUTRALNA"
            else:
                n.pop("market_contradiction", None)
                n["summary_pl"] = f"Ogólny opis ruchu rynku ({n.get('source') or 'źródło rynkowe'})."
        elif colour and n.get("direction") and not historical:
            # Utrzymaj spójność etykiet.
            n["sentiment_pl"] = sentiment_label(n.get("direction"))


    # Skala wpływu 1-5 skalibrowana na historii dużych ruchów ^NDX; nadpisuje wyświetlane "impact",
    # więc aplikacja pokazuje ją bez zmiany APK. Agregatory i korekty powyżej nadal ograniczają ocenę.
    impact_scale.apply(items, now)
    for n in items or []:
        if isinstance(n, dict) and is_target_1635(n):
            # skorygowane, zdublowane powiadomienie o otwarciu: zostaje 3/5 i bez pusha
            n["impact"] = n["wplyw"] = 3
            n["wplyw_pl"] = impact_scale.LABELS[3]
    for n in items or []:
        if isinstance(n, dict) and n.get("synthetic") and str(n.get("id") or "").startswith("cal_rem_"):
            impact_scale.apply([n], now)
    for n in items or []:
        if isinstance(n, dict) and not n.get("synthetic"):
            news_consistency.reconcile(n)
            if news_consistency.is_promotional(str(n.get("title_original") or "")):
                n["impact"] = n["wplyw"] = 1
                n["wplyw_pl"] = impact_scale.LABELS[1]
                n["wplyw_powod"] = "reklama produktu inwestycyjnego"
                n["no_push"] = True


def _push_dt(v):
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=WARSAW)
    if not v or not isinstance(v, str):
        return None
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=WARSAW)
    except ValueError:
        return None


def _push_macro(n: dict):
    if isinstance(n.get("macro_actual"), dict) and n.get("macro_actual"):
        return n["macro_actual"]
    for k in ("title_original", "title"):
        if n.get(k):
            ma = news_filter.parse_macro_actual(str(n[k]))
            if ma:
                return ma
    return None


def _push_titles(n: dict) -> list:
    out = []
    for k in ("title_original", "title_pl", "title"):
        s = str(n.get(k) or "").strip()
        if not s:
            continue
        s = re.sub(r"^(?:(?:financialjuice|reuters|bloomberg|breaking|update(?:\s*\d+)?|just in|alert)\s*[:\-–]\s*)+", "", s, flags=re.I)
        s = re.sub(r"(?:\s+\$[A-Za-z.]+)+\s*$", "", s)
        s = re.sub(r"\s+-\s+(?:reuters|bloomberg|financialjuice|cnbc|wsj)\s*$", "", s, flags=re.I)
        if s and s not in out:
            out.append(s)
    return out


def _is_generic_ai_rally(n: dict) -> bool:
    for t in _push_titles(n):
        if news_filter.market_colour(t) == "WZROSTOWY" and re.search(
                r"\bai\b|artificial intelligence|sztuczn\w* inteligencj", t, re.I):
            return True
    return False


def push_variant(a: dict, b: dict) -> bool:
    if a.get("id") and a.get("id") == b.get("id"):
        return True
    ta = _news_time(a)
    tb = _news_time(b)
    if tb is None:
        tb = _push_dt(b.get("at"))
    if ta and tb and abs((ta - tb).total_seconds()) > 24 * 3600:
        return False
    ua, ub = str(a.get("url") or ""), str(b.get("url") or "")
    if ua and ub and norm_url(ua) == norm_url(ub):
        return True
    ma, mb = _push_macro(a), _push_macro(b)
    if ma and mb:
        la, lb = norm_title(str(ma.get("label_pl") or "")), norm_title(str(mb.get("label_pl") or ""))
        if la and la == lb:
            return True
    if ma or mb:
        # Polski nagłówek poprzednio zapisanego odczytu może być jedynym śladem.
        macro = ma or mb
        other = b if ma else a
        label = norm_title(str(macro.get("label_pl") or ""))
        if label and any(norm_title(t).startswith(label + " ") for t in _push_titles(other)):
            return True
    if _is_generic_ai_rally(a) and _is_generic_ai_rally(b):
        return True
    at, bt = _push_titles(a), _push_titles(b)
    for x in at:
        for y in bt:
            if norm_title(x) == norm_title(y) or same_event(x, y):
                return True
    xa = a.get("title_original") or a.get("title") or a.get("title_pl") or ""
    xb = b.get("title_original") or b.get("title") or b.get("title_pl") or ""
    ka, kb = news_filter.story_key(xa), news_filter.story_key(xb)
    return bool(ka and ka == kb)


def _push_compact(n: dict) -> dict:
    d = {k: n[k] for k in ("id", "title_original", "title_pl", "title", "url", "published_at", "at", "impact", "macro_actual")
         if n.get(k) is not None}
    if isinstance(n.get("_published"), datetime):
        d.setdefault("published_at", n["_published"].isoformat())
    return d


def push_block_reason(item: dict, now: datetime | None = None, remote: bool = False) -> str:
    """Przyczyna zablokowania pusha albo pusty tekst. Brak wiarygodnego czasu blokuje wysyłkę."""
    now = now or now_utc()
    ctx = _PUSH_CONTEXT or {}
    for flag in ("backfilled", "backfill", "_backfill", "rescored", "_rescored", "no_push", "_evergreen", "published_missing"):
        if item.get(flag):
            return f"oznaczona jako {flag}"
    if is_nyt_backfill_story(item) or is_target_1635(item):
        return "wiadomość uzupełniona lub skorygowana"

    ma = _push_macro(item)
    limit = 10 if ma else 15
    exact = _push_dt(item.get("_published"))
    stored = _push_dt(item.get("published_at"))
    if exact is None and stored is None:
        return "brak czasu publikacji"
    pub = exact or stored
    if exact is not None and stored is not None and stored < exact - timedelta(minutes=1):
        pub = stored
    if exact is not None and stored is not None and exact < stored - timedelta(minutes=1):
        pub = exact
    if (pub - now).total_seconds() > 60:
        return "czas publikacji w przyszłości"

    try:
        seen_doc = load_json(SEEN_PATH, {}) or {}
        radar_doc = load_json(RADAR_PATH, {}) or {}
        history_doc = load_json(HISTORY_PATH, {}) or {}
        cal_doc = load_json(DOCS / "calendar.json", {}) or {}
    except Exception:
        return "nie można odczytać stanu powiadomień"

    if ma:
        release = _push_dt(item.get("released_at")) or _push_dt(ma.get("released_at"))
        if release is not None and release < pub:
            pub = release
        label = norm_title(str(ma.get("label_pl") or ""))
        for e in (cal_doc.get("events") or []) if isinstance(cal_doc, dict) else []:
            if not isinstance(e, dict):
                continue
            et = _push_dt(e.get("time_utc") or e.get("time_pl"))
            el = norm_title(str(e.get("title_pl") or ""))
            if et and label and el and et <= now and et.astimezone(WARSAW).date() == pub.astimezone(WARSAW).date():
                # Tylko dokładna nazwa, aby nie łączyć różnych odczytów CPI.
                if el == label and et < pub:
                    pub = et
    age = (now - pub).total_seconds()
    if age > limit * 60:
        return f"stara wiadomość ({age / 60:.1f} min; limit {limit} min)"

    states = [seen_doc, ctx.get("state") or {}]
    previous = list(ctx.get("previous") or []) + list(_PUSH_SENT_PROCESS)
    if isinstance(radar_doc, dict):
        previous += list(radar_doc.get("news") or [])
    if isinstance(history_doc, dict):
        previous += list(history_doc.get("items") or [])

    if remote and os.environ.get("GITHUB_ACTIONS") == "true":
        import subprocess
        try:
            branch = os.environ.get("GITHUB_REF_NAME") or "main"
            subprocess.run(["git", "fetch", "-q", "origin", branch],
                           cwd=str(ROOT), check=True, capture_output=True, timeout=30)
            remote_docs = []
            for name in ("seen_ids.json", "radar.json", "history.json"):
                r = subprocess.run(["git", "show", f"FETCH_HEAD:docs/{name}"],
                                   cwd=str(ROOT), check=True, capture_output=True, text=True, timeout=15)
                remote_docs.append(json.loads(r.stdout))
            states.append(remote_docs[0])
            previous += list(remote_docs[1].get("news") or [])
            previous += list(remote_docs[2].get("items") or [])
        except Exception as e:
            log("Push: nie udało się sprawdzić zdalnego stanu:", type(e).__name__)
            return "brak potwierdzenia zdalnego stanu powiadomień"

    sudden = bool(item.get("synthetic") and str(item.get("id") or "").startswith("sudden_"))
    nid = item.get("id")
    # Only an item whose actual delivery failed may be retried. Freshness and delivered-notification
    # checks still apply; a different headline about the same event remains blocked.
    retry = {}
    for doc in (seen_doc, {"push_retry": (radar_doc.get("meta") or {}).get("push_retry") if isinstance(radar_doc, dict) else {}}):
        if isinstance(doc, dict) and isinstance(doc.get("push_retry"), dict):
            retry.update(doc["push_retry"])
    retry_at = _push_dt(retry.get(nid)) if nid else None
    if not sudden and retry_at is not None and timedelta(0) <= now - retry_at <= timedelta(minutes=15):
        states = [dict(st, seen={k: v for k, v in (st.get("seen") or {}).items() if k != nid},
                       seen_news=[o for o in (st.get("seen_news") or [])
                                  if not (isinstance(o, dict) and o.get("id") == nid)])
                  if isinstance(st, dict) else st for st in states]
        sent_process_ids = {id(p) for p in _PUSH_SENT_PROCESS}
        previous = [p for p in previous
                    if not (isinstance(p, dict) and p.get("id") == nid and id(p) not in sent_process_ids)]
    if sudden:
        for st in states:
            if not isinstance(st, dict):
                continue
            for a in list(st.get("sudden_move_alerts") or []):
                if isinstance(a, dict) and a.get("id") == nid:
                    return "powtórzony alert ruchu"
        if any(p.get("id") == nid for p in _PUSH_SENT_PROCESS):
            return "powtórzony alert ruchu"
        return ""
    if item.get("synthetic"):
        return "element syntetyczny"

    for st in states:
        if not isinstance(st, dict):
            continue
        for ev in st.get("notified_events") or []:
            if isinstance(ev, dict) and push_variant(item, ev):
                return "wcześniej wysłane powiadomienie o tym wydarzeniu"
        for key in ("notified", "seen"):
            mapping = st.get(key) or {}
            if nid and nid in mapping:
                return "wcześniej wysłana wiadomość" if key == "notified" else "wcześniej znana lub ponownie oceniona wiadomość"
        for old in st.get("seen_news") or []:
            if isinstance(old, dict) and push_variant(item, old):
                return "wcześniej znany wariant wiadomości"

    for old in previous:
        if isinstance(old, dict) and not old.get("synthetic") and push_variant(item, old):
            return "wcześniej znana lub ponownie oceniona wiadomość"
    return ""


def send_ntfy(topic: str, item: dict) -> bool:
    try:
        reason = push_block_reason(item, now_utc(), remote=True)
    except Exception as e:
        reason = "błąd kontroli powiadomienia: " + type(e).__name__
    if not reason:
        title_check = item.get("title_original") or item.get("title_pl") or ""
        if int(item.get("impact") or 0) < NOTIFY_MIN_IMPACT:
            reason = "wpływ poniżej progu powiadomienia"
        elif news_filter.market_colour(title_check):
            reason = "ogólny opis ruchu rynku"
        elif news_filter.is_aggregator(item) and not item.get("corroborated_by"):
            reason = "agregator bez potwierdzenia agencji"
    if reason:
        log(f"Push zablokowany ({reason}):", item.get("title_original") or item.get("title_pl") or "")
        return False
    ctx = _PUSH_CONTEXT or {}
    market_state = ctx.get("market_state")
    if market_state and not item.get("synthetic"):
        probe = dict(item)
        apply_news_quality([probe], now_utc(), market_state, ctx.get("evidence"))
        if probe.get("market_contradiction") or int(probe.get("impact") or 0) < NOTIFY_MIN_IMPACT:
            log("Push zablokowany (ocena jakości):", item.get("title_pl"))
            return False
    server = (os.environ.get("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")
    url = f"{server}/{urllib.parse.quote(topic)}"
    arrow = {"WZROSTOWY": "↗", "SPADKOWY": "↘"}.get(item.get("direction"), "→")
    title = f"US100 {item['category']} · wpływ {item['impact']}/5"
    body = (f"{item['title_pl']}\n{item.get('summary_pl', '')}\n"
            f"{arrow} {item.get('direction', 'NEUTRALNY')} · {item.get('time_pl', '')} (czas PL) · {item.get('source', '')}")
    headers = {
        "Title": "=?UTF-8?B?" + base64.b64encode(title.encode("utf-8")).decode("ascii") + "?=",
        "Priority": "urgent" if item["impact"] >= 5 else "high",
        "Tags": "rotating_light" if item["impact"] >= 5 else "warning",
        "Content-Type": "text/plain; charset=utf-8",
        "User-Agent": UA,
    }
    if item.get("url"):
        headers["Click"] = item["url"]
    token = os.environ.get("NTFY_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        req = urllib.request.Request(url, data=body.encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=20) as resp:
            ok = 200 <= resp.status < 300
            if not ok and item.get("id"):
                _NTFY_FAILED.add(item["id"])
            if ok:
                _PUSH_SENT_PROCESS.append(_push_compact(item))
            return ok
    except Exception as e:  # noqa
        log("ntfy błąd:", type(e).__name__)
        if item.get("id"):
            _NTFY_FAILED.add(item["id"])
        return False


# ----------------------------------------------------------------------------
# Główna logika
# ----------------------------------------------------------------------------

def rank(it) -> float:
    fresh = max(0.0, 1.0 - it["age_h"] / 48.0)
    return it["relevance"] + 4.0 * fresh



def qqq_live_change(qqq: dict | None, now: datetime) -> dict | None:
    """Wersja 1.12: żywa zmiana QQQ względem poprzedniego zamknięcia sesji oraz zmiana z ostatnich 15 minut.

    Liczona z ostatniej świecy 1m (także pre-market / after-hours). None, gdy QQQ nie ma świeżej świecy
    albo brak poprzedniego zamknięcia.
    """
    if not qqq or not qqq.get("bars"):
        return None
    if bar_age_sec(qqq, now) > QQQ_FRESH_SEC + 3 * 60:
        return None
    px, ts, chg = qqq_extended_quote(qqq)
    prev = qqq.get("prev_close")
    if px is None or not prev or chg is None or ts <= 0:
        return None
    bars = qqq["bars"]
    target = ts - 15 * 60
    ref = None
    for b in bars:
        if b["t"] <= target:
            ref = b
        else:
            break
    chg15 = None
    # świeca odniesienia nie starsza niż 25 min przed ostatnią (luki w danych)
    if ref is not None and target - ref["t"] <= 10 * 60 and ref["c"]:
        chg15 = (float(px) - float(ref["c"])) / float(ref["c"]) * 100.0
    hhmm = datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone(WARSAW).strftime("%H:%M")
    out = {
        "symbol": "QQQ",
        "price": round(float(px), 2),
        "prev_close": round(float(prev), 2),
        "change_pct": round(float(chg), 3),
        "time_pl": hhmm,
        "time_ts": int(ts),
        "label": f"QQQ na żywo: {pl_pct(float(chg))} ({hhmm}) · nie XTB",
    }
    if chg15 is not None:
        out["change_15m_pct"] = round(float(chg15), 3)
        out["change_15m_label"] = f"15 min: {pl_pct(float(chg15))}"
    return out


def displayed_price_is_live(market: dict) -> bool:
    """Wyświetlana cena jest na żywo tylko dla ^NDX w trakcie sesji USA."""
    return "na żywo" in str(market.get("label") or "")


def qqq_extended_quote(qqq: dict) -> tuple[float | None, int, float | None]:
    """Cena QQQ z ostatniej świecy (pre-market / after-hours) i zmiana względem poprzedniego zamknięcia."""
    px = qqq.get("last_bar_price") or qqq.get("fullday_price") or qqq.get("price")
    ts = int(qqq.get("last_bar_time") or qqq.get("time") or 0)
    prev = qqq.get("prev_close")
    chg = (float(px) - float(prev)) / float(prev) * 100.0 if px and prev else qqq.get("change_pct")
    return (float(px) if px else None), ts, chg


def nq_cash_close_ref(m15, now: datetime) -> float | None:
    if reference_close.enabled():
        return reference_close.nq_cash(sys.modules[__name__], m15, now)
    return _legacy_nq_cash_close_ref(m15, now)


def _legacy_nq_cash_close_ref(m15, now: datetime) -> float | None:
    """Cena NQ=F z ostatniego zakończonego zamknięcia sesji kasowej USA (16:00 ET / 13:00 ET w skrócony dzień).
    Pozwala liczyć zmianę % NQ=F względem zamknięcia ^NDX bez przekłamania przez bazę futures."""
    if m15 is None or len(m15) == 0:
        return None
    try:
        best_ts = None
        best_val = None
        now_utc_ts = now.astimezone(timezone.utc).timestamp()
        for idx, row in m15.iterrows():
            ts = idx.timestamp()
            if ts > now_utc_ts:
                continue
            dt_ny = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(NEW_YORK)
            close_h = 13 if dt_ny.date().isoformat() in US_CASH_EARLY_CLOSE else 16
            # Ostatnia świeca przed lub na zamknięciu sesji kasowej (15:45-16:00 ET)
            mins = dt_ny.hour * 60 + dt_ny.minute
            target = close_h * 60
            if target - 20 <= mins <= target + 5:
                # Nie bierz dzisiejszego zamknięcia, jeśli sesja kasowa jeszcze trwa
                if dt_ny.date() == now.astimezone(NEW_YORK).date() and now.astimezone(NEW_YORK).hour * 60 + now.astimezone(NEW_YORK).minute < target:
                    continue
                if best_ts is None or ts > best_ts:
                    c = float(row["Close"])
                    if c > 0 and not math.isnan(c):
                        best_ts = ts
                        best_val = c
        return best_val
    except Exception:
        return None


def macro_reminder_items(calendar: dict | None, now: datetime) -> list:
    """Wersja 1.14: przypomnienia w liście wiadomości na 15 min przed publikacją makro (wysoka/średnia ważność)."""
    out = []
    if not isinstance(calendar, dict):
        return out
    import calendar_feed as _cf
    calendar, _ = _cf.remove_false_fed_events(calendar)
    for e in calendar.get("events") or []:
        if e.get("importance") not in ("wysoka", "średnia"):
            continue
        try:
            t = datetime.fromisoformat(e.get("time_utc") or e.get("time_pl"))
        except Exception:
            continue
        mins = (t - now).total_seconds() / 60.0
        if 0 < mins <= 15.5:
            m_int = max(1, int(round(mins)))
            fc = f" (prognoza {e['forecast']})" if not news_filter.missing_value(e.get("forecast")) else ""
            out.append({
                "id": f"cal_rem_{e.get('id') or e.get('hour_pl')}",
                "source": "Kalendarz makro",
                "url": "",
                "title_original": f"Macro reminder {e.get('title_pl')} at {e.get('hour_pl')}",
                "published_at": now.astimezone(WARSAW).isoformat(timespec="minutes"),
                "time_pl": now.astimezone(WARSAW).strftime("%H:%M"),
                "title_pl": f"Za {m_int} min ({e.get('hour_pl')}): {e.get('title_pl')}{fc}",
                "summary_pl": "Zbliża się publikacja danych makroekonomicznych z USA – możliwa podwyższona zmienność na US100.",
                "category": "MAKRO",
                "impact": 4 if e.get("importance") == "wysoka" else 3,
                "direction": "NEUTRALNY",
                "sentiment_pl": "NEUTRALNA",
                "ai": "calendar",
                "synthetic": True,
                "event_time": t.isoformat(),
                "_published": now,
            })
    return out


def is_macro_countdown(n: dict) -> bool:
    if not isinstance(n, dict):
        return False
    return bool(n.get("ai") == "calendar" or str(n.get("id") or "").startswith("cal_rem_"))


def refresh_macro_countdowns(news: list, calendar: dict | None, now: datetime) -> list:
    """Usuwa wszystkie zapisane odliczania i wstawia aktualne tylko dla przyszłych wydarzeń."""
    out = [n for n in news if not is_macro_countdown(n)]
    return macro_reminder_items(calendar, now) + out


def detect_sudden_move(
    bars_1m: list | None,
    symbol: str,
    now: datetime,
    news: list,
    prev_alerts: list | None = None,
    cooldown_min: int = 30,
) -> dict | None:
    """Wersja 1.14: wykrywa nagły ruch żywego ^NDX lub QQQ (>=0,4% w 10 min lub >=0,6% w 30 min).
    Szanuje limit maks. 1 powiadomienia na 30 min na kierunek i dopisuje najbardziej prawdopodobną przyczynę."""
    if not bars_1m or len(bars_1m) < 3:
        return None
    ordered = sorted((b for b in bars_1m if b.get("t") and b.get("c")), key=lambda b: int(b["t"]))
    if len(ordered) < 3:
        return None
    last = ordered[-1]
    last_ts = int(last["t"])
    if abs(now.timestamp() - last_ts) > 6 * 60:
        return None
    last_px = float(last["c"])
    if last_px <= 0:
        return None

    def _chg(minutes: int, max_tol_min: int) -> float | None:
        target = last_ts - minutes * 60
        ref = None
        for b in ordered:
            if int(b["t"]) <= target:
                ref = b
            else:
                break
        if ref is None or (target - int(ref["t"])) > max_tol_min * 60:
            return None
        rc = float(ref["c"])
        return (last_px - rc) / rc * 100.0 if rc > 0 else None

    chg10 = _chg(10, 5)
    chg30 = _chg(30, 10)
    win_min = None
    chg = None
    if chg10 is not None and abs(chg10) >= 0.40:
        win_min, chg = 10, chg10
    elif chg30 is not None and abs(chg30) >= 0.60:
        win_min, chg = 30, chg30
    if chg is None:
        return None

    direction = "SPADKOWY" if chg < 0 else "WZROSTOWY"
    # Cooldown: maks. 1 alert na kierunek w ciągu cooldown_min minut
    for a in prev_alerts or []:
        if a.get("direction") != direction:
            continue
        try:
            at = datetime.fromisoformat(str(a.get("at")))
            if at.tzinfo is None:
                at = at.replace(tzinfo=timezone.utc)
            if (now - at).total_seconds() < cooldown_min * 60:
                return None
        except Exception:
            continue

    # Najbardziej prawdopodobna przyczyna: najnowsza ważna wiadomość lub odczyt makro z ostatnich 10 min
    cause_item = None
    for n in news or []:
        if n.get("synthetic"):
            continue
        if int(n.get("impact") or 0) < 3:
            continue
        t = n.get("_published")
        if t is None:
            try:
                t = datetime.fromisoformat(n.get("published_at") or "")
            except Exception:
                continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        age_min = (now - t).total_seconds() / 60.0
        if -1.0 <= age_min <= 10.5:
            score = (1 if n.get("macro_actual") else 0, int(n.get("impact") or 0), t.timestamp())
            if cause_item is None or score > cause_item[0]:
                cause_item = (score, t, n)

    if cause_item is not None:
        _, ct, cn = cause_item
        hhmm = ct.astimezone(WARSAW).strftime("%H:%M")
        cause_pl = f"Możliwa przyczyna ({hhmm}): {cn.get('title_pl') or cn.get('title_original')}"
    else:
        cause_pl = "bez jednoznacznej przyczyny"

    verb = "spadł" if chg < 0 else "wzrósł"
    wnow = now.astimezone(WARSAW)
    bucket = f"{wnow.strftime('%Y%m%d_%H')}_{wnow.minute // 30}"
    return {
        "id": f"sudden_{direction.lower()}_{bucket}",
        "source": f"Alert ruchu ({symbol} · nie XTB)",
        "url": "",
        "title_original": f"Sudden move {symbol} {chg:+.2f}% in {win_min}m",
        "published_at": wnow.isoformat(timespec="minutes"),
        "time_pl": wnow.strftime("%H:%M"),
        "title_pl": f"NAGŁY RUCH: US100 ({symbol}) {verb} o {pl_pct(abs(chg)).lstrip('+')} w {win_min} min",
        "summary_pl": cause_pl,
        "category": "NAGŁY RUCH",
        "impact": 5 if abs(chg) >= 0.80 else 4,
        "direction": direction,
        "sentiment_pl": sentiment_label(direction),
        "ai": "alert",
        "synthetic": True,
        "_published": now,
        "_sudden_move": True,
    }


def apply_realtime_sources(market: dict, now: datetime) -> dict:
    """Wersja 1.13: ^NDX w sesji USA; poza nią cena NQ=F, a trend i strzałka z QQQ lub NQ=F."""
    out = {"trend_obj": None, "move_bars": None, "source": "NQ=F"}
    qqq = ndx = None
    import futures_fallback as _ff_closed
    if not schedule_open(now):
        _ff_closed.sanitize_closed_market(sys.modules[__name__], market, now)
    try:
        qqq = fetch_chart("QQQ", "1m", "1d")
    except Exception as e:  # noqa
        log("QQQ 1m niedostępne:", e)
    try:
        ndx = fetch_chart("^NDX", "1m", "1d")
    except Exception as e:  # noqa
        log("^NDX 1m niedostępne:", e)
    choice = choose_live_sources(qqq, ndx, now)
    import futures_fallback
    out["primary_futures_problem"] = futures_fallback.feed_problem(sys.modules[__name__], market, now)
    out["qqq"] = qqq
    out["ndx"] = ndx
    out["source"] = choice["trend"]
    out["phase"] = choice.get("phase")
    log(f"Źródła na żywo: faza {choice.get('phase')}, trend {choice['trend']}, cena {choice['price']}, "
        f"QQQ świeca {bar_age_sec(qqq, now):.0f}s, ^NDX wiek {chart_age_sec(ndx, now):.0f}s")

    trend_chart_15 = None
    if choice["trend"] == "^NDX":
        try:
            trend_chart_15 = fetch_chart("^NDX", "15m", "5d")
        except Exception as e:  # noqa
            log("^NDX 15m niedostępne:", e)
    elif choice["trend"] == "QQQ":
        try:
            trend_chart_15 = fetch_chart("QQQ", "15m", "5d")
        except Exception as e:  # noqa
            log("QQQ 15m niedostępne:", e)

    if choice["trend"] == "QQQ" and qqq is not None:
        out["move_bars"] = qqq["bars"]
    elif choice["trend"] == "^NDX":
        # QQQ też jest na żywo w sesji i ma ciągłą historię 1m od pre-marketu (NDX startuje dopiero o 15:30).
        if choice["qqq_live"] and qqq is not None:
            out["move_bars"] = qqq["bars"]
        elif ndx is not None:
            out["move_bars"] = ndx["bars"]

    if trend_chart_15 is not None and trend_chart_15.get("frame") is not None and len(trend_chart_15["frame"]) >= 30:
        src = choice["trend"]
        if src == "QQQ":
            live_price, tsec, chg = qqq_extended_quote(qqq)
        else:
            live_price = ndx["price"]
            chg = ndx.get("change_pct")
            tsec = int(ndx.get("last_bar_time") or ndx["time"])
        if live_price is None:
            live_price = market.get("price")
        if chg is None:
            chg = market.get("change_pct") or 0.0
        tr = compute_trend(trend_chart_15["frame"], float(chg), float(live_price) if live_price else None)
        hhmm = datetime.fromtimestamp(int(tsec), tz=timezone.utc).astimezone(WARSAW).strftime("%H:%M")
        tr["basis"] = f"Trend na żywo: {src} {hhmm}"
        tr["source"] = src
        tr["source_time_pl"] = hhmm
        tr["source_change_pct"] = round(float(chg), 3)
        if src == "QQQ":
            phase_pl = {"pre": "przed sesją", "post": "po sesji"}.get(choice.get("phase"), "")
            tr["detail"] = (tr.get("detail") or "") + f" · QQQ {pl_pct(float(chg))}" + (f" ({phase_pl})" if phase_pl else "")
        out["trend_obj"] = tr
        out["trend_chart_15"] = trend_chart_15
    else:
        # zapas: NQ=F, z uczciwą etykietą opóźnienia
        pass

    if choice["price"] == "^NDX" and ndx is not None and ndx.get("price"):
        market["symbol"] = "^NDX"
        market["label"] = "US100 (^NDX · na żywo · nie XTB)"
        market["note"] = "Cena indeksu Nasdaq 100 (^NDX) z Yahoo Finance na żywo – może różnić się od ceny US100 na XTB."
        market["price"] = float(ndx["price"])
        if ndx.get("prev_close"):
            market["prev_close"] = float(ndx["prev_close"])
        if ndx.get("change_pct") is not None:
            market["change_pct"] = float(ndx["change_pct"])
        market["last_trade_time"] = datetime.fromtimestamp(int(ndx.get("last_bar_time") or ndx["time"]), tz=timezone.utc)
        market["day_high"] = ndx.get("day_high")
        market["day_low"] = ndx.get("day_low")
        market["data_stale"] = False
        market["change_reference"] = NDX_CHANGE_REF
        market.pop("change_from", None)
        market.pop("change_basis", None)
        market["price_provider"] = "Yahoo Finance"
        if out.get("primary_futures_problem"):
            market["futures_feed"] = {
                "problem": out["primary_futures_problem"], "attempts": [],
                "resolved_by": "^NDX na żywo",
            }
    else:
        import futures_fallback
        initial_bars = market.pop("_initial_futures_1m", None)
        if initial_bars:
            out["futures_1m"] = initial_bars
        initial = bool(market.pop("_initial_fallback", False))
        if initial and not market.get("index_close_fallback") and market.get("price"):
            futures_fallback.fill_futures_range(sys.modules[__name__], market, now)
        if not initial:
            original_market = dict(market)
            try:
                futures_fallback.apply(sys.modules[__name__], market, now, out, ndx, qqq)
            except Exception as e:
                log("Błąd zapasowych źródeł NQ=F:", repr(e))
                market.clear()
                market.update(original_market)
        if market.get("index_close_fallback"):
            futures_fallback.finish_index_close(sys.modules[__name__], market, now, out, choice, qqq)
            return out
        market.pop("closed_session_change", None)
        if not schedule_open(now):
            futures_fallback.sanitize_closed_market(sys.modules[__name__], market, now)
            futures_fallback.fill_futures_range(sys.modules[__name__], market, now)
        age_min = max(0.0, (now - market["last_trade_time"]).total_seconds() / 60.0)
        market["symbol"] = "NQ=F"
        market.pop("session_closed", None)
        market["market_open"] = schedule_open(now)
        market["data_stale"] = futures_price_stale(now, market["last_trade_time"])
        market.pop("change_from", None)
        market.pop("change_basis", None)
        qqq_live = qqq_live_change(qqq, now)
        closed_ref = None
        if not market["market_open"] and reference_close.enabled() and market.get("price"):
            _u = sys.modules[__name__]
            _rd = reference_close.closed_futures_day(_u, market, now)
            closed_ref = reference_close.closed_futures_reference(_u, _rd)
        if closed_ref:
            import futures_fallback as _ff
            market["prev_close"] = float(closed_ref["value"])
            market["change_pct"] = (float(market["price"]) / float(closed_ref["value"]) - 1.0) * 100.0
            market["change_reference"] = NQ_CHANGE_REF
            _last = market.get("last_trade_time")
            _session = (_ff.futures_session_date(_last) if isinstance(_last, datetime)
                        else reference_close.latest_closed_futures_day(sys.modules[__name__], now))
            while _session.weekday() >= 5 or _session.isoformat() in CME_FULL_HOLIDAYS:
                _session -= timedelta(days=1)
            market["closed_session_change"] = _session.isoformat()
            market["change_basis"] = {"symbol": "NQ=F", "price": round(float(market["price"]), 4),
                                      "reference": round(float(closed_ref["value"]), 4)}
            _range = reference_close.STATE["cache"].get(("cnbc_quote_range", _session.isoformat()))
            if _range:
                futures_fallback.apply_closed_quote_range(sys.modules[__name__], market, now, _range)
        elif qqq_live is not None and qqq_live.get("change_pct") is not None:
            market["change_pct"] = float(qqq_live["change_pct"])
            market["change_reference"] = QQQ_CHANGE_REF
            # Zmiana pochodzi z QQQ: równoważny poziom odniesienia w skali NQ=F.
            factor = 1.0 + float(qqq_live["change_pct"]) / 100.0
            if factor > 0 and market.get("price"):
                market["prev_close"] = float(market["price"]) / factor
            market["change_from"] = "QQQ"
            market["change_basis"] = {
                "symbol": "QQQ",
                "price": round(float(qqq_live["price"]), 4),
                "reference": round(float(qqq_live["prev_close"]), 4),
            }
        else:
            cash_ref = nq_cash_close_ref(market.get("m15"), now)
            if cash_ref and cash_ref > 0:
                market["prev_close"] = float(cash_ref)
                market["change_pct"] = (float(market["price"]) - float(cash_ref)) / float(cash_ref) * 100.0
                market["change_reference"] = NQ_SESSION_CHANGE_REF
            else:
                original = str(market.get("change_reference") or "")
                if not original or "NDX" in original or "QQQ" in original:
                    market["change_reference"] = "vs wcześniejsze notowanie NQ=F"
        if not market.get("change_basis") and market.get("prev_close") and market.get("price"):
            market["change_basis"] = {
                "symbol": "NQ=F",
                "price": round(float(market["price"]), 4),
                "reference": round(float(market["prev_close"]), 4),
            }
        provider = market.get("price_provider") or "Yahoo Finance"
        if market["market_open"]:
            _, desc = futures_fallback_age(market, now)
            market["label"] = f"US100 (NQ=F · {desc} · nie XTB)"
            if provider != "Yahoo Finance":
                market["label"] = market["label"].replace("NQ=F · ", f"NQ=F · {provider} · ", 1)
            note = f"Cena kontraktu futures NQ=F z {provider}: {desc}; może różnić się od XTB."
            market["price_delay_note"] = f"opóźn. ~{age_min:.0f} min"
        else:
            market["label"] = NQ_CLOSED_LABEL
            note = f"Ostatnie notowanie kontraktu futures NQ=F z {provider}; kontrakty CME są teraz nieczynne. Cena może różnić się od XTB."
        if out["trend_obj"] is not None and choice["trend"] == "QQQ":
            note += " Tendencja i strzałka 'teraz' są liczone na żywo z QQQ."
        else:
            out["source"] = "NQ=F"
            out["move_bars"] = None
            note += " Tendencja i strzałka 'teraz' są liczone z NQ=F."
        ref = market.get("change_reference")
        if market.get("change_from") == "QQQ" and market.get("change_basis"):
            b = market["change_basis"]
            note += (" Podana zmiana procentowa dotyczy QQQ względem jego poprzedniego zamknięcia ("
                     + pl_number(float(b["reference"]), 2) + "), a nie NQ=F.")
        elif ref and market.get("prev_close"):
            note += f" Zmiana {ref}: {pl_number(float(market['prev_close']), 2)}."
        market["note"] = note
    return out


def _night_ai(now: datetime) -> bool:
    h = now.astimezone(WARSAW).hour
    return h >= 23 or h < 8


def _us_open_window(now: datetime) -> bool:
    t = now.astimezone(WARSAW)
    m = t.hour * 60 + t.minute
    return t.weekday() < 5 and 14 * 60 + 30 <= m < 16 * 60 + 30


def _needs_preentry_ai(now: datetime, last_at) -> bool:
    """Jedno odświeżenie AI między 15:15 a 15:25 czasu polskiego."""
    t = now.astimezone(WARSAW)
    if t.weekday() >= 5:
        return False
    start = t.replace(hour=15, minute=15, second=0, microsecond=0)
    end = t.replace(hour=15, minute=25, second=0, microsecond=0)
    if not (start <= t < end):
        return False
    try:
        return datetime.fromisoformat(last_at) < start
    except Exception:
        return True


def news_ai_key(it: dict) -> str:
    return str(it.get("id")) + ":" + hashlib.sha1((it.get("title") or "").encode("utf-8")).hexdigest()[:8]


def should_refresh_news_ai(state: dict, candidates: list, now: datetime) -> bool:
    submitted = set(state.get("submitted_news") or [])
    fresh = [it for it in candidates if news_ai_key(it) not in submitted]
    if not fresh:
        return False
    since_try = _minutes_since(state.get("last_attempt_at"), now)
    if state.get("last_ok") is False:
        pause = 29 if state.get("rate_limited") else 9
        if since_try < pause:
            return False
    since_ok = _minutes_since(state.get("last_success_at"), now)
    if _needs_preentry_ai(now, state.get("last_success_at")):
        return True
    interval = 59 if _night_ai(now) else (14 if _us_open_window(now) else 29)
    urgent = False
    for it in fresh:
        pub = it.get("published")
        recent = isinstance(pub, datetime) and 0 <= (now - pub).total_seconds() <= 2 * 3600
        if recent and driver_score(it) >= 3:
            urgent = True
            break
    if urgent:
        interval = min(interval, 29 if _night_ai(now) else (4 if _us_open_window(now) else 14))
    return since_ok >= interval


def _analysis_frequent_window(now: datetime) -> bool:
    """Cała sesja USA oraz czas przed otwarciem, według godzin giełdy."""
    phase = us_session_phase(now)
    return phase == "regular" or (_us_open_window(now) and phase != "closed_day")


def should_refresh_analysis_ai(state: dict, now: datetime) -> bool:
    last = state.get("analysis_ai_attempt_at")
    if _minutes_since(state.get("last_attempt_at"), now) < 29 and state.get("rate_limited") and state.get("last_ok") is False:
        # Inny model nadal może być dostępny, jeśli część modeli nie zwróciła 429.
        if all(m in _GEMINI_LIMITS for m in gemini_models()):
            return False
    if _needs_preentry_ai(now, last):
        return True
    interval = 59 if _night_ai(now) else (14 if _analysis_frequent_window(now) else 29)
    if _analysis_frequent_window(now) and state.get("analysis_ai_failed") and _minutes_since(last, now) >= 9:
        # Po przejściowym błędzie spróbuj ponownie nieco wcześniej.
        return True
    return _minutes_since(last, now) >= interval


def cached_news_translation(it: dict, prev_news: dict, history_by_title: dict) -> dict | None:
    """Zachowaj wcześniejsze polskie tłumaczenie tego samego nagłówka."""
    original = it.get("title") or ""
    valid = []
    for p in [prev_news.get(it.get("id")), history_by_title.get(original)]:
        if not isinstance(p, dict) or (p.get("title_original") or "") != original:
            continue
        title = p.get("title_pl")
        if not isinstance(title, str) or not title.strip():
            continue
        if p.get("ai") == "gemini" or p.get("translated_by") in ("mt", "gemini", "manual"):
            valid.append(p)
    if not valid:
        return None
    chosen = next((p for p in valid if p.get("ai") == "gemini"), valid[0])
    out = {k: chosen.get(k) for k in ("title_pl", "summary_pl", "category", "impact", "direction", "ai")}
    if chosen.get("translated_by"):
        out["translated_by"] = chosen["translated_by"]
    if any(out.get(k) is None for k in ("category", "impact", "direction", "ai")):
        rules = rule_classify(it)
        for k in ("category", "impact", "direction"):
            if out.get(k) is None:
                out[k] = rules.get(k)
        out["ai"] = out.get("ai") or "fallback"
    return out


def select_news_candidates(relevant: list, now: datetime) -> list:
    """Top 35 plus najnowsze ważne depesze, które nie mogą zginąć przez ranking słów kluczowych."""
    import news_durable
    relevant = [it for it in relevant if not news_durable.candidate_expired(it, now)]
    out = list(relevant[:35])
    ids = {it["id"] for it in out}
    extra = []
    for it in relevant[35:]:
        c = it.get("_rel") or news_filter.classify(it["title"])
        age = (now - it["published"]).total_seconds() / 3600.0
        if -0.1 <= age <= 3 and c.get("keep") and (
                int(c.get("impact") or 0) >= 4 or
                (c.get("macro_actual") and int(c["macro_actual"].get("impact") or 0) >= 3)):
            extra.append(it)
    extra.sort(key=lambda it: (int((it.get("_rel") or {}).get("impact") or 0), it["published"].timestamp()), reverse=True)
    for it in extra[:10]:
        if it["id"] not in ids:
            out.append(it)
            ids.add(it["id"])
    # Rezerwuj kilka miejsc dla konkretnych wydarzeń z całego okresu zamknięcia rynku.
    import news_shipping
    reserved = []
    seen_topics = set()
    for it in sorted(relevant[35:], key=lambda x: x["published"], reverse=True):
        if it["id"] in ids:
            continue
        age = (now - it["published"]).total_seconds() / 3600
        if not (-0.1 <= age <= 36):
            continue
        t = it["title"]
        c = it.get("_rel") or news_filter.classify(t)
        loc = news_shipping.incident(t)
        if not c.get("keep") or not (loc or (news_durable.hard_event(t) and int(c.get("impact") or 0) >= 3)):
            continue
        topic = loc or t.lower()
        if topic in seen_topics:
            continue
        seen_topics.add(topic)
        reserved.append(it)
        if len(reserved) >= 6:
            break
    out.extend(reserved)
    return out


def apply_oil_reaction(news: list, now: datetime) -> None:
    """Główny odczyt EIA ma wpływ 4 tylko przy skrajnym zaskoczeniu i wyraźnym ruchu ropy."""
    pending = []
    for n in news:
        ma = n.get("macro_actual")
        if isinstance(ma, dict) and ma.get("secondary") and ma.get("extreme_surprise"):
            t = _news_time(n)
            if t is not None and -5 * 60 <= (now - t).total_seconds() <= 3 * 3600:
                pending.append((n, t))
    if not pending:
        return
    bars = None
    for symbol in ("CL=F", "BZ=F"):
        try:
            c = fetch_chart(symbol, "5m", "1d")
            if c.get("bars"):
                bars = c["bars"]
                break
        except Exception as e:  # noqa
            log("Notowania ropy niedostępne:", symbol, repr(e))
    if not bars:
        return
    for n, t in pending:
        ts = t.timestamp()
        before = [b for b in bars if ts - 20 * 60 <= b["t"] < ts]
        after = [b for b in bars if ts <= b["t"] <= min(now.timestamp(), ts + 60 * 60)]
        if not before or not after or not before[-1]["c"]:
            continue
        base = float(before[-1]["c"])
        move = max(((float(b["c"]) / base - 1.0) * 100.0 for b in after), key=abs)
        if abs(move) >= 2.0:
            ma = dict(n["macro_actual"])
            ma["impact"] = 4
            ma["oil_move_pct"] = round(move, 2)
            n["macro_actual"] = ma
            n["impact"] = 4
            n["category"] = "WAŻNE"


NYT_BACKFILL = [
    {
        "title_original": "SpaceX covertly used Claude to train Grok. SpaceX and Tesla relied on Claude to help with work and coding - NYT. $SPCX $ANT $TSLA",
        "title_pl": "NYT: SpaceX potajemnie używał modelu Claude do trenowania Groka; SpaceX i Tesla korzystały z Claude przy pracy i programowaniu",
        "summary_pl": "Doniesienie zwiększyło niepewność wokół korzystania z modeli AI przez firmy technologiczne.",
        "published_at": "2026-12-30T16:32+01:00",
        "url": "https://www.financialjuice.com/News/9911836/SpaceX-covertly-used-Claude-to-train-Grok-SpaceX-and-Tesla-relied-on-Claude-to-help-with-work-and-coding---NYT-SPCX-ANT-TSLA.aspx?xy=rss",
    },
    {
        "title_original": "Anthropic cut SpaceX, Tesla off from models last month - NYT $SPCX $ANT $TSLA",
        "title_pl": "NYT: Anthropic w zeszłym miesiącu odciął SpaceX i Teslę od swoich modeli",
        "summary_pl": "Utrata dostępu do modeli AI może być niekorzystna dla firm, które z nich korzystały.",
        "published_at": "2026-12-30T16:34+01:00",
        "url": "https://www.financialjuice.com/News/9911837/Anthropic-cut-SpaceX-Tesla-off-from-models-last-month---NYT-SPCX-ANT-TSLA.aspx?xy=rss",
    },
]


def is_nyt_backfill_story(n: dict) -> bool:
    t = _news_time(n)
    if t is None or t.astimezone(WARSAW).date().isoformat() != "2026-12-30":
        return False
    return news_filter.story_key(n.get("title_original") or "") in (
        "spacex-claude-grok-training", "spacex-anthropic-cutoff")


def nyt_backfill_items(now: datetime) -> list:
    out = []
    for b in NYT_BACKFILL:
        dt = datetime.fromisoformat(b["published_at"])
        out.append({
            "id": item_id({"title": b["title_original"], "url": b["url"]}),
            **b,
            "time_pl": pl_datetime_short(dt, now),
            "datetime_pl": dt.strftime("%d.%m.%Y %H:%M"),
            "source": "FinancialJuice",
            "category": "WAŻNE",
            "impact": 4,
            "direction": "SPADKOWY",
            "sentiment_pl": "NIEKORZYSTNA",
            "ai": "fallback",
            "translated_by": "manual",
        })
    return out


def apply_nyt_backfill(items: list, now: datetime, with_published: bool = False) -> list:
    """Uzupełnia dwie depesze NYT i zachowuje ich poprawne polskie tłumaczenia."""
    canonical = {news_filter.story_key(b["title_original"]): b for b in nyt_backfill_items(now)}
    out = []
    present = set()
    for n in items:
        t = _news_time(n)
        key = news_filter.story_key(n.get("title_original") or "")
        if key in canonical and t is not None and t.astimezone(WARSAW).date().isoformat() == "2026-12-30":
            if key not in present:
                b = dict(canonical[key])
                if not with_published:
                    b.pop("time_pl", None)
                    b.pop("translated_by", None)
                if with_published:
                    b.pop("datetime_pl", None)
                    b["_published"] = datetime.fromisoformat(b["published_at"])
                    b["_driver"] = 0
                out.append(b)
                present.add(key)
            continue
        out.append(n)
    for key, b0 in canonical.items():
        if key in present:
            continue
        dt = datetime.fromisoformat(b0["published_at"])
        age = (now - dt).total_seconds()
        limit = 6 * 3600 if with_published else HISTORY_KEEP_DAYS * 86400
        if 0 <= age <= limit:
            b = dict(b0)
            if with_published:
                b.pop("datetime_pl", None)
                b["_published"] = dt
                b["_driver"] = 0
            else:
                b.pop("time_pl", None)
                b.pop("translated_by", None)
            out.insert(0, b)
    return out


def preserve_first_news_times(raw: list, previous: list, now: datetime) -> None:
    known = {}
    for p in previous or []:
        if not isinstance(p, dict) or p.get("synthetic"):
            continue
        t = _push_dt(p.get("release_published_at")) or _push_dt(p.get("published_at"))
        if t is None:
            continue
        for key in filter(None, (p.get("id"), norm_title(p.get("title_original") or ""))):
            if key not in known or t < known[key]:
                known[key] = t
    for it in raw or []:
        t = it.get("published")
        if not isinstance(t, datetime) or it.get("published_missing"):
            continue
        candidates = [known[k] for k in (it.get("id"), norm_title(it.get("title") or "")) if k and k in known]
        if not candidates:
            continue
        old = min(candidates)
        if t.tzinfo is not None and old < t - timedelta(minutes=1) and (now - old) <= timedelta(hours=72):
            it["published"] = old
            it["age_h"] = max(0.0, (now - old).total_seconds() / 3600.0)


def restore_first_release_headlines(news: list, raw: list, previous: list, calendar: dict | None,
                                    now: datetime) -> list:
    """Zachowuje pierwszą wiarygodną depeszę każdej niedawnej ważnej publikacji makro."""
    pool = list(raw or []) + [n for n in previous or [] if isinstance(n, dict)]
    pool += list(news or [])
    out = list(news or [])
    for event, chosen in macro_release.first_headlines(calendar, pool, now, minutes=120):
        title = macro_release.title_of(chosen)
        cid = chosen.get("id") or item_id({"title": title, "url": chosen.get("url") or ""})
        existing = next((n for n in out if n.get("id") == cid or
                         norm_title(n.get("title_original") or "") == norm_title(title)), None)
        if existing is not None:
            existing["_release_first"] = True
            exact = macro_release.time_of(chosen)
            if exact is not None:
                existing["release_published_at"] = exact.astimezone(WARSAW).isoformat(timespec="seconds")
            continue
        stored = next((n for n in list(previous or []) if isinstance(n, dict) and
                       (n.get("id") == cid or norm_title(n.get("title_original") or "") == norm_title(title))), None)
        t = macro_release.time_of(chosen)
        if t is None:
            continue
        if stored is not None:
            n = dict(stored)
            n["_published"] = t
        else:
            c = news_filter.classify(title)
            rr = rule_classify({"title": title, "desc": chosen.get("desc") or "",
                                "source": chosen.get("source") or "", "relevance": chosen.get("relevance", 0),
                                "age_h": max(0.0, (now - t).total_seconds() / 3600)})
            n = {
                "id": cid,
                "source": chosen.get("source") or "",
                "url": chosen.get("url") or "",
                "title_original": title,
                "published_at": t.astimezone(WARSAW).isoformat(timespec="minutes"),
                "time_pl": pl_datetime_short(t, now),
                "title_pl": rr.get("title_pl") or "",
                "summary_pl": f"Pierwsza depesza po publikacji: {event.get('title_pl')}.",
                "category": "MAKRO",
                "impact": int(c.get("impact") or 3) if c.get("keep") else 3,
                "direction": c.get("direction") or "NEUTRALNY",
                "ai": "fallback",
                "_published": t,
                "_driver": 0,
            }
            ma = c.get("macro_actual") or news_filter.parse_macro_actual(title)
            if ma:
                n["macro_actual"] = ma
                n["title_pl"] = analysis_concrete.format_macro(ma)
                n["ai"] = "macro"
        n["_release_first"] = True
        n["release_published_at"] = t.astimezone(WARSAW).isoformat(timespec="seconds")
        out.insert(0, n)
        log("Przywrócono pierwszą depeszę ważnej publikacji makro:", title)
    return out


def limit_news(news: list, now: datetime, limit: int = MAX_NEWS) -> list:
    """Zachowuje limit, ale nie usuwa świeżych, uzupełnionych depesz."""
    import news_durable
    import news_events
    news = news_durable.select(news, now, remember=news_events._remember)
    if len(news) <= limit:
        return news
    pinned_ids = {n.get("id") for n in news if n.get("_release_first")}
    # Nowe, konkretne wydarzenia nie mogą przegrać z mniej ważnymi opisami rynku.
    important = [
        n for n in news
        if not n.get("synthetic") and news_durable.item_time(n) is not None
        and (now - news_durable.item_time(n)).total_seconds() <= 36 * 3600
        and int(n.get("impact") or 0) >= 3
        and news_durable.hard_event(news_durable.item_title(n))
    ]
    important.sort(key=lambda n: news_durable.priority(n, now), reverse=True)
    important_topics = set()
    import news_shipping
    for n in important:
        t = news_durable.item_title(n)
        topic = news_shipping.incident(t) or n.get("id")
        if topic in important_topics:
            continue
        important_topics.add(topic)
        pinned_ids.add(n.get("id"))
        if len(important_topics) >= min(3, max(0, limit - 1)):
            break
    for b in nyt_backfill_items(now):
        age = (now - datetime.fromisoformat(b["published_at"])).total_seconds()
        if 0 <= age <= 6 * 3600:
            pinned_ids.add(b["id"])
    out = list(news[:limit])
    missing = [n for n in news[limit:] if n.get("id") in pinned_ids]
    for n in missing:
        for i in range(len(out) - 1, -1, -1):
            if out[i].get("id") not in pinned_ids and not out[i].get("synthetic"):
                out.pop(i)
                break
        out.append(n)
    return out


def main() -> int:
    try:
        return _main()
    finally:
        reference_close.stop()


def _main() -> int:
    DOCS.mkdir(parents=True, exist_ok=True)
    dry = os.environ.get("RADAR_DRY_RUN") == "1"
    now = now_utc()
    prev = load_json(RADAR_PATH, {}) or {}
    # Zewnętrzny harmonogram i harmonogram GitHuba mogą uruchomić workflow prawie jednocześnie.
    # Jeśli poprzednia aktualizacja była mniej niż 2 minuty temu, pomiń to uruchomienie.
    try:
        min_gap = float(os.environ.get("RADAR_MIN_GAP_SEC") or "120")
        prev_upd = datetime.fromisoformat(prev.get("updated_at")) if prev.get("updated_at") else None
        if not dry and prev_upd is not None and 0 <= (now - prev_upd).total_seconds() < min_gap:
            log(f"Poprzednia aktualizacja {prev.get('updated_at')} była mniej niż {int(min_gap)} s temu - pomijam.")
            return 0
    except Exception:
        pass
    seen_doc = load_json(SEEN_PATH, {}) or {}
    if not isinstance(seen_doc, dict):
        seen_doc = {}
    seen: dict = seen_doc.get("seen", {}) or {}
    _TRANSLATE_CACHE.update({k: v for k, v in (seen_doc.get("translations") or {}).items() if isinstance(v, str)})
    import news_cleanup_midday as _nc_cache
    for _ck, _cv in list(_TRANSLATE_CACHE.items()):
        if isinstance(_cv, str):
            _TRANSLATE_CACHE[_ck] = _nc_cache.polish(_ck, _cv)
    notified: dict = seen_doc.get("notified", {}) or {}
    notified_events: list = [e for e in (seen_doc.get("notified_events") or []) if isinstance(e, dict)]
    first_run = not bool(seen_doc.get("initialized"))
    global _PUSH_CONTEXT
    _PUSH_SENT_PROCESS.clear()
    initial_history = load_json(HISTORY_PATH, {}) or {}
    _PUSH_CONTEXT = {
        "state": {
            "seen": dict(seen), "notified": notified, "notified_events": notified_events,
            "sudden_move_alerts": list(seen_doc.get("sudden_move_alerts") or []),
            "seen_news": list(seen_doc.get("seen_news") or []),
        },
        "previous": [_push_compact(n) for n in
                     list(prev.get("news") or []) +
                     list(initial_history.get("items") or [] if isinstance(initial_history, dict) else [])
                     if isinstance(n, dict)],
    }

    # --- rynek ---
    reference_close.start(sys.modules[__name__], now, prev)
    market_ok = True
    try:
        market = fetch_market()
        market["symbol"] = "NQ=F"
        market["label"] = NQ_DELAYED_LABEL if market.get("market_open") else NQ_CLOSED_LABEL
        market["note"] = "Cena kontraktu futures NQ=F z Yahoo Finance – może różnić się od ceny US100 na XTB."
        trend = compute_trend(market["m15"], market["change_pct"], market["price"])
        live_info = apply_realtime_sources(market, now)
        if live_info.get("trend_obj") is not None:
            trend = live_info["trend_obj"]
        else:
            if (market.get("futures_feed") or {}).get("resolved_by") or market.get("_futures_source_changed"):
                trend = compute_trend(market["m15"], market["change_pct"], market["price"])
            if market.get("index_close_fallback"):
                trend["source"] = "^NDX"
                trend["basis"] = f"Trend: ^NDX ({market['index_close_label']}) · 15m"
                live_info["source"] = "^NDX"
            else:
                trend["source"] = "NQ=F"
                _, desc = futures_fallback_age(market, now)
                trend["basis"] = f"Trend: NQ=F ({desc}) · 15m"
        try:
            mv = None
            mv_symbol = live_info.get("source") or "NQ=F"

            def session_move(bars, symbol):
                bars = bars or []
                if symbol == "NQ=F":
                    import futures_fallback as ff
                    valid = [
                        b for b in bars
                        if schedule_open(datetime.fromtimestamp(int(b["t"]), tz=timezone.utc))
                        and int(b["t"]) <= now.timestamp()
                    ]
                    if valid:
                        last = max(int(b["t"]) for b in valid)
                        session = ff.futures_session_date(last)
                        valid = [b for b in valid if ff.futures_session_date(int(b["t"])) == session]
                    bars = valid
                return compute_move_now(bars)

            if live_info.get("move_bars"):
                initial_symbol = mv_symbol
                if initial_symbol == "^NDX":
                    q = live_info.get("qqq") or {}
                    initial_symbol = "QQQ" if q and live_info["move_bars"] is q.get("bars") else "^NDX"
                mv = session_move(live_info["move_bars"], initial_symbol)
                if mv_symbol == "^NDX":
                    q = live_info.get("qqq") or {}
                    mv_symbol = "QQQ" if q and live_info["move_bars"] is q.get("bars") else "^NDX"
            if mv is None:
                if market.get("index_close_fallback"):
                    mv_symbol = "^NDX"
                    mv = compute_move_now((live_info.get("ndx") or {}).get("bars") or [])
                elif live_info.get("futures_1m"):
                    mv_symbol = "NQ=F"
                    mv = session_move(live_info["futures_1m"], "NQ=F")
                elif market.get("price_provider") == "CNBC" or market.get("data_stale"):
                    mv = None
                    mv_symbol = "NQ=F"
                else:
                    mv = session_move(fetch_chart("NQ=F", "1m", "1d")["bars"], "NQ=F")
                    mv_symbol = "NQ=F"
            if mv:
                mv = dict(mv)
                mv["source"] = mv_symbol
                mv["basis"] = f"1m · ostatnie 25 min · {mv_symbol}"
                if not schedule_open(now) and mv_symbol == "NQ=F":
                    ended = datetime.fromtimestamp(int(mv["bar_ts"]), tz=timezone.utc).astimezone(WARSAW)
                    mv["label"] = "koniec sesji"
                    mv["basis"] = f"1m · ostatnie 25 min sesji do {ended:%d.%m %H:%M} · {mv_symbol}"
                trend["move_now"] = mv
        except Exception as e:  # noqa
            log("Strzałka 1m niedostępna:", e)
        if "move_now" not in trend and isinstance((prev.get("trend") or {}).get("move_now"), dict):
            old_mv = prev["trend"]["move_now"]
            try:
                mv_age = now.timestamp() - float(old_mv.get("bar_ts") or 0)
            except (TypeError, ValueError):
                mv_age = 1e9
            old_valid = True
            if not schedule_open(now) and old_mv.get("source", "NQ=F") == "NQ=F":
                try:
                    old_valid = schedule_open(datetime.fromtimestamp(float(old_mv.get("bar_ts") or 0), tz=timezone.utc))
                except (TypeError, ValueError, OverflowError):
                    old_valid = False
            if old_valid and (not schedule_open(now) or mv_age <= 30 * 60):
                if not schedule_open(now) and old_mv.get("source", "NQ=F") == "NQ=F":
                    old_mv = dict(old_mv)
                    ended = datetime.fromtimestamp(float(old_mv["bar_ts"]), tz=timezone.utc).astimezone(WARSAW)
                    old_mv["label"] = "koniec sesji"
                    old_mv["basis"] = f"1m · ostatnie 25 min sesji do {ended:%d.%m %H:%M} · NQ=F"
                trend["move_now"] = old_mv
    except Exception as e:  # noqa
        log("Dane rynkowe niedostępne:", e)
        market_ok = False
        pm = prev.get("market") or {}
        pt = prev.get("trend") or {}
        market = {
            "price": float(pm.get("price") or 0.0),
            "change_pct": float(pm.get("change_pct") or 0.0),
            "prev_close": float(pm.get("prev_close") or 0.0),
            "market_open": schedule_open(now),
            "data_stale": True,
            "last_trade_time": datetime.fromtimestamp(int(pm["last_trade_ts"]), tz=timezone.utc) if pm.get("last_trade_ts") else now,
            "day_high": pm.get("day_high"),
            "day_low": pm.get("day_low"),
        }
        if pm.get("change_reference"):
            market["change_reference"] = pm["change_reference"]
        for key in ("change_from", "change_basis", "closed_session_change", "day_range_session"):
            if pm.get(key):
                market[key] = pm[key]
        old_symbol = pm.get("symbol") or "NQ=F"
        market["symbol"] = old_symbol
        market["label"] = f"US100 ({old_symbol} · ostatnie dostępne notowanie · nie XTB)"
        market["note"] = (f"Nie udało się pobrać nowych notowań. Wyświetlana jest ostatnia zapisana cena {old_symbol} "
                          "z Yahoo Finance – może różnić się od ceny US100 na XTB.")
        live_info = {}
        trend = dict(pt) if pt else {"status": "KONSOLIDACJA", "basis": "15m · EMA20/50 + RSI", "detail": "brak danych"}
        if pt:
            trend["edge_strong"] = False
            trend["confirmed"] = False
        if pm.get("last_trade_pl"):
            market["last_trade_pl_prev"] = pm.get("last_trade_pl")

    # Sprawdź punkt odniesienia przed analizą i powiadomieniami.
    _early_ref = dict(market)
    try:
        _early_ref["live_qqq"] = (qqq_live_change(live_info.get("qqq"), now)
                                 if market_ok and not displayed_price_is_live(market) else None)
    except Exception:
        _early_ref["live_qqq"] = None
    _ref_problems, _ref_report = reference_close.validate(sys.modules[__name__], _early_ref, trend, now,
                                                         stale_time=None if market_ok else prev.get("updated_at"))
    if _ref_problems:
        log("Kontrola poprzedniego zamknięcia:", "; ".join(_ref_problems))
        # Zapisane, wcześniej zweryfikowane dane mogą pozostać oznaczone jako stare,
        # o ile bieżące źródła nie wykazują sprzeczności.
        contradicted = any(
            c.get("ok") is False and c.get("expected") is not None
            or (c.get("kind") == "zamknięcie sesji USA" and c.get("published") is not None and c.get("sources"))
            for c in (_ref_report.get("checks") or [])
        )
        carried = (reference_close.stale_fallback(market, prev)
                   if not market_ok and not contradicted else None)
        if carried:
            reference_close.STATE["carried"] = carried
            _ref_report = carried
        else:
            market, trend = reference_close.unavailable_market(sys.modules[__name__], market, now)
            market_ok = False
            live_info = {}
            _ref_report = {"status": "brak ceny", "problems": _ref_problems, "checks": [], "references": {}}

    # --- newsy ---
    raw_news, feed_status = fetch_news()
    # Odświeżenie tego samego artykułu przez wydawcę nie czyni go nową wiadomością.
    preserve_first_news_times(raw_news, list(prev.get("news") or []) +
                              list((initial_history or {}).get("items") or [] if isinstance(initial_history, dict) else []),
                              now)
    log("Kanały RSS:", "; ".join(feed_status))
    log(f"Unikalne newsy z ostatnich 72h: {len(raw_news)}")

    raw_news.sort(key=rank, reverse=True)
    # wersja 1.8: tylko wiadomości, które realnie mogą poruszyć US100
    feeds_ok = any("BLAD" not in s for s in feed_status)
    relevant_raw = []
    import news_events as _early_events
    for it in raw_news:
        c = news_filter.classify(it["title"])
        it["_rel"] = c
        if c["keep"] and not _early_events.is_noise(it):
            # wersja 1.9: istotna depesza FinancialJuice ma trafić do kandydatów, nawet gdy nie wymienia Nasdaq ani futures
            if it["source"] == "FinancialJuice":
                it["relevance"] = it.get("relevance", 0) + 12
            relevant_raw.append(it)
    relevant_raw.sort(key=rank, reverse=True)
    log(f"Filtr istotności: zostaje {len(relevant_raw)} z {len(raw_news)} nagłówków")
    import news_republished
    news_republished.reset(prev, now)
    relevant_raw = news_republished.filter_items(sys.modules[__name__], relevant_raw, now, network=False)
    candidates = select_news_candidates(relevant_raw, now)
    by_id = {it["id"]: it for it in raw_news}

    prev_news = {n.get("id"): n for n in (prev.get("news") or []) if isinstance(n, dict)}

    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    ai_used = "fallback"
    ai_note = ""
    ai_items: dict = {}
    ai_analysis = None

    new_for_ai = [it for it in candidates
                  if it["id"] not in prev_news or prev_news[it["id"]].get("ai") != "gemini"]
    prev_meta = prev.get("meta") or {}
    ai_state = dict(prev_meta.get("ai_state") or {})
    prev_is_gemini = (prev.get("analysis") or {}).get("source") == "gemini"
    _GEMINI_LIMITS.clear()
    limits = ai_state.get("limited_models") or {}
    if isinstance(limits, dict):
        _GEMINI_LIMITS.update({m: t for m, t in limits.items() if _minutes_since(t, now) < 15})

    translation_history = {}
    stored_history = load_json(HISTORY_PATH, {})
    if isinstance(stored_history, dict) and isinstance(stored_history.get("items"), list):
        for rec in stored_history["items"]:
            if isinstance(rec, dict) and rec.get("title_original") and rec.get("title_pl") and not title_needs_translation(rec):
                translation_history[rec["title_original"]] = rec

    # Ceny i wiadomości nadal odświeżają się co 5 minut; Gemini tylko dla nowych nagłówków.
    want_ai = should_refresh_news_ai(ai_state, candidates, now)
    if api_key and candidates:
        if want_ai:
            ai_state["last_attempt_at"] = now.isoformat(timespec="seconds")
            result, info = gemini_generate(build_prompt(candidates, trend, market), api_key)
            if result and isinstance(result.get("items"), list):
                ai_used = "gemini"
                ai_note = info
                for rr in result["items"]:
                    if isinstance(rr, dict) and rr.get("id") in by_id:
                        ai_items[rr["id"]] = rr
                if isinstance(result.get("analysis_pl"), str) and len(result["analysis_pl"].strip()) > 20:
                    ai_analysis = result["analysis_pl"].strip()
                ai_state["last_ok"] = True
                ai_state["rate_limited"] = False
                ai_state["last_success_at"] = now.isoformat(timespec="seconds")
                keys = [news_ai_key(it) for it in candidates]
                old_keys = [k for k in (ai_state.get("submitted_news") or []) if k not in set(keys)]
                ai_state["submitted_news"] = (old_keys + keys)[-300:]
            else:
                ai_note = info or "brak odpowiedzi"
                ai_state["last_ok"] = False
                ai_state["rate_limited"] = "HTTP 429" in str(info or "")
        else:
            if ai_state.get("last_ok") is False:
                ai_note = "Gemini: ostatnie zapytanie nie powiodło się, użyto zapisanych tłumaczeń"
            else:
                if ai_state.get("last_ok") is True:
                    ai_used = "gemini"
                ai_note = "bez nowych zapytań do Gemini (oszczędzanie limitu)"
    elif not api_key:
        ai_note = "brak GEMINI_API_KEY"

    news_out = []
    for it in candidates:
        base = {
            "id": it["id"],
            "source": it["source"],
            "url": it["url"],
            "title_original": it["title"],
            "published_at": it["published"].astimezone(WARSAW).isoformat(timespec="minutes"),
            "time_pl": pl_datetime_short(it["published"], now),
            "_published": it["published"],
        }
        if it.get("published_missing"):
            base["published_missing"] = True
        if it["id"] in ai_items:
            rr = ai_items[it["id"]]
            base.update({
                "title_pl": strip_html(str(rr.get("title_pl") or it["title"]))[:800],
                "summary_pl": strip_html(str(rr.get("summary_pl") or ""))[:1000],
                "category": clean_cat(rr.get("category")),
                "impact": clamp_impact(rr.get("impact")),
                "direction": clean_dir(rr.get("direction")),
                "ai": "gemini",
            })
        elif (cached_translation := cached_news_translation(it, prev_news, translation_history)) is not None:
            base.update(cached_translation)
        else:
            base.update(rule_classify(it))
            base["ai"] = "fallback"
        if not base.get("summary_pl"):
            base["summary_pl"] = rule_classify(it)["summary_pl"]
        news_out.append(base)

    if ai_items:
        chosen = [n for n in news_out if n["id"] in ai_items]
        rest = [n for n in news_out if n["id"] not in ai_items]
        # Gemini tłumaczy tylko część nagłówków; pominięcie nie oznacza, że wiadomość jest nieistotna.
        # O publikacji decyduje wspólna ocena i ranking poniżej.
        news_out = chosen + rest

    # wcześniejsze newsy z historii (do 48h), żeby lista nie skakała
    ids_now = {n["id"] for n in news_out}
    for pid, p in prev_news.items():
        if pid in ids_now or is_macro_countdown(p):
            continue
        try:
            pdt = datetime.fromisoformat(p["published_at"])
        except Exception:
            continue
        if pdt.tzinfo is None:
            pdt = pdt.replace(tzinfo=WARSAW)
        if (now - pdt).total_seconds() > 48 * 3600:
            continue
        q = dict(p)
        q["_published"] = pdt
        q["time_pl"] = pl_datetime_short(pdt, now)
        news_out.append(q)

    import news_durable as _restore_news
    for q in _restore_news.restore_important(news_out, stored_history, now):
        q["time_pl"] = pl_datetime_short(q["_published"], now)
        news_out.append(q)

    for n in news_out:
        t = n.get("title_original") or ""
        if t and is_evergreen(t):
            n["impact"] = min(int(n.get("impact") or 2), 2)
            if n.get("category") == "WAŻNE":
                n["category"] = "RYNEK"
            n["_evergreen"] = True
            continue
        drv = driver_score({"title": t})
        try:
            age_h = (now - n["_published"]).total_seconds() / 3600.0
        except Exception:
            age_h = 0.0
        # Rankuj według tej samej oceny, która później trafia do opublikowanych danych.
        initial_c = news_filter.classify(t) if t else None
        if initial_c and initial_c.get("keep"):
            n["impact"] = initial_c["impact"]
            n["category"] = news_filter.category_for(initial_c)
            if initial_c.get("macro_actual"):
                n["_driver"] = 0
                continue
        if drv >= 3 and age_h <= 12:
            n["impact"] = max(int(n.get("impact") or 2), 5)
            n["category"] = "WAŻNE"
        elif drv == 2 and age_h <= 12:
            n["impact"] = max(int(n.get("impact") or 2), 4)
        n["_driver"] = drv

    def final_rank(n):
        age_h = (now - n["_published"]).total_seconds() / 3600.0
        evergreen_penalty = 6.0 if n.get("_evergreen") else 0.0
        driver_bonus = 1.5 * n.get("_driver", 0) if age_h <= 12 else 0.0
        ma = news_filter.parse_macro_actual(n.get("title_original") or "")
        macro_actual_bonus = 0.0
        if age_h <= 2.0 and ma and int(ma.get("impact") or 0) >= 3:
            macro_actual_bonus = 4.0 if ma.get("secondary") else 6.0
        fresh_important = 0.0
        if -0.1 <= age_h <= 3.0 and int(n.get("impact") or 0) >= 4:
            fresh_important = 3.0
        return fresh_important + n.get("impact", 2) * 1.2 + max(0.0, 6.0 - age_h / 4.0) + (0.5 if n.get("ai") == "gemini" else 0) - evergreen_penalty + driver_bonus + macro_actual_bonus

    news_out.sort(key=final_rank, reverse=True)
    # wersja 1.6.1: podobne nagłówki o tym samym wydarzeniu z różnych redakcji -> jeden reprezentant
    before_cluster = len(news_out)
    news_out = cluster_similar_news(news_out)
    if len(news_out) < before_cluster:
        log(f"Podobne nagłówki: pominięto {before_cluster - len(news_out)} powtórzeń tego samego wydarzenia")
    # wersja 1.8: filtr istotności także dla newsów przeniesionych z poprzedniej aktualizacji;
    # ocena wpływu i kierunek według reguł (5/5 tylko dla naprawdę dużych wydarzeń)
    kept = []
    dropped_prev = 0
    for n in news_out:
        t = n.get("title_original") or n.get("title_pl") or ""
        c = news_filter.classify(t)
        if not c["keep"]:
            dropped_prev += 1
            continue
        n["impact"] = c["impact"]
        n["direction"] = c["direction"]
        n["category"] = news_filter.category_for(c)
        if c.get("macro_actual"):
            ma = c["macro_actual"]
            n["macro_actual"] = ma
            n["title_pl"] = analysis_concrete.format_macro(ma)
            n.pop("translated_by", None)
            n["summary_pl"] = f"Odczyt makro USA ({n.get('source', 'FinancialJuice')}): {n['title_pl']}."
            if ma.get("secondary"):
                n["summary_pl"] = "Drugorzędny odczyt z rynku ropy, tylko pośrednio wpływający na US100."
            n["ai"] = "macro"
        n.pop("_evergreen", None)
        kept.append(n)
    news_out = kept
    if dropped_prev:
        log(f"Filtr istotności: pominięto {dropped_prev} mniej ważnych wiadomości")
    news_out = news_filter.collapse_stories(
        news_out,
        lambda n: n.get("title_original") or n.get("title_pl") or "",
        lambda n: int(n.get("impact") or 0),
        time_of=lambda n: n["_published"],
    )
    # wersja 1.11: po zamknięciu sesji USA nie pokazuj porannych nagłówków o handlu przedsesyjnym
    if us_session_phase(now) in ("post", "overnight", "closed_day"):
        before_pm = len(news_out)
        news_out = [n for n in news_out if not PREMARKET_TITLE_PAT.search(n.get("title_original") or "")]
        if len(news_out) < before_pm:
            log(f"Po sesji: pominięto {before_pm - len(news_out)} nagłówków przedsesyjnych")
    apply_oil_reaction(news_out, now)
    quality_market = news_market_state(market, live_info, now)
    quality_evidence = _news_evidence(raw_news)
    _PUSH_CONTEXT["market_state"] = quality_market
    _PUSH_CONTEXT["evidence"] = quality_evidence
    _prev_hist_items = (load_json(HISTORY_PATH, {}) or {}).get("items") or []
    impact_scale.carry_first_publication(news_out, list(prev_news.values()) + list(_prev_hist_items))
    apply_news_quality(news_out, now, quality_market, quality_evidence)
    news_out.sort(key=final_rank, reverse=True)
    news_out = apply_nyt_backfill(news_out, now, with_published=True)
    news_out.sort(key=final_rank, reverse=True)
    try:
        _release_cal = load_json(DOCS / "calendar.json", {}) or {}
        news_out = restore_first_release_headlines(
            news_out, raw_news, list(prev_news.values()) + list(_prev_hist_items), _release_cal, now)
        impact_scale.carry_first_publication(news_out, list(prev_news.values()) + list(_prev_hist_items))
    except Exception as e:  # noqa
        log("Pierwsze depesze makro: błąd, pomijam:", repr(e))
    news_out = limit_news(news_out, now)
    news_out = news_republished.filter_items(sys.modules[__name__], news_out, now)

    # jeśli wszystkie kanały padły i nie ma nic - zostaw poprzednią listę (też po filtrze)
    if not news_out and not feeds_ok and prev.get("news"):
        news_out = []
        for p in prev["news"]:
            if is_macro_countdown(p):
                continue
            q = dict(p)
            try:
                q["_published"] = datetime.fromisoformat(p["published_at"])
            except Exception:
                q["_published"] = now
            news_out.append(q)

    # Przywróć też wcześniejsze tłumaczenia Gemini dla wiadomości przeniesionych z poprzedniej listy.
    for n in news_out:
        if n.get("ai") not in ("gemini", "macro") and n.get("translated_by") != "manual":
            old = translation_history.get(n.get("title_original") or "")
            if old:
                cached = cached_news_translation(
                    {"id": n.get("id"), "title": n.get("title_original") or "", "source": n.get("source") or ""},
                    {}, {n.get("title_original") or "": old})
                if cached:
                    n.update(cached)
                    n.pop("translated_by", None)

    # --- tłumaczenie zapasowe nagłówków na polski (gdy Gemini nie zadziałał) ---
    translated = 0
    for n in news_out:
        if n.get("ai") == "gemini":
            continue
        original = n.get("title_original") or n.get("title_pl") or ""
        current = n.get("title_pl") or ""
        if _looks_polish(current):
            continue
        source_title = original or current
        pl = translate_to_polish(source_title)
        if pl and pl != source_title:
            n["title_pl"] = pl[:800]
            n["translated_by"] = "mt"
            translated += 1
    if translated:
        log(f"Tłumaczenie zapasowe: {translated} nagłówków po polsku")
    news_out = ensure_published_polish(news_out, list(translation_history.values()))
    apply_political_direction(news_out)
    fixed_strike = fix_news_strike_translations(news_out)
    import news_events
    news_out = news_events.cleanup(news_out)
    for n in news_out:
        orig = n.get("title_original") or ""
        for key in ("title_pl", "summary_pl"):
            if n.get(key):
                n[key] = news_filter.fix_market_translation(orig, n[key])
    if fixed_strike:
        log(f"Poprawiono tłumaczenie wojskowego 'strike': {fixed_strike}")

    # wersja 1.12: żywa zmiana QQQ obok ceny, gdy wyświetlana cena nie jest na żywo
    live_qqq = None
    try:
        if market_ok and not displayed_price_is_live(market):
            live_qqq = qqq_live_change(live_info.get("qqq") if isinstance(live_info, dict) else None, now)
    except Exception as e:  # noqa
        log("Żywa zmiana QQQ niedostępna:", repr(e))
        live_qqq = None

    # --- analiza ---
    # Konkretna analiza: liczby liczone w kodzie, osobne zapytanie do Gemini tylko dla analizy,
    # walidacja odpowiedzi i konkretna analiza zapasowa.
    prev_analysis = prev.get("analysis") if isinstance(prev.get("analysis"), dict) else {}
    import health_check
    prev_analysis = health_check.strip_warning(prev_analysis)
    prev_analysis = macro_release.without_release_sentence(prev_analysis)
    facts = None
    _snapshot_inputs = None
    try:
        li = live_info if isinstance(live_info, dict) else {}
        psym = market.get("symbol") or "NQ=F"
        if psym == "^NDX" and market.get("index_close_fallback"):
            price_1m = li.get("index_close_bars") or []
        elif psym == "^NDX" and isinstance(li.get("ndx"), dict):
            price_1m = li["ndx"].get("bars") or []
        else:
            price_1m = li.get("futures_1m") or []
        price_15m = analysis_concrete.frame_bars(market.get("m15")) if market.get("m15") is not None else []
        tchart = li.get("trend_chart_15")
        if isinstance(tchart, dict) and tchart.get("bars"):
            level_15m = tchart["bars"]
        elif (trend.get("source") or "NQ=F") == "NQ=F":
            level_15m = price_15m
        else:
            level_15m = price_15m
        qqq_1m = (li.get("qqq") or {}).get("bars") if isinstance(li.get("qqq"), dict) else None
        try:
            import calendar_feed as _cf0
            cal, fixed_cal = _cf0.remove_false_fed_events(load_json(DOCS / "calendar.json", {}) or {})
            if fixed_cal:
                save_json(DOCS / "calendar.json", cal)
        except Exception:
            cal = {}
        try:
            import calendar_feed as _cf
            fresh_cal = _cf.build_calendar(now)
            fresh_cal = _cf.retain_unavailable_calendar(fresh_cal, cal, now)
            if fresh_cal.get("events"):
                save_json(DOCS / "calendar.json", fresh_cal)
                cal = fresh_cal
                log(f"Kalendarz: {len(fresh_cal['events'])} wydarzeń; źródła: {', '.join(fresh_cal.get('sources') or [])}")
        except Exception as e:  # noqa
            log("Kalendarz: błąd odświeżenia, używam zapisanego:", repr(e))
        m_for_facts = dict(market)
        m_for_facts["live_qqq"] = live_qqq
        facts = analysis_concrete.build_facts(
            m_for_facts, trend, news_out, now,
            price_bars_1m=price_1m, price_bars_15m=price_15m,
            level_bars_15m=level_15m, level_last_price=trend.get("close_15m"),
            qqq_bars_1m=qqq_1m, calendar=cal, prev_analysis=prev_analysis)
        _snapshot_inputs = {
            "price_bars_1m": price_1m,
            "price_bars_15m": price_15m,
            "level_bars_15m": level_15m,
            "qqq_bars_1m": qqq_1m,
            "day_range_times": dict(market.get("day_range_times") or {}),
        }
    except Exception as e:  # noqa
        log("Analiza: nie udało się policzyć faktów:", repr(e))
        facts = None

    analysis = None
    if facts and facts.get("price"):
        changed, why = analysis_concrete.material_change(prev_analysis, facts, now)
        if api_key and _needs_preentry_ai(now, ai_state.get("analysis_ai_attempt_at")):
            changed, why = True, "analiza przed otwarciem sesji USA"
        urgent_ai = False
        if api_key and _analysis_frequent_window(now):
            if should_refresh_analysis_ai(ai_state, now):
                if not changed:
                    changed, why = True, "cykliczna analiza AI w sesji USA"
            else:
                prev_sig = prev_analysis.get("facts_sig") or {}
                sig_now = analysis_concrete.facts_sig(facts)
                important_change = (
                    prev_analysis.get("analysis_version") != analysis_concrete.ANALYSIS_VERSION
                    or prev_sig.get("trend") != sig_now.get("trend")
                    or prev_sig.get("price_symbol") != sig_now.get("price_symbol")
                    or prev_sig.get("selected_news") != sig_now.get("selected_news")
                )
                limited = all(m in _GEMINI_LIMITS for m in gemini_models())
                min_urgent = 9 if ai_state.get("analysis_ai_failed") else 4
                if changed and important_change and not limited and _minutes_since(ai_state.get("analysis_ai_attempt_at"), now) >= min_urgent:
                    urgent_ai = True
        if not changed:
            analysis = dict(prev_analysis)
            log("Analiza: bez istotnych zmian, zostaje poprzednia (", why, ")")
        else:
            text = None
            src = "fallback"
            use_analysis_ai = bool(api_key) and (urgent_ai or should_refresh_analysis_ai(ai_state, now))
            if use_analysis_ai:
                ai_state["analysis_ai_attempt_at"] = now.isoformat(timespec="seconds")
                prev_text = prev_analysis.get("text_pl") if isinstance(prev_analysis, dict) else None
                if analysis_concrete.false_fed_mention(prev_text or "", now):
                    prev_text = None
                prompt = analysis_concrete.build_analysis_prompt(facts, prev_text)
                for attempt in range(2):
                    res_a, info_a = gemini_generate(prompt, api_key)
                    cand = res_a.get("analysis_pl") if isinstance(res_a, dict) else None
                    if isinstance(cand, str):
                        cand = analysis_concrete.fix_typos(analysis_concrete.normalize_pl_numbers(analysis_concrete.strip_time_prefix(cand.strip())))
                        ok, reason = analysis_concrete.validate_analysis(cand, facts)
                        if ok:
                            text, src = cand, "gemini"
                            break
                        log("Analiza Gemini odrzucona:", reason, "|", cand[:200])
                        prompt = prompt + "\nPoprzednia odpowiedź została odrzucona (" + reason + \
                            "). Napisz ponownie, używając konkretnych poziomów z danych i zgodnie z etykietą tendencji."
                    else:
                        log("Analiza Gemini niedostępna:", info_a)
                        break
            if use_analysis_ai:
                ai_state["analysis_ai_failed"] = not bool(text)
            keep_previous = False
            if not text and not use_analysis_ai and prev_analysis.get("source") == "gemini":
                prev_sig = prev_analysis.get("facts_sig") or {}
                sig_now = analysis_concrete.facts_sig(facts)
                keep_previous = (
                    prev_analysis.get("analysis_version") == analysis_concrete.ANALYSIS_VERSION
                    and _minutes_since(prev_analysis.get("generated_at"), now) < 30
                    and _analysis_frequent_window(now)
                    and prev_sig.get("trend") == sig_now.get("trend")
                    and prev_sig.get("price_symbol") == sig_now.get("price_symbol")
                    and prev_sig.get("selected_news") == sig_now.get("selected_news")
                    and bool(prev_sig.get("price"))
                    and abs(float(sig_now.get("price") or 0) / float(prev_sig["price"]) - 1.0) < 0.003
                )
            if keep_previous:
                # Między zaplanowanymi wywołaniami zostaje ostatnia analiza Gemini z jej własną godziną.
                analysis = dict(prev_analysis)
                log("Analiza: zostaje poprzednia analiza Gemini do następnego cyklu (", why, ")")
            elif not text:
                text = analysis_concrete.fallback_concrete(facts)
                src = "fallback"
            if not keep_previous:
                gen_pl = pl_time(now)
                analysis = {
                    "text_pl": f"({gen_pl}) {text}",
                    "source": src,
                    "generated_at_pl": gen_pl,
                    "generated_at": now.isoformat(timespec="seconds"),
                    "concrete": True,
                    "analysis_version": analysis_concrete.ANALYSIS_VERSION,
                    "facts_sig": analysis_concrete.facts_sig(facts),
                    "refresh_reason": why,
                }
                log("Analiza odświeżona (", why, ",", src, ")")
    if analysis is None:
        if ai_analysis:
            analysis = {"text_pl": ai_analysis, "source": "gemini"}
        elif ai_used == "gemini" and prev_is_gemini:
            analysis = macro_release.without_release_sentence(prev["analysis"])
        else:
            analysis = {"text_pl": fallback_analysis(trend, market, news_out), "source": "fallback"}

    if not analysis.get("concrete"):
        # wersja 1.11: analiza nie może nazywać źródła NQ=F, gdy tendencja pochodzi z ^NDX lub QQQ
        src_now = trend.get("source") or "NQ=F"
        if src_now in ("^NDX", "QQQ") and isinstance(analysis.get("text_pl"), str) and "NQ=F" in analysis["text_pl"]:
            repl = "indeks Nasdaq 100 (^NDX)" if src_now == "^NDX" else "fundusz QQQ"
            analysis = dict(analysis)
            analysis["text_pl"] = analysis["text_pl"].replace("kontraktów NQ=F", repl).replace("kontraktu NQ=F", repl).replace("kontrakt NQ=F", repl).replace("NQ=F", repl)
        # Jeśli analiza (także zapisana wcześniej) wskazuje inne źródło trendu, zastąp techniczne zdanie.
        analysis = align_analysis_source(analysis, trend, market, news_out)

    # Analiza nie może opisywać strzałki „teraz” (zmienia się co kilka minut, analiza bywa z pamięci)
    # ani przeczyć aktualnej tendencji. Nieaktualna analiza (>10 min) przy zmianie strzałki lub ruchu >=0,3%
    # jest przeliczana deterministycznie, bez zapytania do Gemini.
    try:
        analysis = reconcile_analysis_with_live(analysis, facts, trend, market, now)
    except Exception as e:  # noqa
        log("Analiza: błąd uzgadniania ze strzałką, pomijam:", repr(e))

    # Nie publikuj analizy z nieistniejącą decyzją lub konferencją Fed z 30.12.2026.
    import calendar_feed as _cf_fed
    if isinstance(analysis, dict) and analysis_concrete.false_fed_mention(str(analysis.get("text_pl") or ""), now):
        if facts and facts.get("price"):
            gen_pl = pl_time(now)
            analysis = {
                "text_pl": f"({gen_pl}) {analysis_concrete.strip_time_prefix(analysis_concrete.strip_arrow_mentions(analysis_concrete.fallback_concrete(facts)))}",
                "source": "fallback",
                "generated_at_pl": gen_pl,
                "generated_at": now.isoformat(timespec="seconds"),
                "concrete": True,
                "analysis_version": analysis_concrete.ANALYSIS_VERSION,
                "facts_sig": analysis_concrete.facts_sig(facts),
                "refresh_reason": "korekta nieprawdziwego wydarzenia Fed",
            }
        else:
            log("Analiza zawiera nieprawdziwe wydarzenie Fed, brak danych do przeliczenia")

    # --- wersja 1.14: przypomnienia makro (15 min przed) i alert nagłego ruchu ---
    try:
        _a_cal = load_json(DOCS / "calendar.json", {}) or {}
        _a_pool = list(news_out) + [
            h for h in ((load_json(HISTORY_PATH, {}) or {}).get("items") or []) if isinstance(h, dict)]
        _content = macro_release.content_for_analysis(
            _a_cal, _a_pool, now,
            lambda h: bool(h.get("title_pl")) and not title_needs_translation(h))
        if isinstance(analysis, dict):
            _text = str(analysis.get("text_pl") or "")
            if _content and _content["quote"].rstrip(".") in _text:
                analysis = macro_release.without_release_sentence(analysis)
            else:
                analysis = macro_release.add_release_sentence(analysis, _content)
    except Exception as e:  # noqa
        log("Analiza: błąd dodawania treści publikacji makro, pomijam:", repr(e))

    news_out = [n for n in news_out if not is_macro_countdown(n)]
    sudden_alerts_state = list(seen_doc.get("sudden_move_alerts") or [])
    try:
        rem_items = macro_reminder_items(load_json(DOCS / "calendar.json", {}), now)
        if rem_items:
            news_out = rem_items + news_out
    except Exception as e:  # noqa
        log("Przypomnienia makro błąd:", repr(e))

    sudden_item = None
    try:
        li = live_info if isinstance(live_info, dict) else {}
        phase_now = li.get("phase")
        s_bars = None
        s_sym = None
        if phase_now == "regular" and isinstance(li.get("ndx"), dict) and li["ndx"].get("bars"):
            s_bars, s_sym = li["ndx"]["bars"], "^NDX"
        elif isinstance(li.get("qqq"), dict) and li["qqq"].get("bars"):
            s_bars, s_sym = li["qqq"]["bars"], "QQQ"
        if s_bars and s_sym:
            sudden_item = detect_sudden_move(s_bars, s_sym, now, news_out, sudden_alerts_state, cooldown_min=30)
            if sudden_item is not None:
                news_out = [sudden_item] + news_out
                log("Wykryto NAGŁY RUCH:", sudden_item["title_pl"], "|", sudden_item["summary_pl"])
    except Exception as e:  # noqa
        log("Alert nagłego ruchu błąd:", repr(e))
    news_out = limit_news(news_out, now)
    news_out = ensure_published_polish(news_out, list(translation_history.values()))
    news_out = sort_news_newest(news_out)

    # --- push ntfy ---
    topic = (os.environ.get("NTFY_TOPIC") or "").strip()
    pushed = []
    stamp = now.isoformat(timespec="seconds")
    # Po dłuższej przerwie (np. pominięte uruchomienia GitHuba) nie zasypuj telefonu wieloma pushami naraz:
    # wyślij najwyżej 3 najważniejsze, pozostałe oznacz jako znane.
    # wersja 1.6.1: nie wysyłaj kolejnego pusha o wydarzeniu, o którym już powiadomiono (inny nagłówek tej samej sprawy)
    known_events = list(notified_events)
    if not notified_events:
        try:
            hist_items = (load_json(DOCS / "history.json", {}) or {}).get("items") or []
            known_events = [{"id": h.get("id"), "title": h.get("title_original") or h.get("title_pl"), "at": notified[h.get("id")]}
                            for h in hist_items if isinstance(h, dict) and h.get("id") in notified]
        except Exception:
            known_events = []
    # wpisy sprzed tej wersji: tytuły poprzednich newsów o znanych id
    for pid, p in prev_news.items():
        if pid in notified and not any(e.get("id") == pid for e in known_events):
            known_events.append({"id": pid, "title": _news_title_for_match(p), "at": notified[pid]})

    def already_notified_event(n) -> bool:
        title = _news_title_for_match(n)
        t = n["_published"]
        for e in known_events:
            try:
                at = datetime.fromisoformat(str(e.get("at")))
            except Exception:
                continue
            if (now - at).total_seconds() > EVENT_WINDOW_H * 3600:
                continue
            if same_event(title, e.get("title") or ""):
                return True
        return False

    apply_political_direction(news_out)
    for n in news_out:
        n["direction"] = clean_dir(n.get("direction"))
        n["direction"] = news_filter.correct_market_direction(n.get("title_original") or n.get("title_pl") or "", n["direction"])
        n["sentiment_pl"] = sentiment_label(n["direction"])
    impact_scale.carry_first_publication(news_out, list(prev_news.values()) + list(_prev_hist_items))
    apply_news_quality(news_out, now, quality_market, quality_evidence)

    import news_events
    news_out = news_events.cleanup(news_out)
    news_out = news_republished.filter_items(sys.modules[__name__], news_out, now)

    eligible = []
    skipped_same_event = 0
    blocked_pushes = 0
    for n in news_out:
        if n.get("synthetic"):
            continue
        age_h = (now - n["_published"]).total_seconds() / 3600.0
        if (n.get("impact") or 0) >= NOTIFY_MIN_IMPACT and not first_run and not n.get("_evergreen"):
            reason = push_block_reason(n, now)
            if not reason:
                reason = push_block_reason(n, now_utc())
            if reason:
                notified.setdefault(n["id"], stamp)
                blocked_pushes += 1
                log(f"Push zablokowany ({reason}):", _news_title_for_match(n))
                continue
            if already_notified_event(n):
                notified[n["id"]] = stamp
                skipped_same_event += 1
                continue
            eligible.append(n)
    log(f"Push: zablokowano {blocked_pushes}; kwalifikuje się {len(eligible)}")
    if skipped_same_event:
        log(f"Push: pominięto {skipped_same_event} powtórzeń wydarzeń, o których już powiadomiono")
    eligible.sort(key=lambda n: (n.get("impact", 0), n.get("_driver", 0), n["_published"].timestamp()), reverse=True)
    # najwyżej 3 pushe na uruchomienie i najwyżej jeden na wydarzenie w ramach jednego uruchomienia
    chosen = []
    for n in eligible:
        if len(chosen) >= 3:
            break
        if any(push_variant(n, c) for c in chosen):
            notified[n["id"]] = stamp
            continue
        chosen.append(n)
    push_ids = {n["id"] for n in chosen}
    for n in eligible:
        if n["id"] not in push_ids:
            notified.setdefault(n["id"], stamp)
    _ntfy_failures = 0
    _ntfy_retry = set()
    _pending_retry = {}
    _old_retry = dict(seen_doc.get("push_retry") or {})
    _old_retry.update((prev.get("meta") or {}).get("push_retry") or {})
    for _rid, _rat in _old_retry.items():
        _rt = _push_dt(_rat)
        if _rt and timedelta(0) <= now - _rt <= timedelta(minutes=15) and _rid not in notified:
            _pending_retry[_rid] = _rat
    _NTFY_FAILED.clear()
    for n in news_out:
        nid = n["id"]
        seen.setdefault(nid, stamp)
        age_h = (now - n["_published"]).total_seconds() / 3600.0
        if nid in push_ids and nid not in notified:
            if topic and not dry:
                if send_ntfy(topic, n):
                    notified[nid] = stamp
                    notified_events.append(dict(_push_compact(n), title=_news_title_for_match(n), at=stamp))
                    pushed.append(n["title_pl"])
                elif nid in _NTFY_FAILED:
                    # Chwilowa awaria ntfy: ponów w następnym przebiegu, dopóki wiadomość jest świeża.
                    _ntfy_failures += 1
                    seen.pop(nid, None)
                    _ntfy_retry.add(nid)
                    _pending_retry.setdefault(nid, stamp)
            else:
                notified[nid] = stamp
                notified_events.append(dict(_push_compact(n), title=_news_title_for_match(n), at=stamp))
                pushed.append("(bez wysyłki) " + n["title_pl"])
    if sudden_item is not None and not first_run:
        if topic and not dry:
            if send_ntfy(topic, sudden_item):
                sudden_alerts_state.append({"id": sudden_item["id"], "direction": sudden_item["direction"], "at": stamp})
                pushed.append(sudden_item["title_pl"])
        else:
            sudden_alerts_state.append({"id": sudden_item["id"], "direction": sudden_item["direction"], "at": stamp})
            pushed.append("(bez wysyłki) " + sudden_item["title_pl"])
    if first_run:
        for n in news_out:
            notified.setdefault(n["id"], stamp)
        log("Pierwsze uruchomienie: oznaczono bieżące newsy jako znane (bez push).")

    _pending_retry = {k: v for k, v in _pending_retry.items() if k not in notified}
    cutoff = now - timedelta(days=SEEN_KEEP_DAYS)

    def fresh_map(m):
        out = {}
        for k, v in m.items():
            try:
                if datetime.fromisoformat(v) >= cutoff:
                    out[k] = v
            except Exception:
                pass
        return out

    seen = fresh_map(seen)
    notified = fresh_map(notified)

    # --- zapis ---
    ai_state["limited_models"] = dict(_GEMINI_LIMITS)
    price = market["price"]
    change = market["change_pct"]
    last_trade_date = market["last_trade_time"].astimezone(WARSAW).date()
    change_suffix = "dzisiaj" if market["market_open"] or last_trade_date == now.astimezone(WARSAW).date() else "ostatnia sesja"
    if market.get("change_reference"):
        change_suffix = market["change_reference"]
    lt_pl = market.get("last_trade_pl_prev") or market["last_trade_time"].astimezone(WARSAW).strftime("%d.%m.%Y %H:%M")
    radar = {
        "schema": 1,
        "updated_at": now.astimezone(WARSAW).isoformat(timespec="seconds"),
        "updated_time_pl": pl_time(now),
        "updated_label": f"Aktualizacja: {pl_time(now)} (czas PL)",
        "market": {
            "symbol": market.get("symbol") or "NQ=F",
            "label": market.get("label") or "US100 (NQ=F · nie XTB)",
            "price": round(price, 2),
            "price_pl": pl_number(price, 1) if price else "—",
            "prev_close": round(market.get("prev_close") or 0.0, 2),
            "change_pct": round(change, 3),
            "change_pl": f"{pl_pct(change)} · {change_suffix}",
            "market_open": bool(market["market_open"]),
            "data_stale": bool(market.get("data_stale", False)),
            "status": market_status_label(market, now),
            "last_trade_pl": lt_pl,
            "last_trade_ts": int(market["last_trade_time"].timestamp()),
            "day_high": market.get("day_high"),
            "day_low": market.get("day_low"),
            "data_ok": market_ok,
            "note": market.get("note") or "Cena kontraktu futures NQ=F z Yahoo Finance – może różnić się od ceny US100 na XTB.",
            "live_qqq": live_qqq,
            "change_reference": market.get("change_reference"),
            "delay_minutes": (0 if market.get("symbol") == "^NDX" else
                              max(0, int((now - market["last_trade_time"]).total_seconds() // 60))),
            "price_provider": market.get("price_provider") or "Yahoo Finance",
            "day_range_source": market.get("symbol") or "NQ=F",
            "day_range_provider": ((market.get("day_range_provider") if market.get("symbol") == "NQ=F" else None)
                                   or market.get("price_provider") or "Yahoo Finance"),
        },
        "trend": trend,
        "news": [{k: v for k, v in n.items() if not k.startswith("_")} for n in news_out],
        "analysis": analysis,
        "meta": {
            "ai": ai_used,
            "ai_note": ai_note,
            "news_count": len(news_out),
            "feeds": feed_status,
            "push_sent": pushed,
            "generator": "us100-market-radar backend",
            "ai_state": ai_state,
        },
    }
    apply_political_direction(news_out)
    for n in news_out:
        n["direction"] = clean_dir(n.get("direction"))
        n["direction"] = news_filter.correct_market_direction(n.get("title_original") or n.get("title_pl") or "", n["direction"])
        n["sentiment_pl"] = sentiment_label(n["direction"])
    apply_news_quality(news_out, now, quality_market, quality_evidence)
    radar["meta"]["push_blocked"] = blocked_pushes
    # Przed zapisem sprawdź zegar ponownie: wydarzenie mogło się rozpocząć w trakcie przebiegu.
    _final_now = max(now, now_utc())
    _final_news = []
    for n in news_out:
        if is_macro_countdown(n):
            et = _push_dt(n.get("event_time"))
            if et is None or et <= _final_now:
                continue
            n = dict(n)
            ev = next((e for e in ((load_json(DOCS / "calendar.json", {}) or {}).get("events") or [])
                       if f"cal_rem_{e.get('id')}" == n.get("id")), None)
            if ev:
                fresh = macro_reminder_items({"events": [ev]}, _final_now)
                if not fresh:
                    continue
                n["title_pl"] = fresh[0]["title_pl"]
        _final_news.append(n)
    news_out = news_events.cleanup(sort_news_newest([n for n in _final_news if not title_needs_translation(n)]))
    import news_durable
    news_out = news_durable.select(news_out, _final_now, remember=news_events._remember, final=True)
    radar["meta"]["news_count"] = len(news_out)
    radar["news"] = [{k: v for k, v in n.items() if not k.startswith("_")} for n in news_out]
    if market.get("change_from"):
        radar["market"]["change_from"] = market["change_from"]
    for _k in ("closed_session_change", "day_range_session"):
        if market.get(_k):
            radar["market"][_k] = market[_k]
    if market.get("change_basis"):
        radar["market"]["change_basis"] = dict(market["change_basis"])
        if _ref_report.get("date"):
            radar["market"]["change_basis"]["reference_date"] = _ref_report["date"]
    if market.get("futures_feed"):
        radar["market"]["futures_feed"] = market["futures_feed"]
    if market.get("futures_selection"):
        radar["market"]["futures_selection"] = dict(market["futures_selection"])
    if market.get("index_close_fallback"):
        radar["market"]["index_close_fallback"] = True
        radar["market"]["index_close_label"] = market.get("index_close_label")
    radar["meta"]["push_retry"] = dict(_pending_retry)
    _before_check = copy.deepcopy(radar)
    try:
        import health_check
        _saved_cal = load_json(DOCS / "calendar.json", {}) or {}
        radar, _checked_cal = health_check.run(
            sys.modules[__name__], radar, prev, _final_now, facts=facts, calendar=_saved_cal or None,
            live_info=live_info, network=(os.environ.get("GITHUB_ACTIONS") == "true" and not dry),
            dry=dry, ntfy_failures=_ntfy_failures)
        if _checked_cal is not None and _checked_cal != _saved_cal:
            save_json(DOCS / "calendar.json", _checked_cal)
        analysis = radar.get("analysis") or analysis
        log("Kontrola automatyczna:", radar["health"]["status"],
            "; ".join(i["message"] for i in radar["health"]["issues"]),
            "| poprawki:", "; ".join(radar["health"]["auto_fixes"]))
    except Exception as e:  # noqa
        log("Kontrola automatyczna: błąd:", repr(e))
        radar = _before_check
        radar["health"] = {
            "status": "warning",
            "checked_at": _final_now.astimezone(WARSAW).isoformat(timespec="seconds"),
            "message_pl": "Automatyczna kontrola danych zakończyła się błędem.",
            "issues": [{"code": "health_check", "severity": "warning",
                        "message": "Automatyczna kontrola danych zakończyła się błędem."}],
            "auto_fixes": [],
            "alerts": ((prev.get("health") or {}).get("alerts") or {}),
            "periodic": ((prev.get("health") or {}).get("periodic") or {}),
        }
        radar["updated_label"] = str(radar.get("updated_label") or "") + " · kontrola danych niedostępna"
    radar["news"] = news_durable.select(news_events.cleanup(radar.get("news") or []), _final_now,
                                      remember=news_events._remember, final=True)
    radar["news"] = news_republished.filter_items(sys.modules[__name__], radar["news"], _final_now)
    radar["meta"]["news_count"] = len(radar["news"])
    _suppressed = news_events.suppressed_for_phone(prev, radar["news"], _final_now, limit=10**6)
    # Uwzględnij też odrzucone bieżące nagłówki, które nie przeszły wcześniejszej selekcji.
    for _raw in raw_news:
        if not isinstance(_raw, dict):
            continue
        _candidate = {
            "title_original": _raw.get("title_original") or _raw.get("title") or "",
            "source": _raw.get("source") or "",
            "url": _raw.get("url") or _raw.get("link") or "",
            "_published": _raw.get("_published") or _raw.get("published"),
        }
        import news_cleanup_midday as _nc_sup
        _sg = _nc_sup.sanction_group(news_events.title(_candidate))
        if _sg and news_events.title(_candidate) not in {news_events.title(n) for n in radar["news"]}:
            _rt = news_events._time(_candidate)
            for _shown in radar["news"]:
                _st = news_events._time(_shown)
                if (_sg == _nc_sup.sanction_group(news_events.title(_shown))
                        and _rt is not None and _st is not None
                        and abs((_rt - _st).total_seconds()) <= 24 * 3600):
                    _suppressed[news_events.title(_candidate)] = _rt.isoformat()
                    break
        if news_events.is_noise(_candidate):
            _tm = news_events._time(_candidate)
            _suppressed[news_events.title(_candidate)] = _tm.isoformat() if _tm else ""
    import news_cleanup_midday as _nc_stored
    _stored_items = (
        list(seen_doc.get("seen_news") or [])
        + list(initial_history.get("items") or [])
        + list(prev.get("news") or [])
    )
    _suppressed.update(_nc_stored.stored_phone_suppressions(_stored_items, radar["news"], _final_now))
    import news_quality_evening as _nc_evening
    _phone_variants = list(PHONE_FEED_VARIANTS)
    if _phone_variants:
        _phone_variants.extend(refresh_phone_feed_variants())
        _known_phone = {}
        for _v in _phone_variants:
            _known_phone.setdefault(_v.get("title"), _v)
        _phone_variants = list(_known_phone.values())
    _ev_hidden = _nc_evening.phone_suppressions(
        list(_stored_items) + list(raw_news) + _phone_variants, radar["news"], _final_now)
    for _t, _stamp in _ev_hidden.items():
        _suppressed.pop(_t, None)
        _suppressed[_t] = _stamp
    news_republished.check_phone_fed(
        sys.modules[__name__], list(raw_news) + list(_phone_variants), _final_now)
    _suppressed = news_republished.add_phone_suppressions(
        _suppressed, list(raw_news) + list(_phone_variants) +
        [n for n in (prev.get("news") or []) if isinstance(n, dict)],
        radar["news"], _final_now)
    radar["meta"]["republication_checks"] = news_republished.export()
    _visible_titles = {news_events.title(n) for n in radar["news"] if isinstance(n, dict)}
    _suppressed = {t: stamp for t, stamp in _suppressed.items() if t not in _visible_titles}
    # Ogranicz po połączeniu wszystkich źródeł; wygasłe wpisy nie wracają z historii.
    import phone_suppression
    _suppressed = phone_suppression.bound(_suppressed, _final_now, radar["news"])
    phone_suppression.publish(radar, _suppressed)
    # Ostatni krok przed zapisem: wszystkie widoczne pola z tego samego zestawu danych.
    import snapshot_consistency
    radar = snapshot_consistency.finalize(
        sys.modules[__name__], radar, max(_final_now, now_utc()),
        facts=facts, inputs=_snapshot_inputs,
        calendar=load_json(DOCS / "calendar.json", {}) or {})
    # Lista blokuje w aplikacji tylko kopie pobrane przez telefon.
    # Dla tej samej depeszy telefon ma wyświetlić sprawdzoną wersję z serwera.
    import news_events as _final_events
    _phone_block = list(radar.get("suppressed_phone_news") or [])
    _phone_block_set = {phone_suppression.normalize(_t) for _t in _phone_block}
    for _n in radar.get("news") or []:
        if isinstance(_n, dict) and not _final_events.special(_n):
            _t = phone_suppression.normalize(_final_events.title(_n))
            if _t and _t not in _phone_block_set:
                _phone_block.append(_t)
                _phone_block_set.add(_t)
    radar["suppressed_phone_news"] = _phone_block
    analysis = radar["analysis"]
    radar["market"]["reference_check"] = reference_close.require(sys.modules[__name__], radar)
    phone_suppression.save_radar(RADAR_PATH, radar)
    try:
        # v1.19: telefon pobiera te same reguły oceny wiadomości, których używa serwer.
        _rules_src = Path(__file__).resolve().parent.parent / "android" / "app" / "src" / "main" / "resources" / "news_scoring_rules.json"
        _rules_dst = DOCS / "news_scoring_rules.json"
        if _rules_src.exists():
            _rules_text = _rules_src.read_text(encoding="utf-8")
            json.loads(_rules_text)
            if not _rules_dst.exists() or _rules_dst.read_text(encoding="utf-8") != _rules_text:
                _rules_dst.write_text(_rules_text, encoding="utf-8")
    except Exception as e:  # noqa
        log("Reguły wiadomości: nie udało się zapisać kopii dla telefonu:", repr(e))
    try:
        update_history(radar, prev, now)
    except Exception as e:  # noqa
        log("Historia: błąd, pomijam:", repr(e))
    if ai_state.get("limited_models") != dict(_GEMINI_LIMITS):
        ai_state["limited_models"] = dict(_GEMINI_LIMITS)
        phone_suppression.save_radar(RADAR_PATH, radar)
    if not dry:
        import news_cleanup_midday as _nc_cache
        tr = {k: _nc_cache.polish(k, v) if isinstance(v, str) else v
              for k, v in list(_TRANSLATE_CACHE.items())[-600:]
              if not _nc_cache.is_forum({"title_original": k})}
        ev_keep = []
        for e in notified_events:
            try:
                if datetime.fromisoformat(str(e.get("at"))) >= now - timedelta(days=3):
                    ev_keep.append(e)
            except Exception:
                pass
        sm_keep = []
        for a in sudden_alerts_state:
            try:
                if datetime.fromisoformat(str(a.get("at"))) >= now - timedelta(days=2):
                    sm_keep.append(a)
            except Exception:
                pass
        known_news = {}
        for old in list(seen_doc.get("seen_news") or []) + _PUSH_CONTEXT["previous"] + [_push_compact(n) for n in news_out if not n.get("synthetic")]:
            if not isinstance(old, dict) or not old.get("id"):
                continue
            ot = _push_dt(old.get("published_at"))
            if ot is not None and ot >= now - timedelta(days=2):
                prev_record = known_news.get(old["id"])
                if prev_record and _push_dt(prev_record.get("published_at")) < ot:
                    old = dict(old, published_at=prev_record["published_at"])
                known_news[old["id"]] = _push_compact(old)
        save_json(SEEN_PATH, {"initialized": True, "updated_at": stamp, "seen": seen, "notified": notified, "translations": tr,
                              "notified_events": ev_keep[-300:], "sudden_move_alerts": sm_keep[-50:],
                              "seen_news": list(known_news.values())[-600:], "push_retry": dict(_pending_retry)})
    write_index(radar)

    # Kalendarz odświeżony wcześniej (przed analizą i przypomnieniami)
    try:
        import timed_alerts
        timed_alerts.process(now, dry)
    except Exception as e:  # noqa
        log("Powiadomienia czasowe: błąd, pomijam:", repr(e))

    log(f"Cena {radar['market'].get('symbol') or 'nieznane źródło'}: {radar['market']['price_pl']} ({radar['market']['change_pl']}), status: {radar['market']['status']}, ostatnia transakcja: {radar['market']['last_trade_pl']} PL")
    log(f"Tendencja: {trend['status']} ({trend.get('detail')}), EMA20={trend.get('ema20')} EMA50={trend.get('ema50')} RSI14={trend.get('rsi14')} ATR14={trend.get('atr14')}")
    log(f"AI: {ai_used} ({ai_note}); newsów w radar.json: {len(news_out)}; push: {len(pushed)}")
    for n in radar["news"][:6]:
        log(f"  [{n['category']}] {n['impact']}/5 {n['time_pl']} {n['title_pl']}  ({n['source']})")
    log("Analiza:", analysis["text_pl"])
    return 0


# ----------------------------------------------------------------------------
# Historia wiadomości (docs/history.json) - zakładka HISTORIA w aplikacji
# ----------------------------------------------------------------------------

PL_WEEKDAYS = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]


def _hist_dt(item: dict):
    try:
        dt = datetime.fromisoformat(item.get("published_at", ""))
    except Exception:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=WARSAW)
    return dt.astimezone(WARSAW)


def _history_record(n: dict) -> dict | None:
    if isinstance(n, dict) and n.get("ai") == "calendar":
        return None
    dt = _hist_dt(n)
    if dt is None or not n.get("id"):
        return None
    return {
        **{k: n[k] for k in ("no_push", "stale_duplicate_push", "correction_note", "market_contradiction", "corroborated_by")
           if k in n},
        "id": n.get("id"),
        "title_pl": n.get("title_pl") or n.get("title_original") or "",
        "title_original": n.get("title_original", ""),
        "summary_pl": n.get("summary_pl", ""),
        "category": n.get("category", "RYNEK"),
        "impact": clamp_impact(n.get("impact", 2)),
        "direction": clean_dir(n.get("direction", "NEUTRALNY")),
        **{k: n[k] for k in ("wplyw", "wplyw_pl", "wplyw_powod", "wplyw_spozniona", "pierwsza_publikacja", "release_published_at") if k in n},
        "sentiment_pl": sentiment_label(n.get("direction", "NEUTRALNY")),
        "published_at": dt.isoformat(timespec="minutes"),
        "datetime_pl": dt.strftime("%d.%m.%Y %H:%M"),
        "source": n.get("source", ""),
        "url": n.get("url", ""),
        "ai": n.get("ai", ""),
    }


def _git_seed_news() -> list:
    """Przy pierwszym utworzeniu historii: newsy z zapisanych wcześniej wersji radar.json w repozytorium.
    To prawdziwe, wcześniej opublikowane wiadomości - niczego nie wymyślamy."""
    import subprocess
    out = []
    try:
        commits = subprocess.run(
            ["git", "log", "--format=%h", "--", "docs/radar.json"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=30,
        ).stdout.split()
    except Exception:
        return out
    for c in commits:
        try:
            raw = subprocess.run(
                ["git", "show", f"{c}:docs/radar.json"],
                cwd=str(ROOT), capture_output=True, text=True, timeout=30,
            ).stdout
            d = json.loads(raw)
            out.extend([n for n in d.get("news", []) if isinstance(n, dict)])
        except Exception:
            continue
    return out


# --- język: rozpoznawanie, czy tekst jest po polsku -------------------------------

_EN_WORDS = {
    "the", "and", "as", "of", "to", "for", "with", "from", "after", "says", "said", "stocks", "stock",
    "market", "shares", "inflation", "will", "has", "have", "are", "is", "its", "that", "this", "into",
    "over", "about", "report", "reports", "rally", "rises", "rebound", "fed", "rate", "rates", "why",
    "how", "what", "could", "may", "than", "their", "his", "her", "on", "in", "at", "by", "be", "was",
    "were", "not", "but", "or", "an", "a", "it", "new", "data", "price", "prices", "investors",
}
_PL_WORDS = {
    "się", "oraz", "dla", "jest", "nie", "że", "czy", "które", "który", "która", "przez", "według",
    "wobec", "spada", "dodaje", "rośnie", "wzrost", "spadek", "akcje", "inflacja", "rynku", "rynek",
    "giełda", "giełdy", "w", "na", "do", "po", "za", "od", "przy", "jak", "ale", "lub", "i", "z", "o",
    "roku", "dolarów", "firmy", "spółek", "pod", "bez", "już", "też", "może", "będzie", "są",
}


def is_polish_text(text: str) -> bool:
    """Heurystyka: polskie znaki diakrytyczne albo przewaga polskich słów funkcyjnych."""
    text = (text or "").strip()
    if not text:
        return False
    if _looks_polish(text):
        return True
    words = re.findall(r"[A-Za-zÀ-ž']+", text.lower())
    if not words:
        return False
    pl = sum(1 for w in words if w in _PL_WORDS)
    en = sum(1 for w in words if w in _EN_WORDS)
    return pl > 0 and pl >= en


def history_title_needs_polish(rec: dict) -> bool:
    pl = (rec.get("title_pl") or "").strip()
    orig = (rec.get("title_original") or "").strip()
    if not pl:
        return bool(orig)
    if is_polish_text(pl):
        return False
    if orig and pl == orig:
        return True
    words = re.findall(r"[A-Za-z']+", pl.lower())
    en = sum(1 for w in words if w in _EN_WORDS)
    return en >= 1 or not is_polish_text(pl)


def gemini_translate_titles(records: list, api_key: str) -> dict:
    """Tłumaczy przez Gemini tytuły historii, które nie są po polsku. Zwraca {id: title_pl}."""
    if not records or not api_key:
        return {}
    out = {}
    for i in range(0, len(records), 40):
        chunk = records[i:i + 40]
        lines = [json.dumps({"id": r["id"], "title": r.get("title_original") or r.get("title_pl")}, ensure_ascii=False)
                 for r in chunk]
        prompt = (
            "Przetłumacz poniższe nagłówki wiadomości finansowych na naturalny, poprawny polski. "
            "Zachowaj nazwy własne, liczby i tickery. Nie dodawaj ani nie usuwaj faktów. "
            "Każde tłumaczenie musi być po polsku.\n\n" + "\n".join(lines) +
            '\n\nZwróć wyłącznie JSON: {"items": [{"id": "...", "title_pl": "..."}]}'
        )
        result, info = gemini_generate(prompt, api_key)
        if not isinstance(result, dict) or not isinstance(result.get("items"), list):
            log("Historia: Gemini nie przetłumaczył tytułów:", info)
            continue
        ids = {r["id"] for r in chunk}
        for rr in result["items"]:
            if isinstance(rr, dict) and rr.get("id") in ids and isinstance(rr.get("title_pl"), str):
                t = strip_html(rr["title_pl"]).strip()
                if t and is_polish_text(t):
                    out[rr["id"]] = t[:800]
    return out


def fix_translation_artifacts(text: str) -> str:
    """Poprawia znane potknięcia tłumacza maszynowego (nazwy własne)."""
    text = text or ""
    text = re.sub(r"\bDo Jones\b", "Dow Jones", text)
    text = re.sub(r"\bDowa Jonesa\b", "Dow Jones", text)
    return text.replace("\u00a0", " ").strip()


def ensure_history_polish(items: list, api_key: str) -> int:
    """Każda pozycja historii ma mieć polski title_pl (także starsze dni spoza bieżących newsów)."""
    def fix_strikes():
        for r in items:
            orig = r.get("title_original") or ""
            cur = r.get("title_pl") or ""
            new_t = fix_military_strike_pl(orig, cur)
            if new_t != cur:
                r["title_pl"] = new_t

    todo = [r for r in items if history_title_needs_polish(r)]
    if not todo:
        # wersja 1.6.1: także gdy wszystko jest już po polsku, popraw wojskowe „strike” przetłumaczone jako „strajk”
        fix_strikes()
        return 0
    done = 0
    if api_key:
        got = gemini_translate_titles(todo, api_key)
        for r in todo:
            if r["id"] in got:
                r["title_pl"] = got[r["id"]]
                r["translated_by"] = "gemini"
                done += 1
    for r in todo:
        if not history_title_needs_polish(r):
            continue
        # ponowna próba: chwilowe błędy tłumacza nie mogą zostawić angielskiego tytułu na stałe
        if _TRANSLATE_STATE["google_fails"] >= 3 or _TRANSLATE_STATE["mm_fails"] >= 3:
            _TRANSLATE_STATE["google_fails"] = 0
            _TRANSLATE_STATE["mm_fails"] = 0
        src = (r.get("title_original") or r.get("title_pl") or "").strip()
        pl = translate_to_polish(src)
        if pl and pl.strip() != src and (is_polish_text(pl) or pl.strip().lower() != src.lower()):
            # akceptuj tłumaczenie, jeśli różni się od oryginału i nie wygląda na angielski
            if is_polish_text(pl) or not history_title_needs_polish({"title_pl": pl, "title_original": src}):
                r["title_pl"] = pl.strip()[:800]
                r["translated_by"] = "mt"
                done += 1
    fix_strikes()
    left = sum(1 for r in items if history_title_needs_polish(r))
    log(f"Historia: przetłumaczono na polski {done} pozycji, pozostało nieprzetłumaczonych: {left}")
    return done


def _is_clickbait_item(n: dict) -> bool:
    t = ((n.get("title_original") or "") + " " + (n.get("title_pl") or "")).lower()
    if re.search(EVERGREEN_PAT, t) or re.search(CLICKBAIT, t):
        return True
    if "?" in t:
        return True
    if re.search(r"historia (mówi|przychodzi|pokazuje|podpowiada)|history says|analytics:|historical data|dane historyczne|i asked chatgpt|asked chatgpt|poprosiłem chatgpt", t):
        return True
    if re.search(r"pomysły|ideas|stocks that|akcje,? które|prognoza|forecast|outlook", t):
        return True
    return False


def _shorten_title(title: str, limit: int = 95) -> str:
    title = re.sub(r"\s+", " ", (title or "").strip()).rstrip(".")
    title = re.sub(r"\s+[-–]\s+[^-–]{2,25}$", "", title)  # dopisek źródła na końcu, np. " - ABC News"
    if len(title) <= limit:
        return title
    cut = title[:limit]
    for sep in (";", ":", " – ", " - ", ","):
        idx = cut.rfind(sep)
        if idx >= 45:
            return cut[:idx].strip()
    return cut.rsplit(" ", 1)[0].rstrip(",;:") + "…"


def fallback_day_headline(items: list) -> str:
    """Nagłówek dnia bez AI: 1-2 najważniejsze, nierozdmuchane wiadomości dnia, po polsku."""
    if not items:
        return "Brak zapisanych wiadomości."
    pool = [n for n in items if not _is_clickbait_item(n)] or list(items)
    polish_pool = [n for n in pool if is_polish_text(n.get("title_pl") or "")]
    pool = polish_pool or pool

    def score(n):
        text = ((n.get("title_pl") or "") + " " + (n.get("title_original") or "")).lower()
        s = float(n.get("impact") or 2) * 2.0
        if n.get("category") == "WAŻNE":
            s += 3
        if n.get("category") == "MAKRO":
            s += 2
        if re.search(r"\bfed\b|fomc|powell|inflac|inflation|\bcpi\b|\bpce\b|cł|tariff|chiny|china|nasdaq|stóp|stopy|payroll|miejsc pracy|bezroboci|pkb|\bgdp\b|rentowno|yield", text):
            s += 2
        if re.search(r"nvidia|apple|microsoft|s&p", text):
            s += 0.5
        # konkretne odczyty i ruchy rynku ważniejsze niż ogólne komentarze
        if re.search(r"\d+([.,]\d+)?\s?%", text):
            s += 1.5
        if re.search(r"ulubiona miara|favou?red inflation|dow jones|indeks dow|\bdow\b|s&p 500|wall street", text):
            s += 1.5
        if re.search(r"żywno|food|upraw|crop|rolni", text):
            s -= 3
        if len(n.get("title_pl") or "") > 130:
            s -= 1
        if _is_clickbait_item(n):
            s -= 8
        return s

    ranked = sorted(pool, key=lambda n: (score(n), n.get("published_at", "")), reverse=True)
    chosen, keys = [], []
    for pass_no in (0, 1):
      for n in ranked:
        title = _shorten_title(n.get("title_pl") or "")
        if not title:
            continue
        # w pierwszym przebiegu bierzemy tylko tytuły, które mieszczą się w całości
        if pass_no == 0 and "…" in title:
            continue
        if any(title.lower() == c.lower() for c in chosen):
            continue
        key = set(re.findall(r"\w{5,}", title.lower()))
        if any(len(key & k) >= 2 for k in keys):
            continue
        chosen.append(title)
        keys.append(key)
        if len(chosen) == 2:
            break
      if len(chosen) == 2:
        break
    if not chosen:
        return "Brak istotnych wiadomości rynkowych."
    text = "; ".join(chosen)
    if len(text) > 150 or "…" in text:
        text = chosen[0]
    if "…" in text:
        text = _shorten_title(text.replace("…", ""), 150)
    return text[0].upper() + text[1:]


def headline_is_good(h: str) -> bool:
    h = (h or "").strip()
    if len(h) < 8:
        return False
    if re.search(r"\(\+\d+", h) or h.startswith("Najważniejsze:") or h.startswith("Dzień w skrócie:"):
        return False
    if not is_polish_text(h):
        return False
    if re.search(r"historia przychodzi|history says|\?|…", h, re.I):
        return False
    return True


def gemini_day_headlines(days: dict, api_key: str) -> dict:
    """Prosi Gemini o krótki polski nagłówek dla każdego dnia. Zwraca {data: nagłówek}."""
    blocks = []
    for date, items in days.items():
        ranked = sorted(items, key=lambda n: (0 if _is_clickbait_item(n) else 1, n.get("impact", 2)), reverse=True)
        lines = [json.dumps({"tytul": n.get("title_pl"), "oryginal": n.get("title_original"),
                             "kategoria": n.get("category"), "wplyw": n.get("impact"),
                             "kierunek": n.get("direction"),
                             "clickbait_lub_poradnik": _is_clickbait_item(n)}, ensure_ascii=False)
                 for n in ranked[:25]]
        blocks.append(f"DZIEŃ {date}:\n" + "\n".join(lines))
    prompt = (
        "Jesteś redaktorem polskiego serwisu o rynku Nasdaq 100 (US100). Dla każdego dnia poniżej napisz "
        "JEDEN zwięzły nagłówek WYŁĄCZNIE PO POLSKU (maksymalnie 120 znaków), który naturalnie podsumowuje "
        "najważniejsze wydarzenia rynkowe tego dnia dla US100 (np. dane o inflacji, Fed, cła i Chiny, ruch indeksów, "
        "duże spółki technologiczne). Wybierz 1-2 najważniejsze tematy. Pomiń teksty typu clickbait, poradniki, "
        "'historia mówi', pytania retoryczne i zestawienia danych historycznych. Nie kopiuj jednego sensacyjnego tytułu. "
        "Nie dopisuj liczby pozostałych wiadomości (np. '(+12 inne)'). Nie używaj przedrostków 'Najważniejsze:'. "
        "Opieraj się wyłącznie na podanych tytułach, nie dodawaj faktów, liczb ani wydarzeń, których tam nie ma. "
        "Bez rekomendacji.\n\n" + "\n\n".join(blocks) +
        '\n\nZwróć wyłącznie JSON: {"days": [{"date": "RRRR-MM-DD", "headline_pl": "..."}]}'
    )
    result, info = gemini_generate(prompt, api_key)
    out = {}
    if isinstance(result, dict) and isinstance(result.get("days"), list):
        for d in result["days"]:
            if isinstance(d, dict) and d.get("date") in days and isinstance(d.get("headline_pl"), str):
                h = strip_html(d["headline_pl"]).strip()
                h = re.sub(r"^(Najważniejsze|Dzień w skrócie)\s*:\s*", "", h)
                if len(h) <= 160 and headline_is_good(h):
                    out[d["date"]] = h
    else:
        log("Historia: Gemini nie przygotował nagłówków:", info)
    return out



GEO_BACKFILL = [
    {
        "id": "backfill-cuba-ties-20261228",
        "title_original": "Cuba's foreign minister Rodriguez: Cuba severs diplomatic ties with US.",
        "title_pl": "Kuba zrywa stosunki dyplomatyczne z USA (MSZ Kuby)",
        "summary_pl": "Zerwanie stosunków dyplomatycznych zwiększa napięcie po amerykańskim ataku na Kubę.",
        "published_at": "2026-12-28T15:01+01:00",
        "direction": "SPADKOWY",
        "impact": 4,
    },
    {
        "id": "backfill-cuba-dialogue-20261228",
        "title_original": "Cuba's Diaz-Canel: Cuba willing to establish constructive dialogue with US",
        "title_pl": "Díaz-Canel: Kuba jest gotowa na konstruktywny dialog z USA",
        "summary_pl": "Sygnał gotowości do dialogu łagodzi obawy o dalszą eskalację.",
        "published_at": "2026-12-28T19:28+01:00",
        "direction": "WZROSTOWY",
        "impact": 4,
    },
]


def backfill_geo_history(items: list) -> list:
    """Dopisuje ważne depesze FinancialJuice, które filtr wcześniej odrzucił, jeśli ich nie ma."""
    have = " ".join((n.get("title_original") or "").lower() for n in items)
    out = list(items)
    for b in GEO_BACKFILL:
        key = "diplomatic ties" if "diplomatic" in b["title_original"].lower() else "constructive dialogue"
        if key in have:
            continue
        dt = datetime.fromisoformat(b["published_at"])
        rec = dict(b)
        rec.update({
            "category": "WAŻNE",
            "sentiment_pl": sentiment_label(b["direction"]),
            "datetime_pl": dt.strftime("%d.%m.%Y %H:%M"),
            "source": "FinancialJuice",
            "url": "https://www.financialjuice.com/feed.ashx?xy=rss",
            "ai": "fallback",
        })
        out.append(rec)
    out.sort(key=lambda n: n.get("published_at", ""), reverse=True)
    return out


def update_history(radar: dict, prev_radar: dict, now: datetime) -> dict:
    stored = load_json(HISTORY_PATH, None)
    first = not (isinstance(stored, dict) and isinstance(stored.get("items"), list))
    known: dict = {}
    if not first:
        for n in stored["items"]:
            if isinstance(n, dict) and n.get("id"):
                known[n["id"]] = n
    candidates = []
    if first:
        candidates.extend(_git_seed_news())
    candidates.extend([n for n in (prev_radar.get("news") or []) if isinstance(n, dict)])
    candidates.extend([n for n in (radar.get("news") or []) if isinstance(n, dict)])

    current_ids = {n.get("id") for n in (radar.get("news") or []) if isinstance(n, dict)}
    for n in candidates:
        rec = _history_record(n)
        if rec is None:
            continue
        old = known.get(rec["id"])
        if old is None:
            # wersja 1.8: nowe wpisy historii tylko dla wiadomości istotnych dla US100; wcześniejsze wpisy zostają
            title = rec.get("title_original") or rec.get("title_pl") or ""
            if rec["id"] not in current_ids and not news_filter.is_relevant(title):
                continue
            if not news_filter.is_relevant(title) and not news_filter.is_relevant(rec.get("title_pl") or ""):
                continue
            known[rec["id"]] = rec
        else:
            # aktualizuj tłumaczenie/ocenę, jeśli nowa wersja pochodzi z Gemini, a stara nie
            if rec.get("ai") == "gemini" or old.get("ai") != "gemini":
                for k in ("title_pl", "summary_pl", "category", "impact", "direction", "ai"):
                    if rec.get(k) not in (None, ""):
                        # nie nadpisuj polskiego tytułu angielskim
                        if k == "title_pl" and is_polish_text(old.get("title_pl") or "") and not is_polish_text(rec.get("title_pl") or ""):
                            continue
                        old[k] = rec[k]
            for k in ("direction", "sentiment_pl", "release_published_at"):
                if rec.get(k):
                    old.setdefault(k, rec[k])

    cutoff = now.astimezone(WARSAW) - timedelta(days=HISTORY_KEEP_DAYS)
    items = []
    for rec in known.values():
        dt = _hist_dt(rec)
        if dt is not None and dt >= cutoff:
            rec["datetime_pl"] = dt.strftime("%d.%m.%Y %H:%M")
            items.append(rec)
    items.sort(key=lambda n: n.get("published_at", ""), reverse=True)
    # wersja 1.11: usuń z historii szum i powtórzenia tej samej sprawy w danym dniu
    cleaned = []
    import news_republished
    for rec in items:
        if news_republished.is_stale(rec):
            continue
        title = rec.get("title_original") or rec.get("title_pl") or ""
        if news_filter.is_relevant(title) or news_filter.is_geo_keep(title):
            cleaned.append(rec)
    items = cleaned
    by_day_tmp: dict = {}
    for rec in items:
        dt = _hist_dt(rec)
        by_day_tmp.setdefault(dt.date().isoformat() if dt else "", []).append(rec)
    collapsed = []
    for day_items in by_day_tmp.values():
        collapsed.extend(news_filter.collapse_stories(
            day_items,
            lambda n: n.get("title_original") or n.get("title_pl") or "",
            lambda n: int(n.get("impact") or 0),
            time_of=_hist_dt,
        ))
    # wersja 1.12: podobne nagłówki o tej samej sprawie (np. dwie wersje "Futures Fall ... Enemy, Trump Says")
    by_day_hist: dict = {}
    for rec in collapsed:
        dt = _hist_dt(rec)
        by_day_hist.setdefault(dt.date().isoformat() if dt else "", []).append(rec)
    deduped = []
    for day_items in by_day_hist.values():
        deduped.extend(cluster_similar_news(day_items, window_h=24.0))
    items = sorted(deduped, key=lambda n: n.get("published_at", ""), reverse=True)
    items = backfill_geo_history(items)
    items = apply_nyt_backfill(items, now)
    items.sort(key=lambda n: n.get("published_at", ""), reverse=True)

    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    last_history_translation = stored.get("last_history_translation_at") if isinstance(stored, dict) else None
    history_key = ""
    if api_key and any(history_title_needs_polish(r) for r in items):
        if _minutes_since(last_history_translation, now) >= (119 if _night_ai(now) else 59):
            history_key = api_key
            last_history_translation = now.isoformat(timespec="seconds")
    # Pozostałe tytuły nadal są od razu tłumaczone prostszym tłumaczem.
    ensure_history_polish(items, history_key)
    for rec in items:
        rec["title_pl"] = fix_translation_artifacts(rec.get("title_pl") or "")
        rec["title_pl"] = news_filter.fix_market_translation(rec.get("title_original") or "", rec["title_pl"])
        apply_political_direction([rec])
        rec["direction"] = news_filter.correct_market_direction(rec.get("title_original") or rec.get("title_pl") or "", clean_dir(rec.get("direction")))
        rec["sentiment_pl"] = sentiment_label(rec.get("direction"))

    ctx = _PUSH_CONTEXT or {}
    hist_state = ctx.get("market_state")
    today_items, older_items = [], []
    for rec in items:
        rt = _hist_dt(rec)
        if rt is not None and rt.astimezone(WARSAW).date() == now.astimezone(WARSAW).date():
            today_items.append(rec)
        else:
            older_items.append(rec)
    impact_scale.carry_first_publication(items, list((prev_radar.get("news") or [])) + list(stored.get("items") or []) if isinstance(stored, dict) else list(prev_radar.get("news") or []))
    apply_news_quality(today_items, now, hist_state, ctx.get("evidence"), historical=True)
    apply_news_quality(older_items, now, None, ctx.get("evidence"), historical=True)
    import news_events
    _current_final = {n.get("id"): n for n in (radar.get("news") or []) if isinstance(n, dict)}
    import news_cleanup_midday as _nc_hist
    for _rec in today_items + older_items:
        _cur = _current_final.get(_rec.get("id"))
        if not _cur:
            continue
        _rule = _nc_hist.matched(str(_rec.get("title_original") or _rec.get("title_pl") or ""))
        if _rule and _rule.get("name") in _nc_hist.SUMMARIES:
            for _k in ("direction", "sentiment_pl", "summary_pl", "title_pl"):
                if _cur.get(_k) is not None:
                    _rec[_k] = _cur[_k]
            if not _cur.get("market_contradiction"):
                _rec.pop("market_contradiction", None)
    for _group in (today_items, older_items):
        for _i, _rec in enumerate(_group):
            _key = _nc_hist.sanction_group(news_events.title(_rec))
            if not _key or _rec.get("id") in _current_final:
                continue
            for _cur in _current_final.values():
                _a, _b = news_events._time(_rec), news_events._time(_cur)
                if (_key == _nc_hist.sanction_group(news_events.title(_cur))
                        and _a is not None and _b is not None
                        and _a.astimezone(WARSAW).date() == _b.astimezone(WARSAW).date()
                        and abs((_a - _b).total_seconds()) <= 24 * 3600):
                    _replacement = _history_record(_cur)
                    if _replacement:
                        news_events._remember(_rec)
                        _group[_i] = _replacement
                        items.append(_replacement)
                    break
    today_items = news_events.cleanup(today_items)
    older_items = news_events.cleanup(older_items)
    cleaned_ids = {id(rec) for rec in today_items + older_items}
    items = [rec for rec in items if id(rec) in cleaned_ids and not title_needs_translation(rec)]
    items.sort(key=lambda n: n.get("published_at", ""), reverse=True)

    by_day: dict = {}
    for rec in items:
        by_day.setdefault(_hist_dt(rec).date().isoformat(), []).append(rec)

    prev_days = {}
    if not first:
        for d in stored.get("days", []) or []:
            if isinstance(d, dict) and d.get("date"):
                prev_days[d["date"]] = d

    def signature(lst):
        # sygnatura uwzględnia też tytuły, żeby nagłówek przeliczyć po przetłumaczeniu pozycji
        blob = "|".join(sorted(n["id"] + "=" + (n.get("title_pl") or "") for n in lst))
        return hashlib.sha1(blob.encode()).hexdigest()[:12]

    days_out = []
    need_ai = {}
    for date in sorted(by_day.keys(), reverse=True):
        lst = by_day[date]
        sig = signature(lst)
        pd = prev_days.get(date)
        _same_after_cleanup = bool(pd and pd.get("items_sig") == sig)
        if pd and not _same_after_cleanup and pd.get("headline_source") == "gemini":
            _previous_day = copy.deepcopy(pd.get("items") or [])
            _previous_cleaned = news_events.cleanup(_previous_day)
            _same_after_cleanup = signature(_previous_cleaned) == sig
        if (pd and _same_after_cleanup and pd.get("headline_source") == "gemini"
                and headline_is_good(pd.get("headline_pl", ""))):
            headline, source = pd["headline_pl"], pd.get("headline_source", "fallback")
            if source != "gemini":
                need_ai[date] = lst
        else:
            headline, source = fallback_day_headline(lst), "fallback"
            need_ai[date] = lst
        d = datetime.fromisoformat(date).date()
        days_out.append({
            "date": date,
            "date_pl": f"{PL_WEEKDAYS[d.weekday()]}, {d.strftime('%d.%m.%Y')}",
            "headline_pl": headline,
            "headline_source": source,
            "items_sig": sig,
            "items": lst,
        })

    # dzień bieżący zmienia się często - nagłówek AI odświeżamy najwyżej raz na godzinę,
    # chyba że to pierwsze utworzenie historii albo któryś nagłówek jest wadliwy
    today = now.astimezone(WARSAW).date().isoformat()
    last_ai = stored.get("last_headline_ai_at") if not first else None
    last_headline_try = stored.get("last_headline_attempt_at") if isinstance(stored, dict) else None
    allow_ai = first
    try:
        allow_ai = allow_ai or last_ai is None or (now - datetime.fromisoformat(last_ai)) >= timedelta(minutes=55)
    except Exception:
        allow_ai = True
    bad = any(not headline_is_good(d["headline_pl"]) or d["headline_source"] != "gemini" for d in days_out)
    if bad:
        allow_ai = True
    ai_done = False
    if api_key and need_ai and allow_ai and _minutes_since(last_headline_try, now) >= (119 if _night_ai(now) else 55):
        last_headline_try = now.isoformat(timespec="seconds")
        heads = gemini_day_headlines(need_ai, api_key)
        for d in days_out:
            if d["date"] in heads:
                d["headline_pl"] = heads[d["date"]]
                d["headline_source"] = "gemini"
                ai_done = True
    if ai_done:
        last_ai = now.isoformat(timespec="seconds")

    # ostatnia kontrola: nagłówek zapasowy zawsze po polsku i bez "(+N inne)"
    for d in days_out:
        if not headline_is_good(d["headline_pl"]):
            d["headline_pl"] = fallback_day_headline(d["items"])
            d["headline_source"] = "fallback"

    import summary_consistency
    history_doc = {"items": items, "days": days_out}
    for rec in summary_consistency.history_items(history_doc):
        summary_consistency.normalize(rec)
    summary_errors = summary_consistency.problems(summary_consistency.history_items(history_doc))
    if summary_errors:
        raise ValueError("; ".join(summary_errors))

    doc = {
        "schema": 1,
        "updated_at": now.astimezone(WARSAW).isoformat(timespec="seconds"),
        "updated_label": f"Historia zaktualizowana: {now.astimezone(WARSAW).strftime('%d.%m.%Y %H:%M')} (czas PL)",
        "retention_days": HISTORY_KEEP_DAYS,
        "last_headline_ai_at": last_ai,
        "last_headline_attempt_at": last_headline_try,
        "last_history_translation_at": last_history_translation,
        "items": items,
        "days": days_out,
    }
    # mniej commitów: jeśli zmieniły się tylko znaczniki czasu, zostaw poprzedni plik historii bez zmian
    if isinstance(stored, dict):
        strip = lambda d: {k: v for k, v in d.items() if k not in ("updated_at", "updated_label")}
        if strip(stored) == strip(doc):
            doc = stored
    save_json(HISTORY_PATH, doc)
    log(f"Historia: {len(items)} wiadomości, {len(days_out)} dni" + (" (pierwsze utworzenie)" if first else ""))
    return doc


# ----------------------------------------------------------------------------
# Podgląd WWW (docs/index.html)
# ----------------------------------------------------------------------------

INDEX_TEMPLATE = r"""<!DOCTYPE html>
<html lang="pl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#0A0D12">
<title>US100 Market Radar</title>
<style>
  :root { --bg:#0A0D12; --card:#141922; --border:#232A36; --text:#F3F4F6; --muted:#9CA3AF; --green:#22C55E; --red:#EF4444; --amber:#F59E0B; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--text); font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }
  .wrap { max-width: 520px; margin: 0 auto; padding: 18px 14px 40px; }
  .hdr { display:flex; align-items:center; justify-content:space-between; gap:10px; }
  h1 { font-size: 22px; margin:0; letter-spacing:.3px; font-weight:800; }
  .sub { color: var(--muted); font-size: 12px; letter-spacing: 1.5px; margin-top: 3px; }
  .right { display:flex; align-items:center; gap:8px; }
  .pill { font-size: 12px; font-weight: 700; padding: 5px 10px; border-radius: 999px; background: rgba(156,163,175,.15); color: var(--muted); white-space: nowrap; }
  .pill.open { background: rgba(34,197,94,.15); color: var(--green); }
  button.refresh { width: 36px; height: 36px; border-radius: 50%; border: 1px solid var(--border); background: var(--card); color: var(--text); font-size: 18px; cursor: pointer; }
  .cards { display:grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 16px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 14px; min-width: 0; }
  .label { color: var(--muted); font-size: 12px; font-weight: 600; letter-spacing: .4px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .price { font-size: 30px; font-weight: 800; margin-top: 8px; white-space: nowrap; }
  .chg { font-size: 13px; margin-top: 6px; font-weight: 600; }
  .up { color: var(--green); } .down { color: var(--red); } .flat { color: var(--muted); }
  .trend { font-size: clamp(15px, 5.2vw, 24px); font-weight: 800; margin-top: 10px; white-space: nowrap; letter-spacing: .2px; }
  .t-WZROSTOWY { color: var(--green); } .t-SPADKOWY { color: var(--red); } .t-KONSOLIDACJA, .t-BRAK { color: var(--amber); }
  .basis { color: var(--muted); font-size: 12px; margin-top: 8px; }
  h2 { font-size: 15px; letter-spacing: .8px; margin: 22px 0 10px; font-weight: 800; }
  .news { display:flex; gap: 10px; padding: 10px 0; border-bottom: 1px solid rgba(35,42,54,.6); text-decoration: none; color: inherit; }
  .badge { flex: 0 0 auto; font-size: 11px; font-weight: 800; padding: 4px 8px; border-radius: 8px; height: fit-content; letter-spacing: .4px; }
  .b-WAZNE { background: rgba(239,68,68,.18); color: #F87171; }
  .b-RYNEK { background: rgba(249,115,22,.18); color: #FB923C; }
  .b-MAKRO { background: rgba(59,130,246,.18); color: #60A5FA; }
  .nt { font-weight: 700; font-size: 15px; line-height: 1.3; }
  .ns { color: #C3C8D1; font-size: 13px; margin-top: 3px; line-height: 1.35; }
  .nm { color: var(--muted); font-size: 12px; margin-top: 5px; display:flex; gap: 8px; flex-wrap: wrap; }
  .imp { border: 1px solid var(--border); border-radius: 6px; padding: 0 6px; }
  .analysis { margin-top: 18px; }
  .analysis .at { font-size: 13px; font-weight: 800; letter-spacing: .8px; color: #D1D5DB; }
  .analysis p { margin: 8px 0 0; font-size: 14px; line-height: 1.45; }
  .foot { display:flex; justify-content:space-between; color: var(--muted); font-size: 12px; margin-top: 16px; }
  .note { color: #6B7280; font-size: 11px; margin-top: 14px; line-height: 1.4; }
</style>
</head>
<body>
<div class="wrap">
  <div class="hdr">
    <div><h1>US100 MARKET RADAR</h1><div class="sub">AI MARKET INTELLIGENCE</div></div>
    <div class="right"><span id="status" class="pill">…</span><button class="refresh" onclick="load()" title="Odśwież">⟳</button></div>
  </div>
  <div class="cards">
    <div class="card"><div class="label" id="pricelabel">US100 (NQ=F · nie XTB)</div><div class="price" id="price">—</div><div class="chg" id="chg"></div></div>
    <div class="card"><div class="label">TENDENCJA</div><div class="trend" id="trend">—</div><div class="basis" id="basis"></div></div>
  </div>
  <h2>NAJWAŻNIEJSZE INFORMACJE</h2>
  <div id="news"></div>
  <div class="card analysis"><div class="at">ANALIZA AI</div><p id="analysis"></p></div>
  <div class="foot"><span id="updated"></span><span id="ai"></span></div>
  <div class="note">Cena kontraktu futures NQ=F (Yahoo Finance) – może różnić się od ceny US100 na XTB. To nie jest rekomendacja inwestycyjna.</div>
</div>
<script id="embedded" type="application/json">__EMBEDDED_JSON__<\/script>
<script>
function esc(s){ return String(s==null?'':s).replace(/[&<>"']/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }
function catClass(c){ return c === 'WAŻNE' ? 'b-WAZNE' : (c === 'MAKRO' ? 'b-MAKRO' : 'b-RYNEK'); }
function render(d){
  var m = d.market||{}, t = d.trend||{};
  var st = document.getElementById('status');
  st.textContent = m.status || (m.market_open ? 'NA ŻYWO' : 'ZAMKNIĘTY');
  st.className = 'pill' + (m.market_open ? ' open' : '');
  document.getElementById('price').textContent = m.price_pl || '—';
  if (m.label) document.getElementById('pricelabel').textContent = m.label;
  var chg = document.getElementById('chg');
  chg.textContent = m.change_pl || '';
  chg.className = 'chg ' + ((m.change_pct||0) > 0 ? 'up' : ((m.change_pct||0) < 0 ? 'down' : 'flat'));
  var tr = document.getElementById('trend');
  tr.textContent = t.status || '—';
  tr.className = 'trend t-' + (t.status || '');
  document.getElementById('basis').textContent = (t.basis || '15m · EMA20/50 + RSI') + (t.detail ? ' · ' + t.detail : '');
  var box = document.getElementById('news');
  var items = d.news || [];
  box.innerHTML = items.map(function(n){
    return '<a class="news" href="' + esc(n.url) + '" target="_blank" rel="noopener">' +
      '<span class="badge ' + catClass(n.category) + '">' + esc(n.category) + '</span>' +
      '<span><div class="nt">' + esc(n.title_pl) + '</div><div class="ns">' + esc(n.summary_pl) + '</div>' +
      '<div class="nm"><span>' + esc(n.time_pl) + ' · ' + esc(n.source) + '</span><span class="imp">Wpływ: ' + esc(n.impact) + '/5</span></div></span></a>';
  }).join('') || '<div class="ns">Brak informacji.</div>';
  document.getElementById('analysis').textContent = (d.analysis||{}).text_pl || '';
  document.getElementById('updated').textContent = d.updated_label || '';
  document.getElementById('ai').textContent = (d.meta||{}).ai === 'gemini' ? 'AI: Gemini' : 'AI: tryb zapasowy';
}
async function load(){
  try {
    var r = await fetch('radar.json?t=' + Date.now(), {cache:'no-store'});
    if(!r.ok) throw new Error(r.status);
    render(await r.json());
  } catch(e) {
    try { render(JSON.parse(document.getElementById('embedded').textContent)); } catch(_) {}
  }
}
load();
setInterval(load, 5*60*1000);
<\/script>
</body>
</html>
"""


def write_index(radar: dict) -> None:
    embedded = json.dumps(radar, ensure_ascii=False).replace("</", "<\\/")
    INDEX_PATH.write_text(INDEX_TEMPLATE.replace("__EMBEDDED_JSON__", embedded), encoding="utf-8")
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        log("KRYTYCZNY BŁĄD:", repr(exc))
        raise
