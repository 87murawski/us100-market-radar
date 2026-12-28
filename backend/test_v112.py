import sys, unittest
from datetime import datetime
from zoneinfo import ZoneInfo
sys.path.insert(0, ".")
import update_radar as ur
import news_filter as nf
import calendar_feed as cf

W = ZoneInfo("Europe/Warsaw")


def at(h, m, day=28, month=12, year=2026):
    return datetime(year, month, day, h, m, tzinfo=W)


class LiveQqqTest(unittest.TestCase):
    def qqq(self, now, age=30):
        ts = int(now.timestamp()) - age
        bars = [{"t": ts - (19 - i) * 60, "c": 680.0} for i in range(19)]
        bars[4]["c"] = 679.5  # dokładnie 15 min przed ostatnią świecą
        bars.append({"t": ts, "c": 678.0})
        return {"bars": bars, "last_bar_time": ts, "last_bar_price": 678.0, "prev_close": 680.84, "time": ts}

    def test_change_and_15m(self):
        now = at(15, 25)
        r = ur.qqq_live_change(self.qqq(now), now)
        self.assertAlmostEqual((678.0 - 680.84) / 680.84 * 100, r["change_pct"], places=3)
        self.assertAlmostEqual((678.0 - 679.5) / 679.5 * 100, r["change_15m_pct"], places=3)
        self.assertTrue(r["label"].startswith("QQQ na żywo: -0,42% (15:2"))
        self.assertIn("nie XTB", r["label"])

    def test_stale_qqq_gives_none(self):
        now = at(3, 0)
        self.assertIsNone(ur.qqq_live_change(self.qqq(now, age=3600), now))
        self.assertIsNone(ur.qqq_live_change(None, now))

    def test_live_price_detected(self):
        self.assertTrue(ur.displayed_price_is_live({"label": "US100 (^NDX · na żywo · nie XTB)"}))
        self.assertFalse(ur.displayed_price_is_live({"label": "US100 (NQ=F · opóźn. ~10 min · nie XTB)"}))
        self.assertFalse(ur.displayed_price_is_live({"label": "US100 (^NDX · zamknięcie sesji 22:00 · nie XTB)"}))


class StatusTest(unittest.TestCase):
    def test_daily_break_is_przerwa(self):
        now = at(23, 30)
        self.assertEqual("PRZERWA", ur.market_status_label({"market_open": False}, now))

    def test_after_close_before_break_keeps_session_closed(self):
        self.assertEqual("ZAMKNIĘCIE SESJI", ur.market_status_label({"market_open": True, "session_closed": True}, at(22, 30)))
        self.assertEqual("NA ŻYWO", ur.market_status_label({"market_open": True}, at(17, 0)))

    def test_weekend_and_holiday_closed(self):
        self.assertEqual("ZAMKNIĘTY", ur.market_status_label({"market_open": False}, at(23, 30, day=27)))  # niedziela
        self.assertEqual("ZAMKNIĘTY", ur.market_status_label({"market_open": False}, at(23, 30, day=1, month=1, year=2027)))  # piątek -> weekend
        self.assertEqual("ZAMKNIĘTY", ur.market_status_label({"market_open": False}, at(16, 0, day=25)))  # święto
        self.assertEqual("ZAMKNIĘTY", ur.market_status_label({"market_open": False}, at(23, 30, day=2, month=1, year=2027)))  # sobota


class DuplicateTest(unittest.TestCase):
    A = "Dow Jones Futures Fall: Trump Says This Is Our 'Most Dangerous Enemy'; Amazon, SpaceX, Visa Near Buy Points"
    B = "Futures Fall; This Is Our 'Biggest Enemy,' Trump Says"

    def test_pair_collapses(self):
        self.assertTrue(ur.same_event(self.A, self.B))
        self.assertEqual(nf.story_key(self.A), nf.story_key(self.B))
        news = [{"title_original": self.A, "impact": 3, "published_at": "2026-12-28T03:39+01:00"},
                {"title_original": self.B, "impact": 3, "published_at": "2026-12-28T03:39+01:00"}]
        self.assertEqual(1, len(ur.cluster_similar_news(news, window_h=24)))

    def test_unrelated_not_merged(self):
        self.assertFalse(ur.same_event("US strikes Cuba", "Israel strikes Gaza"))
        self.assertNotEqual("fedenemy", nf.story_key("Nvidia shares fall 3% premarket after Singapore charges former customer Megaspeed"))


class CalendarQuietTest(unittest.TestCase):
    def test_nextweek_404_is_quiet(self):
        import urllib.error
        orig = cf._get

        def fake(url, timeout=20):
            if "nextweek" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
            return b"[]"
        cf._get = fake
        try:
            status = []
            cf.from_forexfactory(status)
        finally:
            cf._get = orig
        joined = " ".join(status)
        self.assertIn("jeszcze nieopublikowany", joined)
        self.assertNotIn("błąd", joined)
        self.assertNotIn("HTTPError", joined)


if __name__ == "__main__":
    unittest.main()


class GeminiListResponseTest(unittest.TestCase):
    def test_list_response_does_not_break_history(self):
        orig = ur.gemini_generate
        ur.gemini_generate = lambda prompt, key: (None, "lista")
        try:
            self.assertEqual({}, ur.gemini_translate_titles([{"id": "x", "title_original": "Stocks fall"}], "k"))
            self.assertEqual({}, ur.gemini_day_headlines({"2026-12-28": []}, "k"))
        finally:
            ur.gemini_generate = orig
        # odpowiedź będąca listą jest normalizowana w gemini_generate
        import inspect
        self.assertIn("isinstance(parsed, list)", inspect.getsource(ur.gemini_generate))
