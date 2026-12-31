import unittest
import news_filter
import news_events
import news_shipping
import impact_scale
import shared_news_score
import analysis_concrete

CURRENT = "Iran Army: 7 tankers caught fire after hitting naval mines in the Strait of Hormuz since 23:30 on Wednesday - State media"

class ShippingNewsTest(unittest.TestCase):
    def item(self, title, id="1", source="FinancialJuice", at="2026-12-31T07:20+01:00"):
        return {"id": id, "title_original": title, "title_pl": "Informacja o żegludze",
                "summary_pl": "", "source": source, "published_at": at,
                "impact": 3, "direction": "NEUTRALNY", "sentiment_pl": "NEUTRALNA"}

    def test_incidents_are_kept_and_unfavorable(self):
        for t in [
            CURRENT,
            "Iran says seven tankers caught fire after hitting naval mines in Strait of Hormuz - FXStreet",
            "Iran claims that seven oil tankers hit naval mines in the Strait of Hormuz - investingLive",
            "Houthis attack commercial ship in Red Sea",
            "Oil tanker attacked near Fujairah",
            "Iran closes Strait of Hormuz",
        ]:
            with self.subTest(t=t):
                self.assertTrue(news_shipping.incident(t))
                c = news_filter.classify(t)
                self.assertTrue(c["keep"])
                self.assertEqual(c["direction"], "SPADKOWY")
                self.assertEqual(shared_news_score.direction(t), "SPADKOWY")
                n = news_events.cleanup([self.item(t)])[0]
                self.assertEqual(n["sentiment_pl"], "NIEKORZYSTNA")
                self.assertIn("niekorzystne dla US100", n["summary_pl"])

    def test_non_incidents_are_not_added(self):
        for t in [
            "U.S. Central Command: destroyed iranian sea drone suspected of planting mines in Strait of Hormuz",
            "Iran denies tankers caught fire in Strait of Hormuz",
            "Could tankers be attacked in Strait of Hormuz?",
            "Iran threatens to close Strait of Hormuz",
            "Shipping resumes in Red Sea after attacks",
            "Tanker crosses Strait of Hormuz safely",
            "Truck catches fire on highway in Germany",
        ]:
            with self.subTest(t=t):
                self.assertEqual(news_shipping.incident(t), "")
                self.assertNotEqual(shared_news_score.direction_override(t), "SPADKOWY")

    def test_duplicates_and_analysis_priority(self):
        a = self.item(CURRENT)
        b = self.item("Iran says seven tankers caught fire after hitting naval mines in Strait of Hormuz - FXStreet",
                      id="2", source="Google News / FXStreet", at="2026-12-31T08:07+01:00")
        out = news_events.cleanup([a, b])
        self.assertEqual([n["id"] for n in out], ["1"])
        out[0]["impact"] = 3
        self.assertEqual(analysis_concrete._headline_bucket(out[0]), 2)
        self.assertEqual(impact_scale.score_item(out[0])["wplyw"], 4)

    def test_decline_after_earlier_jump_is_neutral(self):
        t = "Anthropic Fell 4.2% on Its First Day in the Nasdaq-100 After a 13% Jump"
        self.assertEqual(shared_news_score.direction(t), "NEUTRALNY")
        n = self.item(t)
        n.update(direction="WZROSTOWY", sentiment_pl="KORZYSTNA")
        n = news_events.cleanup([n])[0]
        self.assertEqual(n["direction"], "NEUTRALNY")
        self.assertEqual(n["sentiment_pl"], "NEUTRALNA")

if __name__ == "__main__":
    unittest.main()
