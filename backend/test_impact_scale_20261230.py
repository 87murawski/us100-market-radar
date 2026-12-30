import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import impact_scale as sc
import news_filter as nf
import update_radar as ur

W = ur.WARSAW


def item(title, source="FinancialJuice", published=None, **kw):
    n = {"id": kw.pop("id", title[:20]), "title_original": title, "source": source, "impact": 3}
    if published:
        n["_published"] = published
        n["published_at"] = published.isoformat(timespec="minutes")
    ma = nf.parse_macro_actual(title)
    if ma:
        n["macro_actual"] = ma
    n.update(kw)
    return n


class ImpactScaleTests(unittest.TestCase):
    def score(self, n):
        return sc.score_item(n)["wplyw"]

    def test_examples_from_2026_12_30(self):
        self.assertEqual(1, self.score(item("EIA Crude Oil Inventories Actual 4.96M (Forecast 0.5M, Previous 0.828M)")))
        self.assertEqual(1, self.score(item("EIA Crude Cushing Inventories Actual -0.039M (Forecast -, Previous 1.218M)")))
        self.assertEqual(2, self.score(item("US Chicago PMI Actual 53.9 (Forecast 56, Previous 57.4)")))
        self.assertEqual(4, self.score(item("SpaceX covertly used Claude to train Grok. SpaceX and Tesla relied on Claude to help with work and coding - NYT. $SPCX $ANT $TSLA")))
        self.assertEqual(4, self.score(item("Anthropic cut SpaceX, Tesla off from models last month - NYT $SPCX $ANT $TSLA")))
        self.assertEqual(3, self.score(item("Fed minutes to detail debate over inflation, longer-term economic changes", "Yahoo Finance")))
        self.assertEqual(2, self.score(item("Wall Street opens little changed after two-day slide, with focus on Fed minutes", "Investing.com Stocks")))

    def test_cuba_strike(self):
        self.assertEqual(5, self.score(item("US General Caine: At 1:57 AM ET, the US conducted strikes.")))
        self.assertEqual(5, self.score(item("Nasdaq 100 Futures Drop Nearly 1.5% After US Launches Military Strike on Cuba", "CNBC")))

    def test_top_categories(self):
        self.assertEqual(5, self.score(item("Fed cuts rates by 50 basis points in emergency meeting")))
        self.assertEqual(5, self.score(item("US CPI m/m Actual 0.6% (Forecast 0.3%, Previous 0.2%)")))
        self.assertEqual(4, self.score(item("US CPI m/m Actual 0.4% (Forecast 0.3%, Previous 0.2%)")))
        self.assertEqual(3, self.score(item("US CPI m/m Actual 0.3% (Forecast 0.3%, Previous 0.2%)")))
        self.assertEqual(5, self.score(item("Trump announces tariff pause on China for 90 days")))
        self.assertEqual(4, self.score(item("Nvidia shares fall 4% after export restrictions on China")))

    def test_aggregator_lowered_and_capped(self):
        n = item("SpaceX covertly used Claude to train Grok - NYT", "Google News Big Tech / BigGo Finance",
                 url="https://news.google.com/rss/articles/abc")
        self.assertLessEqual(self.score(n), 3)
        n2 = item("Nasdaq 100 Futures Drop Nearly 1.5% After US Launches Military Strike on Cuba",
                  "Google News Nasdaq / Some Blog", url="https://news.google.com/rss/articles/xyz")
        self.assertLessEqual(self.score(n2), 3)

    def test_late_item_lowered_once(self):
        now = datetime(2026, 12, 30, 19, 40, tzinfo=W)
        fresh = item("Anthropic cut SpaceX, Tesla off from models last month - NYT", published=now - timedelta(minutes=5), id="fresh")
        late = item("Anthropic cut SpaceX, Tesla off from models last month - NYT", published=now - timedelta(minutes=40), id="late")
        sc.carry_first_publication([fresh, late], [])
        sc.apply([fresh, late], now)
        self.assertEqual(4, fresh["impact"])
        self.assertEqual(3, late["impact"])
        self.assertEqual(fresh["impact"], fresh["wplyw"])
        self.assertEqual("wysoki", fresh["wplyw_pl"])
        # kolejne uruchomienie nie obniża ponownie
        later = now + timedelta(hours=2)
        sc.carry_first_publication([fresh], [dict(fresh)])
        sc.apply([fresh], later)
        self.assertEqual(4, fresh["impact"])

    def test_known_item_not_marked_late(self):
        now = datetime(2026, 12, 30, 19, 40, tzinfo=W)
        old = item("Anthropic cut SpaceX, Tesla off from models last month - NYT", published=now - timedelta(hours=3), id="known")
        sc.carry_first_publication([old], [{"id": "known", "impact": 4}])
        sc.apply([old], now)
        self.assertEqual(4, old["impact"])


if __name__ == "__main__":
    unittest.main()
