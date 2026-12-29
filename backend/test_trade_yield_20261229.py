import unittest
import news_filter as nf

class TradeAndYieldDirectionTests(unittest.TestCase):
    def test_negative_pressure(self):
        for title in (
            "Tougher U.S. chip curbs put Washington and Beijing’s trade truce to test",
            "Treasury yields rise as investors await Fed Minutes",
            "US markets today: USA Rare Earth, MP Materials and other rare earth stocks jump after escalation in US-China trade war",
        ):
            with self.subTest(title=title):
                c = nf.classify(title)
                if c["keep"]:
                    self.assertEqual(c["direction"], "SPADKOWY")
                self.assertEqual(nf.correct_market_direction(title, "WZROSTOWY"), "SPADKOWY")

    def test_broad_market_movement(self):
        self.assertEqual(nf.correct_market_direction("US stocks rally as Treasury yields rise", "NEUTRALNY"), "WZROSTOWY")
        self.assertEqual(nf.correct_market_direction("Nasdaq falls as Treasury yields rise", "WZROSTOWY"), "SPADKOWY")

    def test_unrelated_headlines_unchanged(self):
        for title in (
            "US, China agree trade truce",
            "Treasury yields fall as investors await Fed Minutes",
            "US eases chip curbs on China",
            "CXMT shares rise after U.S. removes it from Chinese military blacklist",
            "Japanese bond yields rise",
        ):
            with self.subTest(title=title):
                self.assertFalse(nf.trade_and_yield_pressure(title))

if __name__ == "__main__":
    unittest.main()
