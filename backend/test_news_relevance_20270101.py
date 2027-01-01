import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import news_filter as nf
import news_quality_evening as q
import impact_scale as im
import shared_news_score as ss
import news_consistency


class NewsRelevanceJanuaryTests(unittest.TestCase):
    def item(self, title):
        return {"title_original": title, "title_pl": title, "source": "FinancialJuice",
                "impact": 4, "direction": "WZROSTOWY", "sentiment_pl": "KORZYSTNA", "summary_pl": ""}

    def test_minor_news_removed(self):
        for title in [
            "Ukraine breached ceasefire 4,007 times, Interfax cites Russian defense ministry:",
            "Russia violated truce 12 times overnight",
            "Russian army strictly observing ceasefire in Ukraine: Interfax cites Russian defence ministry",
            "Ceasefire continues to hold in Gaza",
            "Pakistan December CPI rises 10.0% y/y: Statistics bureau",
            "Turkey inflation rises to 30%",
            "Pakistan CPI y/y Actual 10.0% (Forecast 9.0%, Previous 8.5%)",
            "Egypt's annual inflation falls to 12%",
            "Inflation in Nigeria falls to 15%",
            "SPX: S&P 500 Ends 2026 With 6% Gain as US Equities Deliver Weakest Year Since 2022",
            "Thursday, December 31, 2026: Nvidia Stock Falls 27% in 2026 as Megaspeed Probe Lingers",
            "NVIDIA shares fall 28% in one year; Wall Street bets on a rebound",
            "3 U.S. Manufacturing Stocks With Pricing Power as Copper Tariffs Raise Costs",
        ]:
            with self.subTest(title=title):
                self.assertTrue(q.noise_reason(title))
                self.assertFalse(nf.classify(title)["keep"])
                self.assertEqual(1, im.base_score(self.item(title))[0])

    def test_broken_truce_is_unfavorable(self):
        for title in [
            "Israel and Iran ceasefire collapses",
            "Russia violates ceasefire in Ukraine",
            "Gaza truce broken after new attacks",
            "Ukraina naruszyła zawieszenie broni",
            "US launches military strikes on Iran after ceasefire collapses",
        ]:
            with self.subTest(title=title):
                self.assertEqual("SPADKOWY", ss.direction(title))
                n = self.item(title)
                news_consistency.reconcile(n)
                self.assertEqual("NIEKORZYSTNA", n["sentiment_pl"])

    def test_significant_events_remain(self):
        for title in [
            "US and Iran sign ceasefire agreement",
            "Russia and Ukraine agree ceasefire",
            "Iran ceasefire collapses",
            "Fed cuts interest rates by 50 basis points in emergency decision",
            "US CPI rises 0.6% in December, hotter than expected",
            "US December CPI hotter than expected",
            "Trump announces 25% tariffs on Mexico effective immediately",
            "Nvidia beats estimates and raises guidance as data center sales surge",
            "Nvidia shares fall 8% today after export restrictions",
            "China inflation weighs on US stocks as Nasdaq falls 2%",
        ]:
            with self.subTest(title=title):
                self.assertFalse(q.noise_reason(title))

    def test_new_peace_agreement_still_favorable(self):
        for title in [
            "US and Iran sign ceasefire agreement",
            "Russia and Ukraine agree ceasefire",
        ]:
            with self.subTest(title=title):
                self.assertEqual("WZROSTOWY", ss.direction(title))
        self.assertNotEqual("SPADKOWY", ss.direction("No ceasefire violations reported in Gaza"))
        self.assertNotEqual("SPADKOWY", ss.direction("Israel and Hamas sign new ceasefire after previous truce collapsed"))
        self.assertEqual(5, im.base_score(self.item("US launches military strikes on Iran after ceasefire collapses"))[0])

    def test_existing_neutral_items_corrected(self):
        for title in [
            "Russian army strictly observing ceasefire in Ukraine: Interfax cites Russian defence ministry",
            "Pakistan December CPI rises 10.0% y/y: Statistics bureau",
            "US Job Growth Expected to Rebound as Wage Cooling Reinforces Fed’s Inflation Fight",
        ]:
            with self.subTest(title=title):
                n = self.item(title)
                news_consistency.reconcile(n)
                self.assertEqual("NEUTRALNA", n["sentiment_pl"])


if __name__ == "__main__":
    unittest.main()
