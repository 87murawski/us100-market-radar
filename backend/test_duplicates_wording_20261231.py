import unittest
import news_events
import snapshot_consistency


class DuplicateWordingTests(unittest.TestCase):
    def test_anthropic_debut_duplicates_collapse(self):
        items = [
            {"id": "a", "title_original": "Anthropic Fell 4.2% on Its First Day in the Nasdaq-100 After a 13% Jump",
             "title_pl": "Anthropic spadł o 4,2% pierwszego dnia notowania w indeksie Nasdaq-100 po wzroście o 13%",
             "published_at": "2026-12-31T08:03+01:00", "impact": 1, "direction": "NEUTRALNY"},
            {"id": "b", "title_original": "Anthropic Jumped 13% Before Joining the Nasdaq-100, Then Fell 4.2% on Day One",
             "title_pl": "Akcje Anthropic wzrosły o 13% przed dołączeniem do indeksu Nasdaq-100, a następnie spadły o 4,2% pierwszego dnia",
             "published_at": "2026-12-31T07:50+01:00", "impact": 1, "direction": "NEUTRALNY"},
            {"id": "c", "title_original": "Hackers unsuccessfully tried to compromise Anthropic",
             "title_pl": "Hakerzy próbowali skompromitować Anthropic",
             "published_at": "2026-12-30T19:32+01:00", "impact": 2, "direction": "NEUTRALNY"},
        ]
        out = news_events.cleanup(items)
        ids = [n["id"] for n in out]
        self.assertEqual(ids, ["b", "c"])
        self.assertIn("Anthropic Fell 4.2% on Its First Day in the Nasdaq-100 After a 13% Jump", news_events.SUPPRESSED)

    def test_known_translation_fixes(self):
        copper = {"title_original": "Trump imposes 15% tariff on refined copper imports from January 1",
                  "title_pl": "USA nakłada 15% cło na import rafinowanej miedzi od 1 stycznia"}
        news_events.correct_wording(copper)
        self.assertTrue(copper["title_pl"].startswith("Trump nakłada"))
        coalition = {"title_original": "Saudi-led coalition: intercepted ballistic missile launched by Yemen's Houthis toward Riyadh",
                     "title_pl": "Koalica pod wodzą Saudyjczyków: Przechwycono pocisk balistyczny wystrzelony w stronę Rijadu"}
        news_events.correct_wording(coalition)
        self.assertTrue(coalition["title_pl"].startswith("Koalicja "))

    def test_analysis_signed_drop_and_repeated_source(self):
        text = ("(08:43) NQ=F: 27 701,0 (-0,34% dziś), CNBC, notowanie z 08:42, sprzed 1 min, nie XTB. "
                "W ostatnich 60 minutach od 07:42 cena zeszła o -33 pkt (-0,12%), a w 30 minutach od 08:12 "
                "spadła o 18 pkt do 27 701,0 (NQ=F, CNBC, notowanie z 08:42, sprzed 1 min, nie XTB).")
        out = snapshot_consistency.polish_analysis_text(text)
        self.assertIn("zeszła o 33 pkt (-0,12%)", out)
        self.assertNotIn("zeszła o -33", out)
        self.assertEqual(out.count("nie XTB"), 1)
        self.assertIn("do 27 701,0.", out)


if __name__ == "__main__":
    unittest.main()
