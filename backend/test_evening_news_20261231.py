import copy
import unittest
from datetime import datetime, timedelta, timezone

import news_events
import news_filter
import news_quality_evening as q
import shared_news_score
import update_radar


class EveningNewsTest(unittest.TestCase):
    def item(self, title, minutes=0, **kw):
        tm = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc) + timedelta(minutes=minutes)
        n = {
            "id": str(abs(hash(title))),
            "title_original": title,
            "title_pl": "Polska wiadomość rynkowa",
            "summary_pl": "Wiadomość rynkowa (CNBC) dotycząca nastrojów.",
            "source": "CNBC",
            "published_at": tm.isoformat(),
            "impact": 3,
            "direction": "NEUTRALNY",
            "sentiment_pl": "NEUTRALNA",
        }
        n.update(kw)
        return n

    def test_filters_categories_of_irrelevant_news(self):
        titles = [
            "Montaka Exited Taiwan Semiconductor Manufacturing Company Limited (TSM) Following Strong Gain",
            "Vanguard Acquires 12,500 Shares of Nvidia Corporation (NVDA)",
            "Example Capital Cuts Stake in Microsoft (MSFT)",
            "Your 'Safe' NRG Stock Now Falls With Nvidia",
            "Your Nvidia Portfolio Needs This Simple Change",
            "Canada Faces Export Challenges as Trade War Reshapes Markets",
            "Australian farmers struggle with exports amid trade war",
            "BOK faces rate hike dilemma as inflation stays near 3%, slowdown fears grow",
            "Bank of Thailand cuts interest rates as inflation cools",
            "Central Bank of Turkey raises interest rates",
            "This ETF Makes It Easy to Be Patient With Microsoft Stock",
        ]
        for t in titles:
            with self.subTest(t=t):
                self.assertTrue(q.noise_reason(t), t)
                self.assertFalse(news_filter.classify(t)["keep"], t)
                self.assertEqual(news_events.cleanup([self.item(t)]), [])

    def test_preserves_important_market_events(self):
        titles = [
            "Fed cuts interest rates by 50 basis points",
            "US CPI Actual 3.5% (Forecast 3.0%, Previous 3.1%)",
            "Nvidia beats estimates and raises guidance as data center sales surge",
            "Trump announces 25% tariffs on Canada and Mexico",
            "US and Canada reach trade deal to remove tariffs",
            "China bans exports of rare earths to the US",
            "U.S. Bans Nvidia Blackwell Chip Sales to China",
            "US launches strikes on Iran",
            "Iran Army: 7 tankers caught fire after hitting naval mines in the Strait of Hormuz",
            "10-year Treasury yield jumps above 5.1% as oil rallies on Iran report",
            "Bank of Japan raises interest rates in surprise decision",
            "Microsoft CEO exits company after board decision",
            "Nvidia stock falls 8% after export ban",
            "Wall Street falls as Bank of Korea raises interest rates",
            "US and Iran sign ceasefire agreement",
        ]
        for t in titles:
            with self.subTest(t=t):
                self.assertEqual(q.noise_reason(t), "", t)
        for t in titles[:3] + titles[5:11]:
            with self.subTest(kept=t):
                previous = news_filter._classify_before_evening(t)
                if t.startswith(("China bans", "Bank of Japan")):
                    self.assertEqual(news_filter.classify(t), previous)
                else:
                    self.assertTrue(news_filter.classify(t)["keep"], t)

    def test_year_is_not_mistaken_for_stock_pick_list(self):
        self.assertFalse(news_filter.classify("Wall Street ends 2026 higher as AI stocks rally")["keep"])
        self.assertTrue(news_filter.classify("Wall Street rallies today as AI stocks surge")["keep"])
        self.assertFalse(news_filter.classify("5 tech stocks to buy before the new year")["keep"])
        self.assertEqual(shared_news_score.direction("3 AI stocks you should buy"), q.NEUTRAL)

    def test_merges_rehashes_but_keeps_new_developments(self):
        rows = [
            self.item("Copper prices surge as Trump puts 15% tariff on refined product", 0, ai="gemini"),
            self.item("US Stock Futures Fall as Copper Tariffs Drive Pre-Market Surge in Copper Stocks", 10),
            self.item("Oil Prices Surge 6% As Fresh Iran Strike Fears Rattle Global Markets", 20, ai="gemini"),
            self.item("Oil prices surge on Iran worries, stocks struggle at year-end", 30),
            self.item("Wall Street Ends 2026 Lower as Iran Risk Sends Oil Higher", 40),
            self.item("Trump suspends 15% tariff on refined copper", 50),
            self.item("Trump raises copper tariff to 50% and imposes new levy", 60),
            self.item("US launches strikes on Iran", 70),
            self.item("Wall Street rallies as oil prices fall after peace talks", 80),
            self.item("US stocks fall following US strikes on Cuba", 90),
            self.item("10-year Treasury yield jumps above 5.1% as oil rallies on Iran report", 100),
        ]
        out = news_events.cleanup(copy.deepcopy(rows))
        titles = [n["title_original"] for n in out]
        self.assertIn(rows[0]["title_original"], titles)
        self.assertNotIn(rows[1]["title_original"], titles)
        self.assertNotIn(rows[3]["title_original"], titles)
        self.assertNotIn(rows[4]["title_original"], titles)
        for i in (5, 7, 8, 9, 10):
            self.assertIn(rows[i]["title_original"], titles)
        again = news_events.cleanup(copy.deepcopy(out))
        self.assertEqual([n["id"] for n in out], [n["id"] for n in again])

    def test_separate_days_and_special_items(self):
        a = self.item("Oil prices surge on Iran worries")
        b = self.item("Oil prices rise as Iran fears grow", minutes=24 * 60)
        self.assertFalse(q.same_reaction(a, b))
        steel = self.item("Trump imposes 25% tariff on steel imports", minutes=5)
        copper = self.item("Trump imposes 25% tariff on copper imports")
        self.assertFalse(q.same_reaction(steel, copper))
        reminder = self.item("Your Nvidia Portfolio", id="cal_rem_1", synthetic=True)
        self.assertEqual(len(news_events.cleanup([reminder])), 1)

    def test_translation_corrections(self):
        cases = [
            ("Your 'Safe' NRG Stock Now Falls With Nvidia",
             "Twoje „bezpieczne” zapasy NRG są teraz dostępne w ofercie Nvidii",
             "Akcje NRG spadają razem z Nvidią"),
            ("Montaka Exited Taiwan Semiconductor Manufacturing Company Limited (TSM) Following Strong Gain",
             "Montaka odszedł z firmy Taiwan Semiconductor Manufacturing Company Limited (TSM)",
             "Montaka: sprzedaż wszystkich akcji TSMC (TSM) po dużym wzroście ich ceny"),
            ("US Continued Jobless Claims Actual 1.637M",
             "Wnioski o zasiłek dla bezrobotnych (USA): 1,637 mln",
             "Osoby nadal pobierające zasiłek dla bezrobotnych (USA): 1,637 mln"),
            ("US Continuing Claims rise",
             "Kontynuowane wnioski o zasiłek dla bezrobotnych rosną",
             "Osoby nadal pobierające zasiłek dla bezrobotnych (USA) rosną"),
        ]
        for original, bad, expected in cases:
            with self.subTest(original=original):
                fixed = news_filter.fix_market_translation(original, bad)
                self.assertEqual(fixed, expected)
                self.assertEqual(news_filter.fix_market_translation(original, fixed), fixed)
        oil = "Rosną zapasy ropy w USA"
        self.assertEqual(q.polish("US crude oil inventories rise", oil), oil)
        initial = "Wnioski o zasiłek dla bezrobotnych (USA): 188k"
        self.assertEqual(q.polish("US Initial Jobless Claims Actual 188k", initial), initial)
        self.assertIn("shares of Nvidia", update_radar.prepare_for_translation("Nvidia stock rises after report"))
        self.assertIn("attacks", update_radar.prepare_for_translation("US strikes on Iran continue"))

    def test_continued_claims_remain_distinct_after_reprocessing(self):
        cont = "US Continued Jobless Claims Actual 1.637M (Forecast 1.6545M, Previous 1.652M)"
        init = "US Initial Jobless Claims Actual 188k (Forecast 190k, Previous 181k)"
        mc = news_filter.parse_macro_actual(cont)
        mi = news_filter.parse_macro_actual(init)
        self.assertTrue(mc["label_pl"].startswith("Osoby nadal pobierające"))
        self.assertTrue(mi["label_pl"].startswith("Wnioski o zasiłek"))
        old = dict(mc, label_pl="Wnioski o zasiłek dla bezrobotnych (USA)")
        n = self.item(cont, title_pl="Wnioski o zasiłek dla bezrobotnych (USA): 1,637 mln",
                      summary_pl="Odczyt makro USA: Wnioski o zasiłek dla bezrobotnych (USA): 1,637 mln.",
                      macro_actual=old)
        out = news_events.cleanup([n])[0]
        for text in (out["title_pl"], out["summary_pl"], out["macro_actual"]["label_pl"]):
            self.assertIn("Osoby nadal pobierające zasiłek", text)
            self.assertNotIn("Wnioski o zasiłek", text)
        names = shared_news_score.DATA["macro_names"]
        import re
        label = next(v for k, v in names if re.search(k, cont, re.I))
        self.assertTrue(label.startswith("Osoby nadal pobierające"))

    def test_market_labels(self):
        cases = {
            "Wall Street Ends 2026 Lower as Iran Risk Sends Oil Higher": q.DOWN,
            "Markets dip, oil prices soar and Treasury yields rise to close out a turbulent 2026": q.DOWN,
            "Wall Street bids farewell to 2026 with losses despite annual gains": q.DOWN,
            "Wall Street ends 2026 higher as AI stocks rally": q.UP,
            "The Fed Now Lists an AI Spending Pullback as a Risk to the Economy, and Nvidia Stock Is Down 27%": q.DOWN,
        }
        for t, expected in cases.items():
            with self.subTest(t=t):
                cleaned = news_events.cleanup([self.item(t)])
                if not cleaned:
                    # Podsumowania zakończonego okresu są ukrywane, ale ich ocena pozostaje poprawna.
                    import news_durable
                    self.assertTrue(q.noise_reason(t) or news_durable.reason(t))
                    out = q.correct(self.item(t))
                else:
                    out = cleaned[0]
                self.assertEqual(out["direction"], expected)
                self.assertEqual(out["sentiment_pl"], q.LABELS[expected])
                self.assertEqual(shared_news_score.direction(t), expected)
        stale = self.item("Wall Street Ends 2026 Lower as Iran Risk Sends Oil Higher",
                          market_contradiction=True)
        self.assertEqual(q.correct(stale)["direction"], q.NEUTRAL)

    def test_phone_suppression_keeps_visible_news(self):
        shown = self.item("Oil Prices Surge 6% As Fresh Iran Strike Fears Rattle Global Markets")
        dup = self.item("Oil prices surge on Iran worries, stocks struggle at year-end", 5)
        bad = self.item("Example Capital Cuts Stake in Microsoft (MSFT)", 5)
        important = self.item("Fed cuts interest rates by 50 basis points", 5)
        now = datetime(2026, 12, 31, 12, 40, tzinfo=timezone.utc)
        hidden = q.phone_suppressions([shown, dup, bad, important], [shown], now)
        self.assertIn(dup["title_original"], hidden)
        self.assertIn(bad["title_original"], hidden)
        self.assertNotIn(shown["title_original"], hidden)
        self.assertNotIn(important["title_original"], hidden)


    def test_generic_premarket_rehash_does_not_return(self):
        old = self.item("Oil futures: Crude surges over 5% as US considers strikes on Iran", ai="gemini")
        generic = self.item("US Equity Futures Decline Pre-Bell Amid Trade, War Worries", 10, impact=1)
        self.assertTrue(q.same_reaction(old, generic))
        self.assertFalse(q.same_reaction(old, self.item(
            "US stocks fall amid war worries after US launches strikes on Iran", 20)))
        important = self.item("Fed cuts interest rates by 50 basis points", 0)
        now = datetime(2026, 12, 31, 12, 10, tzinfo=timezone.utc)
        hidden = q.phone_suppressions([important, generic], [old], now)
        self.assertNotIn(important["title_original"], hidden)
        self.assertIn(generic["title_original"], hidden)
        later = q.phone_suppressions([important], [old], now + timedelta(hours=2))
        self.assertIn(important["title_original"], later)
        self.assertEqual(q.phone_suppressions([important], [important], now + timedelta(hours=2)), {})

    def test_historical_commentary_removed_and_long_translation_preserved(self):
        from unittest.mock import patch
        t = ("Nvidia's Market Value Erased by $2.5 Trillion as It Slips to Fourth; "
             "Historical Data Shows Most Peers That Plunged Similarly Rebounded the Following Year")
        self.assertFalse(news_filter.classify(t)["keep"])
        self.assertEqual(news_events.cleanup([self.item(t)]), [])
        important = "Nvidia raises revenue guidance after data center sales surge"
        polish = ("Nvidia podnosi prognozy przychodów, ponieważ sprzedaż produktów dla centrów danych "
                  "gwałtownie wzrosła, a popyt na układy do sztucznej inteligencji pozostaje wysoki w Stanach "
                  "Zjednoczonych i na innych rynkach.")
        self.assertGreater(len(polish), 200)
        n = self.item(important, title_pl=important)
        with patch.object(update_radar, "translate_to_polish", return_value=polish):
            out = update_radar.ensure_published_polish([n])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["title_pl"], polish)

if __name__ == "__main__":
    unittest.main()
