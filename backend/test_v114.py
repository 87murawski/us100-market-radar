import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

sys.path.insert(0, ".")
import pandas as pd
import analysis_concrete as ac
import calendar_feed as cf
import news_filter as nf
import update_radar as ur

WARSAW = ZoneInfo("Europe/Warsaw")
NY = ZoneInfo("America/New_York")
ac.init(WARSAW, ur.pl_number, ur.pl_pct)


def _make_15m_frame(closes, start_utc=None):
    if start_utc is None:
        start_utc = datetime(2026, 12, 30, 6, 0, tzinfo=timezone.utc)
    rows = []
    idx = []
    for i, c in enumerate(closes):
        t = start_utc + timedelta(minutes=15 * i)
        idx.append(t)
        rows.append({"Open": c, "High": c + 6.0, "Low": c - 6.0, "Close": float(c)})
    return pd.DataFrame(rows, index=idx)


class TrendStabilityV114Test(unittest.TestCase):
    def test_flat_or_tiny_day_change_is_brak_przewagi(self):
        # Nawet gdy EMA20 > EMA50, przy śladowej zmianie dziennej (-0.08%) nie pokazuje WZROSTOWY
        closes = [27700 + i * 2.5 for i in range(60)]
        df = _make_15m_frame(closes)
        tr = ur.compute_trend(df, session_change_pct=-0.08, live_price=closes[-1])
        self.assertEqual("BRAK PRZEWAGI", tr["status"])
        self.assertFalse(tr["confirmed"])
        self.assertFalse(tr["edge_strong"])

    def test_single_bar_bounce_does_not_flip_trend_against_ema(self):
        # Długi spadek (EMA20 < EMA50), potem 1 świeca odbicia na +0.25% nie może dać WZROSTOWY
        closes = [28000 - i * 4.0 for i in range(58)] + [27810.0, 27845.0]
        df = _make_15m_frame(closes)
        tr = ur.compute_trend(df, session_change_pct=0.25, live_price=27845.0)
        self.assertEqual("BRAK PRZEWAGI", tr["status"])

    def test_confirmed_downtrend_requires_alignment(self):
        closes = [28000 - i * 5.0 for i in range(60)]
        df = _make_15m_frame(closes)
        tr = ur.compute_trend(df, session_change_pct=-0.65, live_price=closes[-1])
        self.assertEqual("SPADKOWY", tr["status"])
        self.assertTrue(tr["confirmed"])
        self.assertTrue(tr["edge_strong"])

    def test_v110_guard_no_false_bullish_on_down_day(self):
        st = ur.guard_trend_status("WZROSTOWY", ema20=99.0, ema50=100.0, close=99.5, rsi14=55.0, session_change_pct=-0.5)
        self.assertEqual("BRAK PRZEWAGI", st)


class AnalysisHonestyV114Test(unittest.TestCase):
    def _base_inputs(self):
        now = datetime(2026, 12, 30, 15, 25, tzinfo=WARSAW)
        ts = int(now.timestamp())
        bars_1m = [{"t": ts - (60 - i) * 60, "o": 27800.0, "h": 27805.0, "l": 27795.0, "c": 27800.0 + i * 0.1} for i in range(61)]
        bars_15m = [{"t": ts - (20 - i) * 900, "o": 27800.0, "h": 27820.0, "l": 27780.0, "c": 27800.0} for i in range(21)]
        market = {
            "symbol": "^NDX", "label": "US100 (^NDX · na żywo · nie XTB)",
            "price": 27806.0, "prev_close": 27800.0, "change_pct": 0.02,
            "change_reference": ur.NDX_CHANGE_REF, "market_open": True,
            "day_high": 27820.0, "day_low": 27780.0,
        }
        trend = {
            "status": "BRAK PRZEWAGI", "source": "^NDX", "rsi14": 51.0,
            "ema20": 27802.0, "ema50": 27805.0, "ema_gap_atr": -0.1,
            "close_15m": 27806.0, "strength": 50, "confirmed": False, "edge_strong": False,
            "move_now": {"status": "KONSOLIDACJA"},
        }
        cal = {"events": [{
            "id": "pmi1", "title_pl": "Chicago PMI",
            "time_utc": (now + timedelta(minutes=20)).astimezone(timezone.utc).isoformat(timespec="minutes"),
            "time_pl": (now + timedelta(minutes=20)).isoformat(timespec="minutes"),
            "hour_pl": "15:45", "importance": "średnia", "forecast": "56",
        }]}
        ma = nf.parse_macro_actual("FinancialJuice: US Chicago PMI Actual 53.9 (Forecast 56, Previous 55.2)")
        news = [{
            "id": "m1", "title_pl": ma["title_pl"], "title_original": "US Chicago PMI Actual 53.9 (Forecast 56, Previous 55.2)",
            "impact": 4, "direction": "SPADKOWY", "sentiment_pl": "NIEKORZYSTNA",
            "published_at": (now - timedelta(minutes=5)).isoformat(), "macro_actual": ma,
        }]
        return now, bars_1m, bars_15m, market, trend, cal, news

    def test_balanced_analysis_says_brak_wyraznej_przewagi_and_lists_macro_60m(self):
        now, b1, b15, m, tr, cal, news = self._base_inputs()
        f = ac.build_facts(m, tr, news, now, price_bars_1m=b1, price_bars_15m=b15,
                           level_bars_15m=b15, level_last_price=27806.0, qqq_bars_1m=None, calendar=cal, prev_analysis=None)
        self.assertFalse(f["trend_strong"])
        self.assertEqual(1, len(f["macro_next_60m"]))
        self.assertIsNotNone(f.get("latest_macro_actual"))
        txt = ac.fallback_concrete(f)
        self.assertIn("brak wyraźnej przewagi", txt.lower())
        self.assertIn("15:45", txt)
        self.assertIn("Chicago PMI", txt)
        self.assertIn("poniżej prognozy", txt)
        ok, why = ac.validate_analysis(txt, f)
        self.assertTrue(ok, why + " | " + txt)

    def test_validation_rejects_edge_claim_when_weak_or_balanced(self):
        now, b1, b15, m, tr, cal, news = self._base_inputs()
        f = ac.build_facts(m, tr, news, now, price_bars_1m=b1, price_bars_15m=b15,
                           level_bars_15m=b15, level_last_price=27806.0, qqq_bars_1m=None, calendar=cal, prev_analysis=None)
        bad = "US100: 27 806,0 (nie XTB). Wsparcie 27 780,0. Kupujący mają przewagę na 15m. O 15:45 Chicago PMI."
        ok, why = ac.validate_analysis(bad, f)
        self.assertFalse(ok)


class DayChangeReferenceV114Test(unittest.TestCase):
    def test_premarket_uses_qqq_change_vs_ndx_close_with_delayed_nq_price(self):
        now = datetime(2026, 12, 30, 15, 25, tzinfo=WARSAW)
        ts = int(now.timestamp())
        qqq_bars = [{"t": ts - (59 - i) * 60, "o": 678.0, "h": 678.5, "l": 677.5, "c": 678.05} for i in range(60)]
        qqq_frame = _make_15m_frame([678.0] * 60, start_utc=now.astimezone(timezone.utc) - timedelta(hours=15))
        qqq = {"symbol": "QQQ", "bars": qqq_bars, "frame": qqq_frame, "price": 678.05, "time": ts - 30,
               "prev_close": 678.67, "change_pct": -0.091, "last_bar_time": ts - 30, "last_bar_price": 678.05}
        ndx = {"symbol": "^NDX", "bars": [], "frame": None, "price": 27755.77, "time": ts - 50000,
               "prev_close": 27924.63, "change_pct": -0.60, "last_bar_time": ts - 50000}
        m = {"symbol": "NQ=F", "price": 28158.0, "prev_close": 28020.75, "change_pct": 0.49,
             "change_reference": ur.NQ_CHANGE_REF, "last_trade_time": now - timedelta(minutes=10),
             "market_open": True, "data_stale": False, "m15": _make_15m_frame([28158.0] * 60)}
        with patch.object(ur, "fetch_chart", side_effect=lambda sym, interval, rng: qqq if sym == "QQQ" else ndx):
            import futures_fallback
            with patch.object(futures_fallback, "_cnbc_candidates", return_value=(None, {})):
                ur.apply_realtime_sources(m, now)
        self.assertEqual("NQ=F", m["symbol"])
        self.assertIn("opóźnienie", m["label"])
        self.assertIn("nie XTB", m["label"])
        self.assertEqual("zmiana QQQ vs zamknięcie QQQ", m["change_reference"])
        self.assertAlmostEqual(-0.091, m["change_pct"], places=2)


class MacroAndBreakingNewsV114Test(unittest.TestCase):
    def test_calendar_includes_chicago_pmi_and_weekly_eia(self):
        now = datetime(2026, 12, 30, 14, 0, tzinfo=WARSAW)
        eia = cf.weekly_eia_crude(now, days_ahead=14)
        self.assertTrue(any(e["date"] == "2026-12-30" and e["hour_pl"] == "16:30" for e in eia))
        # FF_RULES matches Chicago PMI & Crude Oil Inventories
        self.assertTrue(any(r[1] == "Chicago PMI" for r in cf.FF_RULES))
        self.assertTrue(any(r[1] == "Zapasy ropy w USA (EIA)" for r in cf.FF_RULES))

    def test_macro_reminder_15m_before(self):
        now = datetime(2026, 12, 30, 15, 32, tzinfo=WARSAW)
        cal = {"events": [{
            "id": "e1", "title_pl": "Chicago PMI",
            "time_utc": datetime(2026, 12, 30, 14, 45, tzinfo=timezone.utc).isoformat(timespec="minutes"),
            "hour_pl": "15:45", "importance": "średnia", "forecast": "56",
        }]}
        rems = ur.macro_reminder_items(cal, now)
        self.assertEqual(1, len(rems))
        self.assertIn("15:45", rems[0]["title_pl"])
        self.assertIn("Chicago PMI", rems[0]["title_pl"])
        self.assertTrue(rems[0]["synthetic"])

    def test_financialjuice_actual_parser_chicago_pmi_and_eia(self):
        c1 = nf.classify("FinancialJuice: US Chicago PMI Actual 53.9 (Forecast 56, Previous 55.2)")
        self.assertTrue(c1["keep"])
        self.assertEqual(4, c1["impact"])
        self.assertEqual("SPADKOWY", c1["direction"])
        self.assertIn("53,9", c1["macro_actual"]["title_pl"])
        self.assertIn("poniżej prognozy", c1["macro_actual"]["title_pl"])

        c2 = nf.classify("FinancialJuice: US EIA Crude Oil Inventories Actual 4.96M (Forecast 0.5M, Previous -1.2M)")
        self.assertTrue(c2["keep"])
        self.assertEqual(3, c2["impact"])
        self.assertIn("4,96M", c2["macro_actual"]["title_pl"])

    def test_nyt_1632_spacex_claude_anthropic_tesla_kept(self):
        for title in [
            "FinancialJuice: SpaceX covertly used Claude to train Grok; Anthropic cut SpaceX, Tesla off - NYT",
            "NYT: Anthropic cuts off SpaceX and Tesla after SpaceX covertly used Claude to train Grok",
            "WSJ: OpenAI in talks with Microsoft over compute deal",
            "Bloomberg: Nvidia faces fresh review from US regulators",
            "Reuters: Apple supplier flags slower iPhone orders",
            "The Information: Meta reshapes AI lab",
            "FT: Amazon expands AI data center spending",
        ]:
            c = nf.classify(title)
            self.assertTrue(c["keep"], f"Dropped: {title} ({c})")
            self.assertGreaterEqual(c["impact"], 3, f"Low impact: {title} ({c})")


class SuddenMoveAlertV114Test(unittest.TestCase):
    def test_sudden_drop_triggers_alert_with_cause_and_cooldown(self):
        now = datetime(2026, 12, 30, 16, 37, tzinfo=WARSAW)
        ts = int(now.timestamp())
        # Spadek -0.60% w 7 minut (27800 -> 27633)
        bars = [{"t": ts - (15 - i) * 60, "o": 27800.0, "h": 27805.0, "l": 27795.0, "c": 27800.0} for i in range(9)]
        for k, px in enumerate([27770, 27740, 27710, 27680, 27660, 27645, 27633]):
            bars.append({"t": ts - (6 - k) * 60, "o": px, "h": px, "l": px, "c": float(px)})

        news = [{
            "id": "nyt1", "title_pl": "NYT: Anthropic odciął SpaceX i Teslę od Claude",
            "impact": 4, "published_at": (now - timedelta(minutes=5)).isoformat(),
            "_published": now - timedelta(minutes=5),
        }]
        alert = ur.detect_sudden_move(bars, "^NDX", now, news, prev_alerts=[], cooldown_min=30)
        self.assertIsNotNone(alert)
        self.assertEqual("NAGŁY RUCH", alert["category"])
        self.assertEqual("SPADKOWY", alert["direction"])
        self.assertIn("Anthropic", alert["summary_pl"])

        # Mocked ntfy send
        with patch.object(ur, "send_ntfy", return_value=True) as mocked:
            ok = ur.send_ntfy("test-topic", alert)
            self.assertTrue(ok)
            mocked.assert_called_once()

        # Cooldown blokuje drugi alert w tym samym kierunku w ciągu 30 min
        prev = [{"id": alert["id"], "direction": "SPADKOWY", "at": (now - timedelta(minutes=10)).isoformat()}]
        again = ur.detect_sudden_move(bars, "^NDX", now, news, prev_alerts=prev, cooldown_min=30)
        self.assertIsNone(again)

    def test_sudden_move_without_recent_news_says_bez_jednoznacznej_przyczyny(self):
        now = datetime(2026, 12, 30, 16, 37, tzinfo=WARSAW)
        ts = int(now.timestamp())
        bars = [{"t": ts - (12 - i) * 60, "o": 27800.0, "h": 27800.0, "l": 27800.0, "c": 27800.0} for i in range(6)]
        bars.append({"t": ts, "o": 27650.0, "h": 27650.0, "l": 27650.0, "c": 27650.0})
        alert = ur.detect_sudden_move(bars, "^NDX", now, news=[], prev_alerts=[], cooldown_min=30)
        self.assertIsNotNone(alert)
        self.assertEqual("bez jednoznacznej przyczyny", alert["summary_pl"])


if __name__ == "__main__":
    unittest.main()
