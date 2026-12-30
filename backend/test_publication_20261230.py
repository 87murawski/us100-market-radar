import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as ur
import news_filter as nf
import test_push_quality_20261230 as base

REAL_TRANSLATE = ur.translate_to_polish
DOW = "Dow's 368-Point Fall Led By Losses For Shares Of NVIDIA Corp., Nike"
DOW_PL = "Spadek Dow Jones o 368 punktów spowodowany stratami akcji NVIDIA Corp. i Nike"
TRUMP = "Trump Shares Misleading ‘Cuba Rally’ Markets Chart Following Havana Strikes"


class PublicationTests(base.PushQualityTests):
    # Korzystamy z izolowanego środowiska testów potoku.
    def prepare(self):
        self.real_translation = True
        self.real_translate = REAL_TRANSLATE
        self.save("seen_ids.json", {"initialized": True, "seen": {}, "notified": {}})
        for p in (
            mock.patch.object(ur, "_TRANSLATE_CACHE", {}),
            mock.patch.object(ur, "_TRANSLATE_STATE", {"google_fails": 0, "mm_fails": 0}),
            mock.patch.object(ur.time, "sleep", return_value=None),
        ):
            self.stack.enter_context(p)

    def test_fallback_chain_and_sorted_publication(self):
        self.prepare()
        items = [
            base.item("Trump announces new tariffs on European cars", age=30, source="CNBC"),
            base.item(DOW, age=2, source="CNBC"),
            base.item("Apple agrees to acquire cybersecurity company for billions", age=10, source="CNBC"),
        ]
        translations = {
            items[0]["title_original"]: "Trump ogłasza nowe cła na europejskie samochody",
            items[2]["title_original"]: "Apple przejmie firmę zajmującą się cyberbezpieczeństwem",
        }
        google = lambda t: None if t == DOW else translations.get(t)
        with mock.patch.object(ur, "_translate_google", side_effect=google) as g, \
             mock.patch.object(ur, "_translate_mymemory", return_value=DOW_PL) as m:
            radar = self.run_pipeline(items)
        by_title = {n["title_original"]: n for n in radar["news"]}
        self.assertEqual(DOW_PL, by_title[DOW]["title_pl"])
        self.assertTrue(g.called)
        m.assert_called_with(DOW)
        times = [n["published_at"] for n in radar["news"]]
        self.assertEqual(sorted(times, reverse=True), times)
        self.assertEqual(DOW, radar["news"][0]["title_original"])
        history = json.loads((self.docs / "history.json").read_text())
        self.assertFalse(any(ur.title_needs_translation(n) for n in history["items"]))

    def test_untranslated_items_are_not_published_or_pushed(self):
        self.prepare()
        n = base.item(base.FRESH, age=2, source="CNBC")
        with mock.patch.object(ur, "_translate_google", return_value=base.FRESH), \
             mock.patch.object(ur, "_translate_mymemory", return_value=None) as m:
            radar = self.run_pipeline([n])
        self.assertTrue(m.called)
        self.assertNotIn(base.FRESH, [x["title_original"] for x in radar["news"]])
        self.assertFalse(any(ur.title_needs_translation(x) for x in radar["news"]))
        self.assertEqual([], radar["meta"]["push_sent"])
        self.net.assert_not_called()
        history = json.loads((self.docs / "history.json").read_text())
        self.assertNotIn(base.FRESH, [x["title_original"] for x in history["items"]])

    def test_reuses_history_translation_even_for_gemini_item(self):
        self.prepare()
        n = base.item(DOW, age=2, source="CNBC")
        saved = dict(n, title_pl=DOW_PL, translated_by="gemini")
        gemini = dict(n, ai="gemini")
        with mock.patch.object(ur, "translate_to_polish") as tr:
            out = ur.ensure_published_polish([gemini], [saved])
        tr.assert_not_called()
        self.assertEqual(DOW_PL, out[0]["title_pl"])

    def test_sort_uses_publication_time_across_timezones(self):
        a = {"id": "a", "published_at": "2026-12-30T18:00+01:00", "impact": 5}
        b = {"id": "b", "published_at": "2026-12-30T17:30+00:00", "impact": 3}
        c = {"id": "c", "impact": 5}
        self.assertEqual(["b", "a", "c"], [n["id"] for n in ur.sort_news_newest([c, a, b])])

    def test_ambiguous_political_news_is_neutral(self):
        self.prepare()
        for title in (
            TRUMP,
            "Kremlin: Russia's aim is not a short-term ceasefire, but a comprehensive settlement.",
            "Cuba's Diaz-Canel: Cuba willing to establish constructive dialogue with US",
        ):
            with self.subTest(title=title):
                self.assertEqual("NEUTRALNY", nf.classify(title)["direction"])
                self.assertEqual("NEUTRALNY", nf.correct_market_direction(title, "WZROSTOWY"))
        self.assertEqual("SPADKOWY", nf.classify("Nasdaq 100 Futures Drop Nearly 1.5% After US Launches Military Strike on Cuba")["direction"])
        self.assertEqual("WZROSTOWY", nf.classify("US and Iran sign ceasefire agreement")["direction"])

        n = base.item(TRUMP, age=30, source="CNBC")
        n["direction"] = "WZROSTOWY"
        self.save("history.json", {"items": [ur._history_record(n)]})
        n["translated_by"] = "mt"
        n["title_pl"] = "Trump udostępnia wykres po atakach w Hawanie"
        self.save("radar.json", {"news": [{k: v for k, v in n.items() if not k.startswith("_")}]})
        radar = self.run_pipeline([dict(n, _published=ur._push_dt(n["published_at"]))])
        found = [x for x in radar["news"] if x["title_original"] == TRUMP]
        self.assertEqual(1, len(found))
        self.assertEqual("NEUTRALNY", found[0]["direction"])
        self.assertEqual("NEUTRALNA", found[0]["sentiment_pl"])
        history = json.loads((self.docs / "history.json").read_text())
        old = [x for x in history["items"] if x["title_original"] == TRUMP]
        self.assertEqual("NEUTRALNY", old[0]["direction"])


# Nie uruchamiaj ponownie odziedziczonych testów z innego modułu.
for _name in list(vars(base.PushQualityTests)):
    if _name.startswith("test_"):
        setattr(PublicationTests, _name, None)


if __name__ == "__main__":
    unittest.main()
