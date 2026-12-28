import sys, unittest
from datetime import datetime
from zoneinfo import ZoneInfo
sys.path.insert(0, ".")
import update_radar as ur
import news_filter as nf

W = ZoneInfo("Europe/Warsaw")


def at(h, m, day=28):
    return datetime(2026, 12, day, h, m, tzinfo=W)


class SessionSourceTest(unittest.TestCase):
    def test_phases(self):
        self.assertEqual("pre", ur.us_session_phase(at(15, 25)))
        self.assertEqual("regular", ur.us_session_phase(at(15, 30)))
        self.assertEqual("regular", ur.us_session_phase(at(21, 59)))
        self.assertEqual("post", ur.us_session_phase(at(22, 0)))
        self.assertEqual("post", ur.us_session_phase(at(23, 15)))
        self.assertEqual("closed_day", ur.us_session_phase(at(15, 25, day=27)))

    def test_premarket_1525_uses_qqq_even_if_regular_time_is_previous_close(self):
        now = at(15, 25)
        ts = int(now.timestamp())
        qqq = {"time": ts - 18 * 3600, "last_bar_time": ts - 30, "last_bar_price": 676.2}
        ndx = {"time": ts - 17 * 3600, "last_bar_time": ts - 17 * 3600, "price": 28000.0}
        c = ur.choose_live_sources(qqq, ndx, now)
        self.assertEqual("QQQ", c["trend"])
        self.assertEqual("NQ=F", c["price"])

    def test_after_hours_uses_qqq_and_close_label(self):
        now = at(23, 12)
        ts = int(now.timestamp())
        qqq = {"time": ts - 72 * 60, "last_bar_time": ts - 60, "last_bar_price": 678.9}
        ndx = {"time": ts, "last_bar_time": ts - 72 * 60, "price": 27924.6}
        c = ur.choose_live_sources(qqq, ndx, now)
        self.assertEqual("QQQ", c["trend"])
        self.assertEqual("NDX_CLOSE", c["price"])

    def test_regular_session_uses_ndx(self):
        now = at(17, 0)
        ts = int(now.timestamp())
        qqq = {"time": ts - 5, "last_bar_time": ts - 5}
        ndx = {"time": ts - 5, "last_bar_time": ts - 5, "price": 27800.0}
        c = ur.choose_live_sources(qqq, ndx, now)
        self.assertEqual("^NDX", c["trend"])


class NewsRulesTest(unittest.TestCase):
    def test_geo_kept(self):
        for t in ["Cuba's foreign minister Rodriguez: Cuba severs diplomatic ties with US.",
                  "Cuba's Diaz-Canel: Cuba willing to establish constructive dialogue with US",
                  "Trump: There could be more US strikes against Cuba - NBC News."]:
            self.assertTrue(nf.classify(t)["keep"], t)
        self.assertEqual("WZROSTOWY", nf.classify("Cuba's Diaz-Canel: Cuba willing to establish constructive dialogue with US")["direction"])
        self.assertNotEqual(nf.story_key("Cuba severs diplomatic ties with US"), nf.story_key("US strikes Cuba"))

    def test_noise_dropped(self):
        for t in ["Fed bids for 3-month bills total $8.9 bln.",
                  "AMD CEO Lisa Su Sold $16 Million of Stock Earlier This Month. Shares Are Still Up 120% This Year",
                  "Space Sector's Brutal Second Half Erases Pre-IPO Gains, But Wall Street Sees Recovery Ahead For Rocket Lab"]:
            self.assertFalse(nf.classify(t)["keep"], t)

    def test_under_pressure_is_bearish(self):
        self.assertEqual("SPADKOWY", nf.classify("World stocks under pressure, dollar gains after US strike on Cuba")["direction"])

    def test_strike_translation(self):
        self.assertIn("ataki", ur.fix_military_strike_pl(
            "Chip-export curbs and strikes on Cuba are factors as U.S. stocks open lower",
            "Ograniczenia eksportu chipów i strajki w sprawie Kuby"))
        self.assertIn("atakami", ur.fix_military_strike_pl(
            "Trump: Some Congress leaders were contacted before strikes - NBC.",
            "Trump: Skontaktowano się z niektórymi przywódcami Kongresu przed strajkami – NBC."))
        self.assertFalse(ur.is_military_strike("Samsung workers strike in South Korea"))

    def test_translation_rules(self):
        self.assertIn("amerykańska ustawa", nf.fix_market_translation(
            "U.S. stock futures fall as Trump lets China AI chip bill become law",
            "Kontrakty terminowe na amerykańskie akcje spadają, gdy Trump pozwala, aby chińska ustawa o chipach AI stała się prawem"))
        self.assertIn("atakach USA na Kubę", nf.fix_market_translation(
            "U.S. stock futures fall as Cuba strikes", "Kontrakty spadają po atakach Kuby"))
        self.assertIn("podsumowanie rynków", nf.fix_market_translation(
            "Dollar Gains as US Hits Cuba: Markets Wrap", "Dolar zyskuje: zamknięcie rynków"))





class ExtraV111(unittest.TestCase):
    def test_listicle_and_gift_dropped(self):
        self.assertFalse(nf.classify("Nvidia And 3 US AI Data Center Stocks For Investors Watching Infrastructure Spending")["keep"])
        self.assertFalse(nf.classify("Nvidia CEO Huang gifts 933,000 shares on Dec 22 to his and his wife's foundation")["keep"])

    def test_falling_market_not_favorable(self):
        self.assertEqual(nf.correct_market_direction("U.S. stock futures fall as Trump lets China AI chip bill become law", "NEUTRALNY"), "SPADKOWY")
        self.assertEqual(nf.correct_market_direction("US dollar gains, equity futures fall as US hits cuba: Markets wrap", "NEUTRALNY"), "SPADKOWY")
        self.assertEqual(nf.correct_market_direction("Stocks Rise as Chips, Inflation Keep Rally Tenuous", "WZROSTOWY"), "WZROSTOWY")


if __name__ == "__main__":
    unittest.main()
