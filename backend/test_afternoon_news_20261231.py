import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import news_events
import news_cleanup_midday as cleanup
import news_filter
import shared_news_score


def item(original, translated="Wiadomość", direction="NEUTRALNY"):
    return {
        "id": "test", "title_original": original, "title_pl": translated,
        "summary_pl": "Istotna wiadomość rynkowa – warto obserwować reakcję US100.",
        "direction": direction, "sentiment_pl": cleanup.LABELS[direction],
        "impact": 2, "source": "FinancialJuice", "url": "https://example.com/news",
        "published_at": "2026-12-31T15:00+01:00",
    }


class AfternoonNewsTest(unittest.TestCase):
    def test_stock_translations(self):
        cases = [
            ("Oil prices surge on Iran worries, stocks struggle at year-end",
             "Ceny ropy rosną w odpowiedzi na obawy Iranu, a zapasy borykają się z trudnościami pod koniec roku",
             "Ceny ropy rosną w odpowiedzi na obawy w sprawie Iranu, a akcje mają trudności pod koniec roku"),
            ("Indian copper stocks surge after Trump announces import tariffs",
             "Indyjskie zapasy miedzi rosną po ogłoszeniu przez Trumpa ceł importowych",
             "Akcje indyjskich spółek miedziowych rosną po ogłoszeniu przez Trumpa ceł importowych"),
            ("Nvidia Leads Chip Stocks Lower",
             "Nvidia prowadzi do spadku zapasów chipów",
             "Nvidia prowadzi do spadku akcji producentów chipów"),
        ]
        for original, before, expected in cases:
            with self.subTest(original=original):
                n = item(original, before)
                news_events.correct(n)
                self.assertEqual(n["title_pl"], expected)
                self.assertEqual(news_filter.fix_market_translation(original, before), expected)
                self.assertEqual(cleanup.polish(original, expected), expected)

    def test_physical_inventory_unchanged(self):
        cases = [
            ("EIA: US distillate stocks hit 10-mth high", "EIA: Zapasy olejów opałowych w USA osiągnęły maksimum"),
            ("Secret RAND Study: US Missile Stocks Run Low", "Tajne badanie RAND: amerykańskie zapasy pocisków kurczą się"),
            ("Copper inventories in LME warehouses rise", "Zapasy miedzi rosną w magazynach LME"),
            ("Oil stocks rise as stocks struggle", "Zapasy rosną, a akcje mają trudności"),
        ]
        for original, translated in cases:
            with self.subTest(original=original):
                self.assertEqual(cleanup.fix_stock_translation(original, translated), translated)

    def test_directions(self):
        cases = [
            ("World Stocks Fall as New US tariffs Loom, AI Rebound Fizzles", "SPADKOWY"),
            ("Oil prices surge on Iran worries, stocks struggle at year-end", "SPADKOWY"),
            ("Canada futures flat on New Year’s Eve, caps 11.4% annual gain", "NEUTRALNY"),
        ]
        for title, expected in cases:
            with self.subTest(title=title):
                n = item(title, direction="WZROSTOWY" if expected == "NEUTRALNY" else "NEUTRALNY")
                news_events.correct(n)
                self.assertEqual(n["direction"], expected)
                self.assertEqual(n["sentiment_pl"], cleanup.LABELS[expected])
                self.assertEqual(shared_news_score.direction(title), expected)
                self.assertEqual(news_filter.classify(title)["direction"], expected)
        self.assertEqual(shared_news_score.direction("Wall Street rallies and tech stocks rise"), "WZROSTOWY")

    def test_foreign_recap_removed_and_important_news_kept(self):
        canada = item("Canada futures flat on New Year’s Eve, caps 11.4% annual gain")
        important = item("Canada futures flat as US tariffs hit Wall Street, caps annual gain")
        crash = item("Japan stocks plunge, worst year since 2008 as bank fails")
        self.assertTrue(news_events.is_noise(canada))
        self.assertFalse(news_events.is_noise(important))
        self.assertFalse(news_events.is_noise(crash))
        self.assertEqual(news_events.cleanup([copy.deepcopy(canada)]), [])

    def test_continued_claims_have_distinct_name(self):
        original = "US Continued Jobless Claims Actual 1.637M (Forecast 1.6545M, Previous 1.652M, Revised 1.638M)"
        parsed = news_filter.parse_macro_actual(original)
        self.assertEqual(parsed["label_pl"], "Osoby nadal pobierające zasiłek dla bezrobotnych (USA)")
        n = item(original, "Wnioski o zasiłek dla bezrobotnych (USA): 1,637 mln")
        n["macro_actual"] = parsed
        news_events.correct(n)
        self.assertEqual(n["title_pl"], "Osoby nadal pobierające zasiłek dla bezrobotnych (USA): 1,637 mln")
        initial = news_filter.parse_macro_actual("US Initial Jobless Claims Actual 188k (Forecast 190k, Previous 181k)")
        self.assertEqual(initial["label_pl"], "Wnioski o zasiłek dla bezrobotnych (USA)")

    def test_shared_rules(self):
        root = Path(__file__).resolve().parent.parent
        self.assertEqual(
            json.loads((root / "docs/news_scoring_rules.json").read_text()),
            json.loads((root / "android/app/src/main/resources/news_scoring_rules.json").read_text()))


if __name__ == "__main__":
    unittest.main()
