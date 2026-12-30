import sys, unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo
sys.path.insert(0, ".")
import pandas as pd
import update_radar as ur

W = ZoneInfo("Europe/Warsaw")
NY = ZoneInfo("America/New_York")

def at(h, m, day=28, month=12, year=2026):
    return datetime(year, month, day, h, m, tzinfo=W)

def chart(symbol, now, age=30, price=100.0, prev=99.0):
    ts = int(now.timestamp()) - age
    bars = [{"t": ts - (59-i)*60, "o": price, "h": price+1, "l": price-1, "c": price} for i in range(60)]
    frame = pd.DataFrame(
        [{"Open": price+i*.01, "High": price+i*.01+1, "Low": price+i*.01-1, "Close": price+i*.01} for i in range(60)],
        index=[datetime.fromtimestamp(ts-(59-i)*900, tz=timezone.utc) for i in range(60)])
    return {"symbol": symbol, "bars": bars, "frame": frame, "price": price, "time": ts,
            "prev_close": prev, "change_pct": (price-prev)/prev*100, "last_bar_time": ts,
            "last_bar_price": price, "day_high": price+1, "day_low": price-1}

class OvernightPriceTest(unittest.TestCase):
    def run_case(self, now, qqq_fresh=True, nq_age=600):
        q = chart("QQQ", now, 30 if qqq_fresh else 3600, 678.0, 680.0)
        n = chart("^NDX", now, 10, 27924.63, 28003.51)
        f = chart("NQ=F", now, nq_age, 28161.0, 28184.75)
        last = now - timedelta(seconds=nq_age)
        m = {"symbol": "NQ=F", "price": 28161.0, "prev_close": 28184.75,
             "change_pct": (28161.0-28184.75)/28184.75*100,
             "change_reference": ur.NQ_CHANGE_REF, "last_trade_time": last,
             "market_open": ur.schedule_open(now), "data_stale": ur.futures_price_stale(now, last),
             "m15": f["frame"]}
        charts = {"QQQ": q, "^NDX": n, "NQ=F": f}
        with patch.object(ur, "fetch_chart", side_effect=lambda sym, interval, rng: charts[sym]):
            info = ur.apply_realtime_sources(m, now)
        return m, info, q

    def assert_futures(self, now, trend, qqq_fresh=True):
        m, info, q = self.run_case(now, qqq_fresh=qqq_fresh)
        self.assertEqual("NQ=F", m["symbol"])
        self.assertEqual(28161.0, m["price"])
        self.assertEqual("US100 (NQ=F · opóźnienie ok. 10 min · nie XTB)", m["label"])
        self.assertEqual("OTWARTY", ur.market_status_label(m, now))
        self.assertTrue(m["market_open"])
        self.assertFalse(m["data_stale"])
        self.assertEqual(trend, info["source"])
        live = ur.qqq_live_change(info["qqq"], now)
        if qqq_fresh:
            self.assertIsNotNone(live)
            self.assertIn("change_15m_label", live)
        else:
            self.assertIsNone(live)
        return m, info

    def test_2230_after_cash_close(self):
        self.assert_futures(at(22, 30), "QQQ")
        self.assert_futures(at(22, 0), "QQQ")

    def test_2330_daily_break(self):
        now = at(23, 30)
        m, info, _ = self.run_case(now, nq_age=31*60)
        self.assertEqual("NQ=F", m["symbol"])
        self.assertEqual(ur.NQ_CLOSED_LABEL, m["label"])
        self.assertEqual("PRZERWA", ur.market_status_label(m, now))
        self.assertFalse(m["market_open"])
        self.assertFalse(m["data_stale"])

    def test_0011_after_reopen(self):
        self.assert_futures(at(0, 11, day=29), "QQQ")

    def test_0300_overnight(self):
        self.assert_futures(at(3, 0, day=29), "NQ=F", qqq_fresh=False)
        # Nawet świeża świeca QQQ poza jego godzinami nie zmienia nocnego źródła trendu.
        self.assert_futures(at(3, 0, day=29), "NQ=F", qqq_fresh=True)

    def test_1525_premarket(self):
        self.assert_futures(at(15, 25, day=29), "QQQ")

    def test_1600_regular_session(self):
        now = at(16, 0, day=29)
        m, info, _ = self.run_case(now)
        self.assertEqual("^NDX", m["symbol"])
        self.assertEqual(27924.63, m["price"])
        self.assertEqual("^NDX", info["source"])
        self.assertEqual("NA ŻYWO", ur.market_status_label(m, now))

    def test_weekend_and_sunday_reopen(self):
        for now in (at(12, 0, day=26), at(23, 59, day=27), at(23, 0, day=25)):
            m, _, _ = self.run_case(now, qqq_fresh=False, nq_age=7200)
            self.assertEqual("NQ=F", m["symbol"])
            self.assertEqual(ur.NQ_CLOSED_LABEL, m["label"])
            self.assertEqual("ZAMKNIĘTY", ur.market_status_label(m, now))
            self.assertFalse(m["data_stale"])
        self.assert_futures(at(0, 11, day=28), "NQ=F", qqq_fresh=False)

    def test_holiday(self):
        now = at(16, 0, day=1, month=1, year=2027)
        m, _, _ = self.run_case(now, qqq_fresh=False, nq_age=7200)
        self.assertEqual("ZAMKNIĘTY", ur.market_status_label(m, now))
        self.assertFalse(ur.schedule_open(at(19, 30, day=18, month=1, year=2027)))
        self.assertTrue(ur.schedule_open(at(0, 11, day=19, month=1, year=2027)))

    def test_stale_qqq_falls_back_to_futures(self):
        m, info = self.assert_futures(at(22, 30), "NQ=F", qqq_fresh=False)
        self.assertIsNone(info["move_bars"])

    def test_delay_threshold_and_reopen_grace(self):
        now = at(3, 0, day=29)
        for age in (10, 15, 20, 25):
            self.assertFalse(ur.futures_price_stale(now, now-timedelta(minutes=age)))
        import futures_fallback
        with patch.object(futures_fallback, "ndx_close", return_value=None):
            m, _, _ = self.run_case(now, qqq_fresh=False, nq_age=26*60)
        self.assertTrue(m["data_stale"])
        self.assertEqual("STARE DANE", ur.market_status_label(m, now))
        previous = at(22, 59, day=28)
        self.assertFalse(ur.futures_price_stale(at(0, 5, day=29), previous))
        self.assertTrue(ur.futures_price_stale(at(0, 20, day=29), previous))

    def test_dst_uses_new_york(self):
        # 17.03.2027: USA już po zmianie czasu, Europa jeszcze przed; różnica 5 godzin.
        d = lambda h, m: datetime(2027, 3, 17, h, m, tzinfo=NY)
        self.assert_futures(d(16, 30), "QQQ")
        self.assertEqual("PRZERWA", ur.market_status_label({"market_open": ur.schedule_open(d(17, 30))}, d(17, 30)))
        self.assert_futures(d(18, 11), "QQQ")
        self.assertEqual("regular", ur.us_session_phase(d(10, 0)))
        summer = datetime(2027, 7, 14, 16, 30, tzinfo=NY)
        self.assert_futures(summer, "QQQ")

    def test_futures_change_uses_previous_settlement(self):
        ref, label = ur.futures_reference({"previousClose": 28184.75, "chartPreviousClose": 27814.5}, 28161.0, 28272.5, 28000.0)
        self.assertEqual(28184.75, ref)
        self.assertEqual("vs poprzednie rozliczenie NQ=F", label)
        ref, label = ur.futures_reference({"regularMarketChangePercent": 1.0}, 101.0, None, 90.0)
        self.assertAlmostEqual(100.0, ref)
        ref, label = ur.futures_reference({}, 101.0, 99.0, 90.0)
        self.assertEqual((99.0, "vs poprzednie zamknięcie NQ=F"), (ref, label))

if __name__ == "__main__":
    unittest.main()


_offline_patches = []

def setUpModule():
    from unittest import mock
    import futures_fallback
    import update_radar
    _offline_patches.extend([
        mock.patch.object(futures_fallback, "find_futures", return_value=(None, ["test: brak źródeł"])),
        mock.patch.object(futures_fallback, "_cnbc_candidates", return_value=(None, {})),
    ])
    for p in _offline_patches:
        p.start()

def tearDownModule():
    for p in _offline_patches:
        p.stop()
    _offline_patches.clear()
