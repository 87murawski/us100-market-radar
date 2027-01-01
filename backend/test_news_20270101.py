import copy
import unittest

import news_events
import news_filter
import news_quality_evening as q
import shared_news_score
import summary_consistency


CASES = [
    ("Trump: likely to strike a deal with Canada", "WZROSTOWY"),
    ("US and China strike a trade deal", "WZROSTOWY"),
    ("US and Iran struck an agreement", "WZROSTOWY"),
    ("Trump unlikely to strike a deal with Canada", "SPADKOWY"),
    ("US launches strikes on Iran", "SPADKOWY"),
    ("Trump to impose 35% tariff on Canadian auto imports", "SPADKOWY"),
    ("US crude futures rise 3% today", "SPADKOWY"),
    ("Brent crude futures rise 2% overnight", "SPADKOWY"),
    ("Kontrakty terminowe na ropę naftową w USA rosną o 3%", "SPADKOWY"),
    ("Oil futures rise about 41% in 2026, the most since 2021", "NEUTRALNY"),
    ("US crude futures fall 2%", "WZROSTOWY"),
    ("White House: For Canadian passenger vehicles and core automobile parts that qualify for preferential treatment under USMCA, tariff will only apply to value of non-US content", "NEUTRALNY"),
    ("White House posts revised proclamation removing reference to 35% tariffs on Canadian passenger vehicles and core auto parts", "NEUTRALNY"),
    ("Stocks rally as Nvidia beats estimates", "WZROSTOWY"),
]


class NewsJanuary2027Test(unittest.TestCase):
    def item(self, title):
        return {
            "id": str(abs(hash(title))),
            "title_original": title,
            "title_pl": "Polska wiadomość rynkowa",
            "summary_pl": "Wiadomość rynkowa (CNBC) dotycząca nastrojów.",
            "source": "CNBC",
            "published_at": "2027-01-01T06:00:00+01:00",
            "impact": 3,
            "direction": "SPADKOWY",
            "sentiment_pl": "NIEKORZYSTNA",
        }

    def test_shared_directions(self):
        for title, expected in CASES:
            with self.subTest(title=title):
                self.assertEqual(shared_news_score.direction(title), expected)

    def test_published_labels_and_summaries(self):
        for title, expected in CASES:
            with self.subTest(title=title):
                n = self.item(title)
                news_events.correct(n)
                q.correct(n)
                summary_consistency.normalize(n)
                self.assertEqual(n["direction"], expected, n)
                self.assertEqual(n["sentiment_pl"], q.LABELS[expected], n)
                self.assertFalse(summary_consistency.conflict(n), n)

    def test_filters_commentary(self):
        for title in [
            "Nvidia (NVDA) Registers a Bigger Fall Than the Market: Important Facts to Note",
            "Precious metals rally on final trading day of 2026 as copper tariffs and geopolitical tensions roil markets – Kitco PM Report",
            "US crude futures rise about 41% in 2026, the most since 2021",
            "S&P 500 Snapshot: Index Posts 6.1% Annual Gain",
            "US natural gas futures fall around 27% in 2026, its worst year since 2023",
        ]:
            with self.subTest(title=title):
                self.assertTrue(q.noise_reason(title))
                self.assertEqual(news_events.cleanup([self.item(title)]), [])

    def test_keeps_breaking_events(self):
        for title in [
            "Copper Surges as Trump Imposes New Import Tariffs",
            "Oil prices up 6% after report that US is weighing new Iran strikes",
            "Trump: likely to strike a deal with Canada",
            "Nasdaq falls 2% as tech stocks slide",
        ]:
            with self.subTest(title=title):
                self.assertFalse(q.noise_reason(title))

    def test_translation(self):
        self.assertEqual(
            q.polish("Factbox-Airlines suspend flights to Cuba following US military strikes",
                     "Linie lotnicze zawieszają loty na Kubę po amerykańskich uderzeniach militarne"),
            "Linie lotnicze zawieszają loty na Kubę po amerykańskich uderzeniach militarnych",
        )
