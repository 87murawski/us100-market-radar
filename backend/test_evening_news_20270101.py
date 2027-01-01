import copy
from datetime import timedelta
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import news_durable as nd
import news_events as ne
import news_filter as nf
import shared_news_score as ss
import analysis_concrete as ac
import snapshot_consistency as sc
from test_durable_news_20270101 import item, NOW


class EveningNewsJanuaryFirst(unittest.TestCase):
    def setUp(self):
        self.saved = dict(ne.SUPPRESSED)
        ne.SUPPRESSED.clear()

    def tearDown(self):
        ne.SUPPRESSED.clear()
        ne.SUPPRESSED.update(self.saved)

    def test_background_reports_and_investor_commentary_are_hidden(self):
        titles = [
            "Declassified US intelligence assessment on drones: Cuba and Nicaragua developing uncrewed systems, rely heavily on China and possibly Russia for components and training",
            "US intelligence assessment: North Korea has commissioned the upgrade of its drones, likely reacting to the precision and lethality of drones in Ukraine and Middle East",
            "US assessment: intelligence shows Cuba has probably been trialing unmanned surface and underwater vessels for over a year",
            "Cathie Wood’s ARK Kept Adding Taiwan Semiconductor Shares in Late 2026. TSM Stock Jumped 13% for the Year, Then Slid 7% in December",
            "Berkshire Hathaway bought more Apple shares in the fourth quarter",
            "Hedge funds trimmed their Microsoft holdings",
            "Nvidia Is at 9.3 Times Forward Earnings, and Wall Street Is Losing Interest",
            "Microsoft trades at 25 times earnings as investors assess cloud growth",
            "Apple shares rose 12% for the year",
        ]
        for i, t in enumerate(titles):
            with self.subTest(t=t):
                self.assertTrue(nd.reason(t))
                self.assertFalse(nf.classify(t)["keep"])
                dropped = []
                out = nd.select([item(i, t)], NOW, remember=dropped.append, final=True)
                self.assertEqual(out, [])
                self.assertEqual(len(dropped), 1)

    def test_actual_threats_and_corporate_events_remain(self):
        titles = [
            "US intelligence assessment: Iran plans to attack US bases with drones",
            "US intelligence assessment: Russia is preparing imminent missile strikes",
            "Nvidia beats earnings estimates and raises guidance",
            "Microsoft shares fall 6% after major cloud outage",
            "Trump imposes new tariffs on Chinese imports",
            "US launches airstrikes on Iran",
            "Iranian Army: Two Tankers Catch Fire After Hitting Naval Mines",
        ]
        for t in titles:
            with self.subTest(t=t):
                self.assertEqual(nd.reason(t), "")
                self.assertTrue(nf.classify(t)["keep"], nf.classify(t))

    def test_diplomatic_changes_have_consistent_directions(self):
        cases = [
            ("UK foreign office: UK personnel in Iran temporarily pulled amid security concerns", "SPADKOWY"),
            ("US orders diplomats to leave Israel amid security concerns", "SPADKOWY"),
            ("France evacuates its embassy staff from Lebanon", "SPADKOWY"),
            ("US closes embassy in Iraq over security concerns", "SPADKOWY"),
            ("Trump says 'nothing imminent' on Iran strikes as Tehran seeks regional talks", "WZROSTOWY"),
            ("Trump calls off strikes on Iran", "WZROSTOWY"),
        ]
        for i, (t, direction) in enumerate(cases):
            with self.subTest(t=t):
                c = nf.classify(t)
                self.assertTrue(c["keep"], (t, c))
                self.assertEqual(c["direction"], direction)
                self.assertEqual(ss.direction(t), direction)
                n = ne.correct(item(i, t, direction="NEUTRALNY"))
                self.assertEqual(n["direction"], direction)
                self.assertEqual(n["sentiment_pl"], ne.SENTIMENT[direction])

    def test_denials_are_not_diplomatic_withdrawals(self):
        for t in [
            "US denies plans to evacuate diplomats from Iran",
            "US may withdraw diplomats from Israel",
            "US diplomats return to embassy in Iraq",
            "Bank withdraws staff from Iran",
            "France closes embassy in Canada",
        ]:
            with self.subTest(t=t):
                self.assertFalse(nd.diplomatic_withdrawal(t))

    def test_country_names(self):
        cases = [
            ("Cuba and Nicaragua developing drones", "Kuba i Nikikaragua rozwijają drony", "Kuba i Nikaragua rozwijają drony"),
            ("North Korea modernizes drones", "Kore Północna modernizuje swoje drony", "Korea Północna modernizuje swoje drony"),
            ("Talks with South Korea", "Rozmowy z Kore Południową", "Rozmowy z Koreą Południową"),
            ("Sanctions on Venezuela", "Sankcje na Wenezuuelę", "Sankcje na Wenezuelę"),
            ("Nicaraguan officials", "Nikaraguańscy urzędnicy", "Nikaraguańscy urzędnicy"),
            ("Nicaragua", "Nikaraguańscy urzędnicy z Nikaragui", "Nikaraguańscy urzędnicy z Nikaragui"),
        ]
        for o, pl, expected in cases:
            with self.subTest(pl=pl):
                self.assertEqual(nd.fix_translation(o, pl, headline=True), expected)
                self.assertEqual(nd.fix_translation(o, expected, headline=True), expected)

    def test_analysis_dates_and_numbers(self):
        self.assertEqual(
            ac.normalize_pl_numbers("Zakres sesji 31.12: 27267.0 (31.12 18:43) do 27884.0 (01.01 03:55). RSI 51.5, zmiana -1.25%."),
            "Zakres sesji 31.12: 27 267,0 (31.12 18:43) do 27 884,0 (01.01 03:55). RSI 51,5, zmiana -1,25%.",
        )
        text = ("(19:01) NQ=F: 27 471,0 (-1,25%, sesja 31.12), Yahoo Finance, ostatnie notowanie, nie XTB. "
                "Kontrakty NQ=F zakończyły sesję na poziomie 27 471,0 "
                "(-1,25%, NQ=F (Yahoo Finance, ostatnie notowanie), nie XTB), "
                "ze szczytem na 27 884,0 (31,12 03:55) i dołkiem na 27 267,0 (31,12 18:43) według NQ=F. "
                "Wiadomość: „Spotkanie 31,12”.")
        result = sc.polish_analysis_text(text)
        self.assertEqual(
            result,
            "(19:01) NQ=F: 27 471,0 (-1,25%, sesja 31.12), Yahoo Finance, ostatnie notowanie, nie XTB. "
            "W tej sesji maksimum wyniosło 27 884,0 (31.12 03:55), a minimum 27 267,0 (31.12 18:43) według NQ=F. "
            "Wiadomość: „Spotkanie 31,12”.",
        )
        self.assertEqual(sc.polish_analysis_text(result), result)

    def test_phone_rules_match_server(self):
        root = Path(__file__).resolve().parent.parent
        self.assertEqual(
            json.loads((root / "docs/news_scoring_rules.json").read_text()),
            json.loads((root / "android/app/src/main/resources/news_scoring_rules.json").read_text()),
        )

    def test_phone_suppression_keeps_durable_filter_decisions(self):
        import phone_suppression
        titles = [
            "US intelligence assessment: North Korea has commissioned the upgrade of its drones",
            "Nvidia Is at 9.3 Times Forward Earnings, and Wall Street Is Losing Interest",
        ]
        records = {t.lower(): (NOW - timedelta(hours=1)).isoformat() for t in titles}
        out = phone_suppression.bound(records, NOW, current=[])
        self.assertEqual(set(out), set(records))
        visible = [item(1, titles[0])]
        out = phone_suppression.bound(records, NOW, current=visible)
        self.assertNotIn(titles[0].lower(), out)

    def test_analysis_uses_latest_diplomatic_news_even_when_delayed(self):
        import inspect
        market = {
            "symbol": "NQ=F", "price": 27471.0, "price_pl": "27 471,0",
            "change_pct": -1.25, "market_open": False, "data_ok": True,
            "price_provider": "Yahoo Finance",
        }
        trend = {"status": "BRAK PRZEWAGI", "rsi14": 51}
        news = [
            item(1, "Iranian Army: Two Tankers Catch Fire After Hitting Naval Mines", hours=4,
                 impact=3, pl="Tankowce uderzyły w miny morskie"),
            item(2, "UK foreign office: UK personnel in Iran temporarily pulled amid security concerns",
                 hours=1, impact=2, pl="Wielka Brytania wycofała personel z Iranu"),
        ]
        f = ac.build_facts(market, trend, news, NOW, price_bars_1m=[], price_bars_15m=[],
                           level_bars_15m=[], level_last_price=None, qqq_bars_1m=[],
                           calendar={}, prev_analysis=None)
        self.assertEqual(f["headlines"][0]["id"], "2")
