import copy
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import news_durable as nd
import news_events as ne
import news_filter as nf
import news_shipping
import phone_suppression as ps

NOW = datetime(2027, 2, 3, 14, 0, tzinfo=timezone.utc)

def item(i, title, hours=1, impact=3, direction="SPADKOWY", pl="Polski nagłówek wiadomości"):
    return {
        "id": str(i), "title_original": title, "title_pl": pl,
        "summary_pl": "Informacja rynkowa.", "published_at": (NOW-timedelta(hours=hours)).isoformat(),
        "impact": impact, "direction": direction, "source": "FinancialJuice",
    }

class DurableNewsTests(unittest.TestCase):
    def setUp(self):
        self.saved = dict(ne.SUPPRESSED)
        ne.SUPPRESSED.clear()

    def tearDown(self):
        ne.SUPPRESSED.clear()
        ne.SUPPRESSED.update(self.saved)

    def test_general_categories_are_removed_without_ai(self):
        titles = [
            "Nasdaq ends 2027 down as investors weigh interest rates",
            "Wall St Set for Weakest Year Since 2022 as AI Jitters, Rate Hikes Weigh",
            "Apple Has Lost Nearly 20% This Year. Anyone Investing in the Stock Should Circle March 15",
            "Microsoft stock drops 18% from all-time high",
            "Cathie Wood predicts a huge rally for technology stocks",
            "US inflation expected to fall as energy prices decline",
            "Oil prices fall as traders assess global demand",
            "Watch: Nasdaq futures slip before the opening bell",
            "U.S. Attack Threatens the Fragile Lifeline From America to Cuba",
            "Microsoft (MSFT) Declines More Than Market: Some Information for Investors",
            "2027's economic takeaways: sticky inflation, Fed hikes, declining prices",
            "Weekly market recap: Fed raises rates and technology stocks fall",
            "Broadcom’s Reported $15.7B Oracle Deal Locks Out Nvidia—Buy the Custom Silicon Breakout",
            "A Congressman on the Panel Investigating Nvidia Just Sold Nvidia Stock",
        ]
        for t in titles:
            with self.subTest(t=t):
                self.assertTrue(nd.reason(t), t)
                self.assertFalse(nf.classify(t)["keep"], t)

    def test_important_events_and_their_directions_remain(self):
        cases = [
            ("Fed cuts interest rates by 50 basis points", "WZROSTOWY"),
            ("Fed raises interest rates by 75 basis points", "SPADKOWY"),
            ("Trump imposes new tariffs on Chinese imports", "SPADKOWY"),
            ("Nvidia beats earnings estimates and raises guidance", "WZROSTOWY"),
            ("Ukmto: tanker reports explosion from unidentified projectile on port side", "SPADKOWY"),
            ("Iranian Army: Two Tankers Catch Fire After Hitting Naval Mines", "SPADKOWY"),
            ("Iran says two other tankers collided with naval mines in Strait of Hormuz", "SPADKOWY"),
        ]
        for t, direction in cases:
            with self.subTest(t=t):
                c = nf.classify(t)
                self.assertTrue(c["keep"], (t, c))
                self.assertEqual(c["direction"], direction, (t, c))

    def test_denials_and_unrelated_shipping_are_not_incidents(self):
        for t in [
            "Iran denies two tankers hit naval mines in Strait of Hormuz",
            "Iran warns tankers could hit naval mines in Strait of Hormuz",
            "Tankers carry passengers across a lake in Canada",
        ]:
            self.assertFalse(news_shipping.incident(t), t)

    def test_shipping_duplicates_keep_distinct_incident_types(self):
        news = [
            item(1, "Ukmto: tanker reports explosion from unidentified projectile on port side", 8),
            item(2, "Ukmto: Report of incident 9 nm north of Sohar, Oman", 8),
            item(3, "British Authority: Tanker Reports Explosion off Sohar, Oman", 2),
            item(4, "Iranian Army: Two Tankers Catch Fire After Hitting Naval Mines", 3),
            item(5, "Iran says two other tankers collided with naval mines in Strait of Hormuz", 2),
        ]
        out = ne.cleanup(copy.deepcopy(news))
        self.assertEqual(sorted(n["id"] for n in out), ["1", "4"])
        for n in out:
            self.assertEqual(n["sentiment_pl"], "NIEKORZYSTNA")
        self.assertEqual([n["id"] for n in ne.cleanup(copy.deepcopy(out))], [n["id"] for n in out])

    def test_age_and_translation(self):
        news = [
            item(1, "Stocks slide as oil surges on fresh war worries", 10, 2),
            item(2, "Fed raises interest rates by 75 basis points", 30, 4),
            item(3, "Trump imposes new tariffs on Chinese imports", 1, 3),
            item(4, "Microsoft launches a new cloud service for banks", 1, 2,
                 pl="Microsoft uruchamia usługę dla linii życia"),
        ]
        news[3]["title_pl"] = "Microsoft uruchamia linię życia dla banków"
        out = nd.select(copy.deepcopy(news), NOW, remember=ne._remember, final=True)
        self.assertEqual([n["id"] for n in out], ["2", "3"])
        fixed = nd.fix_translation(
            "US Job Growth Expected to Rebound as Wage Cooling Reinforces Fed’s Inflation Fight",
            "Oczekuje się, że wzrost zatrudnienia w USA odbije, ponieważ ochłodzenie płac wzmacnia walkę inflacyjną Fed")
        self.assertIn("spowolnienie wzrostu płac", fixed)
        self.assertIn("walkę Fed z inflacją", fixed)
        fixed2 = nd.fix_translation(
            "U.S. Attack Threatens the Fragile Lifeline From America to Cuba",
            "Atak USA zagraża kruchej linii życia od Ameryki po Kubę")
        self.assertEqual(fixed2, "Atak USA zagraża dostawom z USA na Kubę")

    def test_previous_important_news_restored_from_history(self):
        old = item(1, "Iranian Army: Two Tankers Catch Fire After Hitting Naval Mines", 5)
        restored = nd.restore_important([], {"items": [old]}, NOW)
        self.assertEqual([n["id"] for n in restored], ["1"])
        self.assertEqual(nd.restore_important([old], {"items": [old]}, NOW), [])

    def test_suppressions_migrate_and_remain_blocked(self):
        hidden = "Trump imposes new tariffs on European cars"
        legacy = {
            "updated_at": NOW.isoformat(), "meta": {"suppressed_phone_news_state": {
                hidden: (NOW-timedelta(hours=2)).isoformat(),
                hidden.upper(): (NOW-timedelta(hours=3)).isoformat(),
                "Microsoft announces major cloud outage": (NOW-timedelta(hours=22)).isoformat(),
            }},
        }
        first = ps.bound(ps.load_previous(legacy), NOW)
        self.assertEqual(list(first), [ps.normalize(hidden)])
        radar = {"updated_at": NOW.isoformat(), "meta": {}, "news": []}
        ps.publish(radar, first)
        self.assertNotIn("suppressed_phone_news_state", radar["meta"])
        radar["suppressed_phone_news"].append("Fed cuts interest rates")
        again = ps.load_previous(json.loads(json.dumps(radar)))
        self.assertEqual(list(again), [ps.normalize(hidden)])
        self.assertLessEqual(
            datetime.fromisoformat(legacy["meta"]["suppressed_phone_news_state"][hidden]),
            datetime.fromisoformat(again[ps.normalize(hidden)]))
        later = ps.bound(again, NOW+timedelta(hours=20))
        self.assertEqual(later, {})
        radar["meta"]["suppression_times"]["data"] = "invalid"
        self.assertIn(ps.normalize(hidden), ps.load_previous(radar))

    def test_shared_directions_for_market_decline_and_sanctions_relief(self):
        import shared_news_score
        cases = {
            "S&P 500 runs losing streak to four as oil jumps 4.5%": "SPADKOWY",
            "Nasdaq extends losing streak as tech shares slide": "SPADKOWY",
            "TEMPORARY DEAL – US Eases Russia Oil Sanctions to Tame Price Surge, Riling European Allies": "WZROSTOWY",
            "Trump imposes new tariffs on Chinese imports": "SPADKOWY",
            "Fed cuts interest rates by 50 basis points": "WZROSTOWY",
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(shared_news_score.direction(title), expected)
        self.assertNotEqual(shared_news_score.direction("US refuses to lift sanctions on Iran"), "WZROSTOWY")

    def test_no_arbitrary_count_limit_removes_active_suppressions(self):
        records = {
            f"Trump imposes new tariff on European goods number {i}": (NOW-timedelta(hours=1)).isoformat()
            for i in range(1800)
        }
        self.assertEqual(len(ps.bound(records, NOW)), 1800)

if __name__ == "__main__":
    unittest.main()
