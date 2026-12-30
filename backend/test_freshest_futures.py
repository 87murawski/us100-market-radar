import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as u
import futures_fallback as ff
import analysis_concrete as ac
import health_check as hc
import test_futures_fallback_20261230 as base


class FreshestFuturesTests(unittest.TestCase):
    def setUp(self):
        self.c = base.FuturesFallbackTests("test_stale_yahoo_uses_current_cnbc")
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)

    def test_fresher_cnbc_wins_over_still_valid_yahoo(self):
        m = self.c.market(age=14)
        m["day_high"] = m["day_low"] = None
        u.apply_realtime_sources(m, self.c.now)
        self.assertEqual(m["price_provider"], "CNBC")
        self.assertEqual((self.c.now-m["last_trade_time"]).total_seconds(), 60)
        self.assertNotIn("futures_feed", m)
        self.assertTrue(m["day_high"] and m["day_low"])
        self.assertEqual(m["futures_selection"]["selected"], "CNBC")

    def test_fresher_yahoo_wins_and_borrows_missing_futures_range(self):
        m = self.c.market(age=0)
        m["day_high"] = m["day_low"] = None
        info = u.apply_realtime_sources(m, self.c.now)
        self.assertEqual(m["price_provider"], "Yahoo Finance")
        self.assertEqual(m["day_range_provider"], "CNBC")
        cnbc = ff._cnbc_chart(u, "1D", self.c.now)
        self.assertEqual(m["day_high"], max(cnbc["day_high"], m["price"]))
        self.assertEqual(m["day_low"], min(cnbc["day_low"], m["price"]))
        facts, _ = self.c.facts(m, info)
        self.assertEqual(facts["day_high"], round(m["day_high"], 2))
        self.assertEqual(facts["day_low"], round(m["day_low"], 2))

    def test_tie_prefers_yahoo(self):
        m = self.c.market(age=1)
        u.apply_realtime_sources(m, self.c.now)
        self.assertEqual(m["price_provider"], "Yahoo Finance")

    def test_invalid_cnbc_does_not_replace_yahoo(self):
        m = self.c.market(age=10)
        future = ff._cnbc_chart(u, "1D", self.c.now)
        future["time"] = self.c.now.replace(hour=23, minute=0)
        wrong = dict(ff._cnbc_chart(u, "1D", self.c.now), price=100.0)
        for bad in (future, wrong):
            current = self.c.market(age=10)
            with mock.patch.object(ff, "_cnbc_chart", return_value=bad), \
                 mock.patch.object(ff, "cnbc_quote", side_effect=RuntimeError("brak")):
                u.apply_realtime_sources(current, self.c.now)
            self.assertEqual(current["price_provider"], "Yahoo Finance")
            self.assertEqual(current["price"], m["price"])

    def test_range_from_yahoo_candles_when_no_metadata(self):
        self.c.cnbc = False
        m = self.c.market(age=10)
        m["day_high"] = m["day_low"] = None
        u.apply_realtime_sources(m, self.c.now)
        self.assertLessEqual(m["day_low"], m["price"])
        self.assertGreaterEqual(m["day_high"], m["price"])
        self.assertEqual(m["day_range_provider"], "Yahoo Finance")

    def test_source_change_regenerates_saved_analysis_both_ways(self):
        m1 = self.c.market(age=14)
        i1 = u.apply_realtime_sources(m1, self.c.now)
        f1, t1 = self.c.facts(m1, i1)
        old = {"text_pl": "(22:04) " + ac.fallback_concrete(f1), "concrete": True,
               "generated_at": self.c.now.isoformat(), "analysis_version": ac.ANALYSIS_VERSION,
               "facts_sig": ac.facts_sig(f1), "source": "gemini"}
        self.assertIn("CNBC", old["text_pl"])

        m2 = self.c.market(age=0)
        i2 = u.apply_realtime_sources(m2, self.c.now)
        f2, t2 = self.c.facts(m2, i2)
        f2["trend"] = f1["trend"]
        f2["price"] = f1["price"]
        f2["move_now"] = f1["move_now"]
        changed, why = ac.material_change(old, f2, self.c.now)
        self.assertTrue(changed)
        self.assertEqual(why, "zmiana dostawcy ceny")
        new = u.reconcile_analysis_with_live(old, f2, t2, m2, self.c.now)
        self.assertIn("Yahoo Finance", new["text_pl"])
        self.assertNotIn("CNBC", new["text_pl"])
        self.assertEqual(new["facts_sig"]["price_provider"], "Yahoo Finance")

        legacy = dict(old, facts_sig={k:v for k,v in old["facts_sig"].items() if k != "price_provider"})
        issues = hc.analysis_issues(legacy, f2, m2, t2, None, self.c.now)
        self.assertIn("zmiana dostawcy ceny od poprzedniej analizy", issues)

        back = u.reconcile_analysis_with_live(new, f1, t1, m1, self.c.now)
        self.assertIn("CNBC", back["text_pl"])

    def test_news_mentioning_cnbc_does_not_count_as_price_source(self):
        a = {"text_pl": "(22:04) NQ=F: 27 800,0 (Yahoo Finance), nie XTB. Wiadomość: „CNBC podało nowe dane”.",
             "facts_sig": {}}
        self.assertFalse(ac.analysis_provider_changed(a, "Yahoo Finance"))


if __name__ == "__main__":
    unittest.main()
