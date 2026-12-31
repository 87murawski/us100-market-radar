import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import snapshot_consistency as sc
import summary_consistency as s
import update_radar as ur

ROOT = Path(__file__).resolve().parent.parent


def news(direction, summary, title="Company reports quarterly developments", nid="n1"):
    return {
        "id": nid, "direction": direction, "sentiment_pl": s.LABELS[direction],
        "summary_pl": summary, "title_original": title,
        "title_pl": "Spółka informuje o wydarzeniach w bieżącym kwartale",
        "published_at": "2026-12-31T01:29+01:00", "source": "CNBC", "impact": 3,
    }


class SummaryConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.radar = json.loads((ROOT / "docs" / "radar.json").read_text())

    def test_reported_regional_items_remain_neutral(self):
        cases = [
            ("Saudi-led coalition: intercepted ballistic missile launched by Yemen's Houthis toward Riyadh",
             "Eskalacja konfliktu na Bliskim Wschodzie podnosi geopolityczną awersję do ryzyka i uderza w kontrakty na US100."),
            ("Yemen's Houthis demand evacuation of commercial tower in Riyadh: military spokesperson says it is a military target",
             "Napięcia geopolityczne w regionie obniżają apetyt na ryzykowne aktywa."),
        ]
        for title, summary in cases:
            with self.subTest(title=title):
                n = news("NEUTRALNY", summary, title)
                self.assertEqual({"SPADKOWY"}, s.assertions(summary))
                self.assertTrue(s.normalize(n))
                self.assertEqual("NEUTRALNY", n["direction"])
                self.assertEqual("NEUTRALNA", n["sentiment_pl"])
                self.assertIn("nie ma bezpośredniego wpływu na US100", n["summary_pl"])
                self.assertFalse(s.conflict(n))
                self.assertFalse(s.normalize(n))

    def test_all_direction_combinations(self):
        summaries = {
            "WZROSTOWY": "To korzystna wiadomość dla US100.",
            "SPADKOWY": "To niekorzystna wiadomość dla US100.",
            "NEUTRALNY": "Wiadomość nie wskazuje obecnie jednoznacznego kierunku dla US100.",
        }
        for d in summaries:
            for effect, summary in summaries.items():
                with self.subTest(direction=d, effect=effect):
                    n = news(d, summary)
                    expected = effect != "NEUTRALNY" and effect != d
                    self.assertEqual(expected, s.conflict(n))
                    s.normalize(n)
                    self.assertEqual(d, n["direction"])
                    self.assertFalse(s.conflict(n))

    def test_negation_and_contrasting_claims(self):
        neutral = [
            "Ta wiadomość nie jest niekorzystna dla US100.",
            "Ta wiadomość nie jest korzystna ani jednoznaczna dla US100.",
            "Wiadomość nie wpływa negatywnie na US100.",
            "Doniesienie zwiększyło niepewność wokół korzystania z modeli AI.",
            "Pobrane bezpośrednio na telefon · ocena wg reguł US100.",
        ]
        for text in neutral:
            self.assertFalse(s.conflict(news("NEUTRALNY", text)), text)
        for text in [
            "To nie jest korzystne, ale może być niekorzystne dla US100.",
            "Deeskalacja może poprawić nastroje na szerokim rynku.",
            "Mocny dolar może negatywnie wpłynąć na wyniki spółek.",
            "Sektor wspiera wzrosty, ale nowe cła wywierają presję spadkową na indeks.",
        ]:
            self.assertTrue(s.conflict(news("NEUTRALNY", text)), text)

    def test_preserves_factual_sentence(self):
        n = news("NEUTRALNY", "Opublikowano raport regionalny. Raport jest niekorzystny dla US100.")
        s.normalize(n)
        self.assertTrue(n["summary_pl"].startswith("Opublikowano raport regionalny."))
        self.assertFalse(s.conflict(n))

    def test_publication_gate_blocks_and_finalize_repairs(self):
        radar = copy.deepcopy(self.radar)
        n = copy.deepcopy(radar["news"][0])
        n.update(direction="NEUTRALNY", sentiment_pl="NEUTRALNA",
                 summary_pl="Eskalacja jest niekorzystna dla US100.")
        radar["news"] = [n]
        radar["meta"]["news_count"] = 1
        self.assertTrue(any("podsumowanie wiadomości" in p for p in sc.check(radar, ur)))
        with self.assertRaises(sc.InconsistentSnapshot):
            sc.require(radar, ur)
        now = ur.datetime.fromisoformat(radar["updated_at"])
        fixed = sc.finalize(ur, radar, now)
        self.assertEqual(1, len(fixed["news"]))
        self.assertFalse(s.conflict(fixed["news"][0]))
        sc.require(fixed, ur)

    def test_history_update_repairs_old_items_and_cli_blocks_nested_conflict(self):
        n = news("NEUTRALNY",
                 "Napięcia geopolityczne w regionie obniżają apetyt na ryzykowne aktywa.",
                 "Yemen's Houthis demand evacuation of commercial tower in Riyadh")
        n["title_pl"] = "Jemeńscy Houthi żądają ewakuacji wieżowca komercyjnego w Rijadzie"
        good = news("SPADKOWY", "Informacja jest niekorzystna dla US100.",
                    "Saudi-led coalition intercepts ballistic missile aimed at Riyadh", "n2")
        good["title_pl"] = "Koalicja pod wodzą Saudyjczyków przechwytuje pocisk balistyczny w kierunku Rijadu"
        now = ur.datetime.fromisoformat("2026-12-31T08:49:11+01:00")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "history.json"
            ur.save_json(p, {"items": [n, good], "days": [{"date": "2026-12-31", "items": [n]}]})

            def run():
                return subprocess.run([sys.executable, str(ROOT / "backend" / "summary_consistency.py"), str(p)],
                                      capture_output=True, text=True)

            self.assertEqual(1, run().returncode)
            ur.save_json(p, {"items": [good], "days": [{"date": "2026-12-31", "items": [n]}]})
            self.assertEqual(1, run().returncode)
            fixture = {'source': 'FinancialJuice', 'url': 'https://www.financialjuice.com/News/9912222/Yemens-Houthis-demand-evacuation-of-commercial-tower-in-Riyadh-military-spokesperson-says-it-is-a-military-target.aspx?xy=rss', 'title_original': "Yemen's Houthis demand evacuation of commercial tower in Riyadh: military spokesperson says it is a military target", 'published_at': '2026-12-30T23:53+01:00', 'title_pl': 'Jemeńscy Houthi żądają ewakuacji wieżowca komercyjnego w Rijadzie, uznając go za cel wojskowy', 'summary_pl': 'Napięcia geopolityczne w regionie obniżają apetyt na ryzykowne aktywa.', 'category': 'RYNEK', 'impact': 3, 'direction': 'NEUTRALNY', 'ai': 'gemini', 'sentiment_pl': 'NEUTRALNA'}
            fixture.update(id="n1", direction="NEUTRALNY", sentiment_pl="NEUTRALNA", summary_pl=n["summary_pl"])
            ur.save_json(p, {"items": [fixture], "days": []})
            with mock.patch.object(ur, "HISTORY_PATH", p), \
                 mock.patch.object(ur, "gemini_day_headlines", return_value={}), \
                 mock.patch.object(ur, "ensure_history_polish", return_value=0):
                out = ur.update_history({"news": []}, {"news": []}, now)
            saved = json.loads(p.read_text())
            item = next(x for x in saved["items"] if x["id"] == "n1")
            self.assertEqual("NEUTRALNY", item["direction"])
            self.assertIn("Napięcie regionalne trwa", item["summary_pl"])
            self.assertEqual([], s.problems(s.history_items(out)))
            self.assertEqual(0, run().returncode)

    def test_workflow_checks_history_before_every_push(self):
        workflow = (ROOT / ".github" / "workflows" / "update-radar.yml").read_text()
        self.assertEqual(3, workflow.count("python backend/summary_consistency.py docs/history.json"))


if __name__ == "__main__":
    unittest.main()
