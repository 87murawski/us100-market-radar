
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as u
import analysis_concrete as ac
import impact_scale as im


class ImpactAndClosedMarketTests(unittest.TestCase):
    def score(self, title):
        return im.score_item({"title_original": title, "source": "FinancialJuice", "impact": 3})["wplyw"]

    def test_consequences_do_not_inherit_major_event_impact(self):
        for title in (
            "Factbox-Airlines suspend flights to Cuba following US military strikes",
            "Airlines suspend flights to Cuba following US military strikes",
            "Delta cancels flights after US launches strikes on Iran",
            "Automakers raise prices after Trump imposes tariffs on Canada",
            "Mortgage rates fall after Fed cuts interest rates by 50 basis points",
            "Copper miners rise after Trump imposes new tariffs",
            "US airlines urge Trump not to impose 10% tariffs on imports of Brazilian airplanes",
            "Traders expect three Fed rate hikes by June as inflation risks rise",
            "Markets expect surprise Fed rate cut of 50 basis points",
        ):
            with self.subTest(title=title):
                self.assertLessEqual(self.score(title), 2)

    def test_direct_major_events_keep_high_impact(self):
        for title in (
            "US launches military strikes on Iran",
            "US launches military strikes on Iran after ceasefire collapses",
            "Russia invades Ukraine",
            "Fed cuts rates by 50 basis points in emergency meeting",
            "Fed surprises markets with emergency rate cut",
            "Trump announces tariff pause on China for 90 days",
            "Trump raises tariffs on Canadian autos to 35%",
            "White House: Tariffs on Canadian passenger vehicles will increase from 25% to 35% ad valorem",
            "US CPI m/m Actual 0.6% (Forecast 0.3%, Previous 0.2%)",
        ):
            with self.subTest(title=title):
                self.assertEqual(self.score(title), 5)

    def test_existing_important_category_is_corrected(self):
        n = {"title_original": "Factbox-Airlines suspend flights to Cuba following US military strikes",
             "category": "WAŻNE", "impact": 5, "wplyw": 5, "source": "Investing.com Stocks",
             "pierwsza_publikacja": "2026-12-31T21:35+00:00"}
        im.apply([n], datetime(2027, 1, 1, 9, 0, tzinfo=timezone.utc))
        self.assertEqual((n["impact"], n["wplyw"]), (2, 2))
        self.assertNotEqual(n["category"], "WAŻNE")

    def test_clarified_tariff_and_broad_market_reaction(self):
        n = {"title_original": "White House on Canada: Necessary and appropriate to increase to 35% ad valorem tariffs imposed on passenger vehicles that are products of Canada",
             "category": "WAŻNE", "impact": 5}
        self.assertEqual(im.base_score(n)[0], 5)
        n["related_details"] = [{"title_original": "White House posts revised proclamation removing reference to 35% tariffs on Canadian passenger vehicles and core auto parts"}]
        im.apply([n])
        self.assertEqual(n["impact"], 3)
        self.assertNotEqual(n["category"], "WAŻNE")
        self.assertEqual(self.score("Stock Market Today: Dow Jones, S&P 500 Futures Fall After Trump Announces US Strike on Cuba"), 4)

    def facts(self, when, opened):
        end = datetime.fromisoformat("2026-12-31T22:59:00+01:00")
        bars = []
        for i in range(90, -1, -1):
            p = 27500.0 - (90 - i) * 0.3
            bars.append({"t": int((end - timedelta(minutes=i)).timestamp()), "o": p, "h": p, "l": p, "c": p})
        market = {"symbol": "NQ=F", "price": bars[-1]["c"], "prev_close": 27819.25,
                  "change_pct": -1.25, "market_open": opened, "last_trade_time": end}
        return ac.build_facts(market, {"status": u.TREND_NEUTRAL}, [], datetime.fromisoformat(when),
                              price_bars_1m=bars, price_bars_15m=[], level_bars_15m=[],
                              level_last_price=None, qqq_bars_1m=[], calendar={}, prev_analysis=None)

    def test_closed_market_omits_recent_moves(self):
        for when in ("2027-01-01T09:46:00+01:00", "2027-01-02T12:00:00+01:00",
                     "2026-12-30T23:30:00+01:00"):
            with self.subTest(when=when):
                f = self.facts(when, False)
                self.assertNotIn("move_30m_pts", f)
                self.assertNotIn("move_60m_pts", f)
                self.assertNotIn("ostatnio", ac.fallback_concrete(f))
                prompt = ac.facts_for_prompt(f)
                self.assertNotIn("ruch_ostatnie_30_min", prompt)
                self.assertNotIn("ruch_ostatnie_60_min", prompt)

    def test_open_market_keeps_recent_moves(self):
        f = self.facts("2026-12-31T22:59:30+01:00", True)
        self.assertIn("move_30m_pts", f)
        self.assertIn("ostatnio", ac.fallback_concrete(f))
        self.assertIn("pkt w 60 min", ac.fallback_concrete(f))


if __name__ == "__main__":
    unittest.main()
