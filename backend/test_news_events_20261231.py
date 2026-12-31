import copy
import json
import unittest
from pathlib import Path

import news_events


def item(title, direction="NEUTRALNY", impact=3, source="FinancialJuice", published="2026-12-31T05:00+01:00"):
    return {
        "id": title,
        "title_original": title,
        "title_pl": title,
        "summary_pl": "",
        "direction": direction,
        "sentiment_pl": news_events.SENTIMENT[direction],
        "impact": impact,
        "wplyw": impact,
        "source": source,
        "published_at": published,
    }


class NewsEventsTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((Path(__file__).parent / "testdata_news_20261231.json").read_text())

    def test_december_31_feed(self):
        out = news_events.cleanup(copy.deepcopy(self.data["news"]))
        titles = [n["title_original"] for n in out]
        copper = [n for n in out if "copper" in n["title_original"].lower()]
        self.assertEqual(len(copper), 1)
        self.assertEqual(copper[0]["title_original"], "U.S. to impose 15% tariff on refined copper imports; prices spike")
        self.assertEqual(copper[0]["sentiment_pl"], "NIEKORZYSTNA")
        for word in ("Haiti", "Canadian", "ETF Movement Alert", "2028"):
            self.assertFalse(any(word in t for t in titles), word)
        self.assertIn("Trump Is Considering New Strikes on Iran", titles)
        appeal = next(n for n in out if "airlines urge" in n["title_original"])
        self.assertEqual(appeal["sentiment_pl"], "NEUTRALNA")
        self.assertEqual(appeal["impact"], 2)
        self.assertEqual(news_events.cleanup(copy.deepcopy(out)), out)

    def test_direction_is_relative_to_us100(self):
        cases = [
            ("Chinese copper stocks surge as U.S. tariff decision lifts metal prices", "SPADKOWY"),
            ("Trump imposes new 25% tariffs on Chinese goods", "SPADKOWY"),
            ("Trump suspends tariffs on China", "WZROSTOWY"),
            ("US will not impose tariffs on semiconductors", "WZROSTOWY"),
            ("Nasdaq falls after Trump suspends tariffs", "SPADKOWY"),
            ("Wall Street rises as Trump imposes tariffs", "WZROSTOWY"),
        ]
        for t, expected in cases:
            initial = expected if t.startswith(("Nasdaq", "Wall Street")) else "NEUTRALNY"
            with self.subTest(t=t):
                self.assertEqual(news_events.correct(item(t, initial))["direction"], expected)

    def test_keeps_distinct_and_major_events(self):
        items = [
            item("Trump imposes 50% tariffs on copper"),
            item("Trump suspends tariffs on copper"),
            item("Trump imposes new tariffs on China", impact=5),
            item("Trump imposes new tariffs on Mexico", impact=5),
            item("Trump imposes new tariffs on China", impact=5, published="2027-01-02T06:00+01:00"),
            item("Trump launches strikes on Iran", "SPADKOWY", 5),
            item("Fed cuts interest rates by 50 basis points", "WZROSTOWY", 5),
        ]
        reminder = item("Tariff reminder", impact=3)
        reminder.update(id="cal_rem_1", synthetic=True)
        items.append(reminder)
        out = news_events.cleanup(copy.deepcopy(items))
        self.assertEqual(len(out), len(items))
        self.assertEqual(out[2]["impact"], 5)

    def test_narrow_tariff_impact_is_capped(self):
        n = news_events.correct(item("Trump imposes 15% tariff on copper", "SPADKOWY", 5))
        self.assertLessEqual(n["impact"], 3)


if __name__ == "__main__":
    unittest.main()
