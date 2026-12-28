import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import update_radar as ur

class ScoringTest(unittest.TestCase):
    def test_healthcare_crash_article_is_evergreen(self):
        title = "If a Stock Market Crash Hits in 2027, These Healthcare Stocks Have History on Their Side"
        self.assertTrue(ur.is_evergreen(title))
        self.assertEqual(ur.driver_score({"title": title}), 0)

    def test_cuba_strike_is_driver(self):
        title = "Nasdaq futures extend loss to over 1%, Dow, S&P 500 futures fall as US strikes Cuba, chip export curbs"
        self.assertFalse(ur.is_evergreen(title))
        self.assertGreaterEqual(ur.driver_score({"title": title}), 2)

    def test_rule_classify_caps_evergreen(self):
        it = {"title": "If a Stock Market Crash Hits in 2027, These Healthcare Stocks Have History on Their Side", "desc": "", "source": "Google News", "relevance": 12, "age_h": 5}
        self.assertLessEqual(ur.rule_classify(it)["impact"], 2)

    def test_rule_classify_boosts_cuba(self):
        it = {"title": "Nasdaq 100 Futures Drop Nearly 1.5% After US Launches Military Strike on Cuba", "desc": "", "source": "Google News", "relevance": 6, "age_h": 1}
        self.assertGreaterEqual(ur.rule_classify(it)["impact"], 4)

if __name__ == "__main__":
    unittest.main()
