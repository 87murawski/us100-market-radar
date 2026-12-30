import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shared_news_score as s
import impact_scale as im
import news_filter as nf
import news_consistency as nc


class SharedNewsScoreTests(unittest.TestCase):
    def test_shared_fixture_with_twenty_headlines(self):
        data = json.loads((Path(__file__).parent / "testdata_news_20261230.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data), 20)
        for f in data:
            t = f["title"]
            with self.subTest(title=t):
                self.assertEqual(s.direction(t), f["direction"])
                self.assertEqual(im.score_item({"title_original": t, "source": "CNBC", "impact": 3})["wplyw"], f["impact"])
                self.assertEqual(im.score_item({"title_original": t, "source": "Google News Fed / Example", "impact": 3})["wplyw"], f["impact_google"])
                self.assertEqual(im.score_item({"title_original": t, "source": "Google News Fed / Example", "impact": 3}, True)["wplyw"], f["impact_google_late"])

    def test_reported_fed_headlines(self):
        for t in (
            "Fed sygnalizuje dalsze podwyżki stóp procentowych w USA, aby utrzymać inflację pod kontrolą",
            "Fed sygnalizuje potencjalne podwyżki stóp procentowych w związku z utrzymującymi się obawami o inflację",
        ):
            self.assertEqual(nf.classify(t)["direction"], "SPADKOWY")
            self.assertEqual(nc.headline_direction(t), "SPADKOWY")
