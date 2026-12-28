import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import news_filter as nf


class NewsFilterTest(unittest.TestCase):
    def test_drops_pfizer_and_questions(self):
        for t in [
            "Pfizer Fell 5% Over 3 Months: This Wall Street Pro Expects 27% Gains Moving Forward",
            "Should You Buy Every Stock That Joins the Nasdaq 100?",
            "5 Stock Picks Last Week From Wall Street's Most Accurate Analysts",
            "These Are The Top S&P 500 Picks For 2027, Analysts Say",
        ]:
            c = nf.classify(t)
            self.assertFalse(c["keep"], t)

    def test_drops_foreign_local_markets(self):
        for t in [
            "Local stocks plunge 2.4% on US tariffs",
            "Mideast Stocks: Most Gulf markets fall as tanker attacks, Saudi-Houthi hostilities and Iran risks weigh",
            "Asian Stocks Fall as U.S. Chip-Export Curbs Loom",
            "Hong Kong stocks deepen losses as US strike on Cuba compounds AI chip-curb jitters",
        ]:
            self.assertFalse(nf.classify(t)["keep"], t)

    def test_keeps_market_moving_news(self):
        for t in [
            "Nasdaq 100 Futures Drop Nearly 1.5% After US Launches Military Strike on Cuba",
            "Chips Crash Pre-Market: Nvidia, AMD, Micron Slide Up To 5% As Trump Lets China Chip Curbs Become Law",
            "Nvidia shares fall 3% premarket after Singapore charges former customer Megaspeed",
            "The Federal Reserve is the 'most dangerous enemy' of the U.S., Trump says, calling for lower rates",
            "Trump says U.S. launched a 'precision strike' against Cuba",
        ]:
            c = nf.classify(t)
            self.assertTrue(c["keep"], t)
            self.assertGreaterEqual(c["impact"], 3, t)

    def test_five_reserved_for_major_events(self):
        cuba = nf.classify("Nasdaq 100 Futures Drop Nearly 1.5% After US Launches Military Strike on Cuba")
        self.assertLess(cuba["impact"], 5)
        fed = nf.classify("Fed cuts rates by 50 basis points in emergency meeting")
        self.assertEqual(fed["impact"], 5)
        crash = nf.classify("Nasdaq 100 futures plunge 2.6% as selling accelerates")
        self.assertEqual(crash["impact"], 5)

    def test_single_company_outside_megacaps_dropped(self):
        self.assertFalse(nf.classify("Anthropic Shares Fall 4.2% in First Nasdaq-100 Session After Steeper Midday Drop")["keep"])
        self.assertFalse(nf.classify("Motorola Solutions surges 51% in 2026, tops 52-week high")["keep"])

    def test_sentiment_follows_equity_move(self):
        c = nf.classify("Dollar Gains, Equity Futures Fall as US Hits Cuba: Markets Wrap")
        self.assertTrue(c["keep"])
        self.assertEqual(c["direction"], "SPADKOWY")

    def test_translation_fixes(self):
        self.assertIn("zarzuty", nf.fix_market_translation(
            "Singapore prosecutors charge Megaspeed in case linked to Nvidia chips",
            "Singapurska prokuratura pobiera opłatę od Megaspeed w związku z chipami Nvidii"))
        self.assertNotIn("opłat", nf.fix_market_translation(
            "Singapore prosecutors charge Megaspeed in case linked to Nvidia chips",
            "Singapurska prokuratura pobiera opłatę od Megaspeed w związku z chipami Nvidii"))
        fixed = nf.fix_market_translation(
            "Nvidia shares fall 3% premarket after Singapore charges former customer Megaspeed",
            "Akcje Nvidii spadają o 3% przed wprowadzeniem na rynek")
        self.assertIn("przed sesją", fixed)
        fee = nf.fix_market_translation("Bank raises fees for customers", "Bank podnosi opłaty dla klientów")
        self.assertIn("opłaty", fee)

    def test_story_collapse(self):
        news = [
            {"t": "Singapore charges Megaspeed over Nvidia chips", "i": 3},
            {"t": "Megaspeed charged in Singapore: Nvidia chips, export controls and US probe", "i": 3},
            {"t": "Nasdaq 100 Futures Drop Nearly 1.5% After US Launches Military Strike on Cuba", "i": 4},
        ]
        out = nf.collapse_stories(news, lambda n: n["t"], lambda n: n["i"])
        self.assertEqual(len(out), 2)

    def test_v19_deescalation_and_press_conference(self):
        peace = nf.classify("TRUMP: CUBANS TOLD RUBIO THEY WANT PEACE")
        self.assertTrue(peace["keep"])
        self.assertEqual(peace["impact"], 4)
        self.assertEqual(peace["direction"], "WZROSTOWY")
        wire = nf.classify("FinancialJuice: Trump: Cubans told Rubio they want peace - Fox News.")
        self.assertTrue(wire["keep"])
        self.assertEqual(wire["direction"], "WZROSTOWY")
        press = nf.classify("Trump: Press conference at Mar-A-Lago, on Cuba, at 09:30 ET")
        self.assertTrue(press["keep"])
        self.assertIn(press["impact"], (3, 4))
        self.assertEqual(press["direction"], "NEUTRALNY")
        pause = nf.classify("Trump announces tariff pause on China for 90 days")
        self.assertTrue(pause["keep"])
        self.assertEqual(pause["direction"], "WZROSTOWY")

    def test_v19_us_macro_prints_pass_and_foreign_noise_dropped(self):
        for t in [
            "US CPI MoM Actual 0.3% (Forecast 0.2%, Previous 0.2%)",
            "US Core PCE Price Index MoM Actual 0.2% (Forecast 0.2%, Previous 0.3%)",
            "US Nonfarm Payrolls Actual 180K (Forecast 150K, Previous 120K)",
            "US GDP QoQ Final Actual 2.8% (Forecast 2.8%, Previous 2.8%)",
            "US Retail Sales MoM Actual 0.5% (Forecast 0.3%, Previous 0.1%)",
            "US Initial Jobless Claims Actual 220K (Forecast 215K, Previous 218K)",
            "US ISM Manufacturing PMI Actual 49.1 (Forecast 48.5, Previous 48.2)",
            "Powell says inflation remains elevated",
        ]:
            c = nf.classify(t)
            self.assertTrue(c["keep"], t)
            self.assertGreaterEqual(c["impact"], 3, t)
        for t in [
            "Germany CPI MoM Actual 0.2% (Forecast 0.1%, Previous 0.3%)",
            "UK Retail Sales MoM Actual -0.3% (Forecast 0.2%, Previous 0.5%)",
            "Japan November retail sales rise 2.2% year/year: govt (Poll: +2.4%)",
            "Eurozone flash PMI Actual 49.5",
            "US Treasury sells 10-year notes at auction, high yield 4.2%",
            "SNB Interest Rate Probabilities",
            "Fed Interest Rate Probabilties",
            "30-Day Correlation Matrix",
            "US Retail Inventories Ex-Auto Adv. Actual -0.3% (Forecast -, Previous 0.6%)",
            "Pfizer Fell 5% Over 3 Months: This Wall Street Pro Expects 27% Gains Moving Forward",
        ]:
            self.assertFalse(nf.classify(t)["keep"], t)

    def test_v19_wire_prefix_and_translation(self):
        self.assertEqual(nf.strip_wire_prefix("FinancialJuice: Trump: Cubans told Rubio they want peace"), "Trump: Cubans told Rubio they want peace")
        fixed = nf.fix_market_translation(
            "Trump: Press conference at Mar-A-Lago, on Cuba, at 09:30 ET",
            "Trump: Konferencja prasowa w Mar-A-Lago na Kubie o godz. 09:30 ET")
        self.assertIn("w sprawie Kuby", fixed)
        self.assertNotIn("na Kubie", fixed)


if __name__ == "__main__":
    unittest.main()
