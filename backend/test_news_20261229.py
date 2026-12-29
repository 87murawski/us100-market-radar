import json
import unittest

import news_filter as nf
import update_radar as ur


class NewsAccuracyTests(unittest.TestCase):
    def test_macro_pressure_is_negative(self):
        for title in (
            "Odds of January Fed rate hike climb to 89% as inflation concerns persist",
            "Fed’s favored inflation measure shows prices climbed 3.8% last month, above central bank’s target",
        ):
            self.assertEqual(nf.classify(title)["direction"], "SPADKOWY", title)
            self.assertEqual(nf.correct_market_direction(title, "WZROSTOWY"), "SPADKOWY", title)

    def test_preserves_actual_market_rises(self):
        for title in (
            "US Stocks Rally as Tech Shares Rebound and Inflation Rises",
            "Stocks Rise as Chips, Inflation Keep Rally Tenuous",
        ):
            self.assertEqual(nf.classify(title)["direction"], "WZROSTOWY", title)
            self.assertEqual(nf.correct_market_direction(title, "WZROSTOWY"), "WZROSTOWY", title)

    def test_translations(self):
        out = nf.fix_market_translation(
            "CXMT shares rise after U.S. removes it from Chinese military blacklist",
            "Akcje CXMT rosną po usunięciu firmy z chińskiej czarnej listy wojskowej")
        self.assertIn("amerykańskiej listy chińskich firm", out)
        out = nf.fix_market_translation(
            "Fed’s favored inflation measure shows prices climbed 3.8% last month, above central bank’s target",
            "Preferowany przez Fed wskaźnik inflacji wzrósł o 3,8% r/r, przekraczając cel")
        self.assertNotIn("r/r", out)
        annual = "Inflacja wzrosła o 3,8% r/r"
        self.assertEqual(nf.fix_market_translation("Inflation rose 3.8% year over year last month", annual), annual)

    def test_filters_minor_news_but_keeps_breaking_news(self):
        for title in (
            "Russia S&P Global December manufacturing PMI at 51.9 Versus 48.9 in November",
            "US markets today: How Nvidia, Broadcom, AMD and other AI stocks performed amid fall in Wall Street futures? Explained",
            "Kingdom Holding: disposed shares in Citigroup, Meta Platforms, Uber, Lyft, JD.com, Alibaba, Baidu, Tencent",
        ):
            self.assertFalse(nf.is_relevant(title), title)
        for title in (
            "US S&P Global December manufacturing PMI at 51.9 Versus 48.9 in November",
            "Trump: Cubans told Rubio they want peace - Fox News.",
            "Cuba's foreign minister Rodriguez: Cuba severs diplomatic ties with US.",
            "US launches airstrikes on Iran",
        ):
            self.assertTrue(nf.is_relevant(title), title)

    def test_blacklist_story_deduplication(self):
        titles = [
            "CXMT shares rise after U.S. removes it from Chinese military blacklist",
            "Pentagon Removes China’s Biggest DRAM Supplier From Military Blacklist",
            "Micron, SK Hynix slide as US removes major Chinese chipmaker from military companies list",
        ]
        self.assertEqual(len({nf.story_key(t) for t in titles}), 1)
        self.assertTrue(nf.story_key(titles[0]))

    def test_analysis_uses_actual_trend_source(self):
        from pathlib import Path
        d = json.loads((Path(__file__).resolve().parents[1] / "docs" / "radar.json").read_text())
        market = dict(d["market"])
        trend = dict(d["trend"])
        for src in ("NQ=F", "QQQ", "^NDX"):
            trend["source"] = src
            prompt = ur.build_prompt([], trend, market)
            self.assertIn('"zrodlo_tendencji": "' + src + '"', prompt)
            a = {"text_pl": "Wskaźnik ^NDX utrzymuje się w tendencji wzrostowej na interwale 15-minutowym. Rynki czekają na dane.", "source": "gemini"}
            out = ur.align_analysis_source(a, trend, market, [])
            first = out["text_pl"].split(". ")[0]
            self.assertIn(src, first)
            self.assertTrue(out["text_pl"].endswith("Rynki czekają na dane."))
            self.assertEqual(ur.align_analysis_source(out, trend, market, []), out)


if __name__ == "__main__":
    unittest.main()
