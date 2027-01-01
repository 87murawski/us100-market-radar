import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
import news_events as ne
import news_consistency as nc
import news_filter as nf
import shared_news_score as ss
import snapshot_consistency as sc
import analysis_concrete as ac

FORUM = "$SPDR S&P 500 ETF (SPY.US)$$NVIDIA (NVDA.US)$$Micron Technology (MU.US)$ Please. Why do you just drop without ever rebounding. Seriously bro."
CYBER = "Cybersecurity stocks extend rally as Google, Anthropic incidents spark alarm"

def item(i, title, time="10:24", direction="NEUTRALNY", pl=None, source="Investing.com Stocks", url=""):
    return {
        "id": str(i), "title_original": title, "title_pl": pl or "Polski nagłówek wiadomości",
        "summary_pl": "Informacja rynkowa.", "direction": direction,
        "sentiment_pl": {"WZROSTOWY": "KORZYSTNA", "SPADKOWY": "NIEKORZYSTNA", "NEUTRALNY": "NEUTRALNA"}[direction],
        "published_at": "2026-12-31T" + time + "+01:00", "source": source, "url": url, "impact": 3,
    }

class MiddayCleanupTest(unittest.TestCase):
    def setUp(self):
        # Test używa dat z 31.12.2026; sprawdzaj blokady względem tego samego czasu.
        from datetime import datetime
        from unittest import mock
        original = ne.suppressed_for_phone
        fixed = datetime.fromisoformat("2026-12-31T12:30:00+01:00")
        def fixed_suppressed(prev=None, current=None, now=None, limit=200):
            return original(prev, current, now or fixed, limit=limit)
        patcher = mock.patch.object(ne, "suppressed_for_phone", side_effect=fixed_suppressed)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.saved = dict(ne.SUPPRESSED)
        ne.SUPPRESSED.clear()

    def tearDown(self):
        ne.SUPPRESSED.clear()
        ne.SUPPRESSED.update(self.saved)

    def test_analysis_typo_and_nested_repeated_source(self):
        text = ("(12:25) NQ=F: 27 714,2 (-0,29% wg QQQ), CNBC, notowanie z 12:24, sprzed 2 min, nie XTB. "
                "Między 11:55 a 12:25 cena zzyskała 16 pkt (+0,06%), osiągając 27 714,2 "
                "(NQ=F (CNBC, notowanie z 12:24, sprzed 1 min), nie XTB). "
                "Brak wyraźnej przewagi. O 14:30 wnioski o zasiłek dla bezrobotnych.")
        out = sc.polish_analysis_text(text)
        self.assertIn("cena zyskała 16 pkt", out)
        self.assertNotIn("zzyskała", out)
        self.assertEqual(out.count("nie XTB"), 1)
        self.assertIn("14:30", out)
        self.assertIn("Brak wyraźnej przewagi", out)
        self.assertEqual(sc.polish_analysis_text(out), out)
        self.assertEqual(ac.fix_typos("Cena sstraciła 4 pkt; indeks wzz"), "Cena straciła 4 pkt; indeks wzz")

    def test_analysis_preserves_other_instrument_and_quotes(self):
        text = "(12:25) NQ=F: 27 714,2, nie XTB. Indeks kasowy 27 500,0 (^NDX na żywo, nie XTB). Wiadomość: „Cena zzyskała”."
        out = sc.polish_analysis_text(text)
        self.assertIn("(^NDX na żywo, nie XTB)", out)
        self.assertIn("„Cena zzyskała”", out)

    def test_forum_posts_removed_but_real_news_kept(self):
        forum = item(1, FORUM, source="Google News Nasdaq / Moomoo",
                     pl="$SPDR S&P 500 ETF (SPY.US)$ Proszę. Dlaczego po prostu upadasz, nie odbijając się. Poważnie, bracie.")
        legit = item(2, "New Chip Curbs And Gemini AI Hack Keep Tech Investors On Alert",
                     url="https://stocktwits.com/news-articles/markets/equity/new-chip-curbs")
        moomoo = item(3, "Dow's 368-Point Fall Led By Losses For Shares Of NVIDIA",
                      source="Google News Big Tech / Moomoo")
        wire = item(4, "Anthropic cut SpaceX, Tesla off from models last month - NYT $SPCX $ANT $TSLA",
                    source="FinancialJuice")
        reddit = item(5, "Nvidia shares are moving", source="Google News Big Tech / Reddit")
        out = ne.cleanup([forum, legit, moomoo, wire, reddit])
        self.assertEqual([n["id"] for n in out], ["2", "3", "4"])
        self.assertFalse(nf.classify(FORUM)["keep"])
        suppressed = ne.suppressed_for_phone({}, out)
        self.assertIn(FORUM, suppressed)
        self.assertIn(reddit["title_original"], suppressed)

    def test_cyber_incidents_have_stable_negative_label(self):
        titles = [
            CYBER,
            "Cybersecurity Stocks Climb After Google AI Code Theft Highlights Attack Risks",
            "CrowdStrike, Cyber Stocks Rally as Hacks Spread, Nvidia Slips: Stock Market Today",
            "Cybersecurity Stocks Rise After Alphabet Discloses Google Gemini Breach",
            "Akcje spółek zajmujących się cyberbezpieczeństwem kontynuują wzrosty, gdy Google i incydenty antropiczne wywołują alarm",
        ]
        for t in titles:
            self.assertEqual(ss.direction(t), "SPADKOWY", t)
            for initial in ("WZROSTOWY", "NEUTRALNY", "SPADKOWY"):
                n = item(1, t, direction=initial)
                n["market_contradiction"] = True
                nc.reconcile(n)
                out = ne.cleanup([n])[0]
                self.assertEqual(out["direction"], "SPADKOWY", (t, initial))
                self.assertEqual(out["sentiment_pl"], "NIEKORZYSTNA")
        self.assertNotEqual(ss.direction("Wall Street rallies as chip and cybersecurity stocks rally"), "SPADKOWY")
        self.assertNotEqual(ss.direction("Cybersecurity stocks rally after strong earnings"), "SPADKOWY")

    def test_turkey_sanctions_duplicates_merged(self):
        newer = item(1, "Turkey expects US to start lifting sanctions, restrictions as Russian-made S-400s removed",
                     "11:48", "SPADKOWY")
        older = item(2, "Turkey says US must lift sanctions, restrictions after removal of S-400 systems",
                     "10:24", "SPADKOWY")
        actual = item(3, "US lifts sanctions on Turkey after removal of S-400 systems", "12:00", "WZROSTOWY")
        other = item(4, "Iran says US must lift sanctions", "12:05", "SPADKOWY")
        out = ne.cleanup(copy.deepcopy([newer, older, actual, other]))
        self.assertEqual([n["id"] for n in out], ["2", "3", "4"])
        self.assertEqual(out[0]["direction"], "NEUTRALNY")
        self.assertIn(newer["title_original"], ne.suppressed_for_phone({}, out))
        self.assertEqual(ne.cleanup(copy.deepcopy(out)), out)

    def test_anthropic_and_other_translation_errors(self):
        old = "Akcje spółek zajmujących się cyberbezpieczeństwem kontynuują wzrosty, gdy Google i incydenty antropiczne wywołują alarm"
        expected = "Akcje spółek zajmujących się cyberbezpieczeństwem kontynuują wzrosty, gdy incydenty w Google i Anthropic wywołują alarm"
        self.assertEqual(nf.fix_market_translation(CYBER, old), expected)
        n = item(1, CYBER, pl=old)
        ne.correct_wording(n)
        self.assertEqual(n["title_pl"], expected)
        t = "Wall Street futures slide as oil jumps over 5% on report of possible US strikes on Iran"
        self.assertEqual(ss.direction(t), "SPADKOWY")
        self.assertIn("ropa drożeje", nc.clean_artifacts("Kontrakty spadają, gdy ropy drożeje o ponad 5%", t))

    def test_other_live_phone_labels_and_shared_file(self):
        cases = {
            "Stock Futures and Treasurys Weaken as Oil Prices Climb on Last Day of 2026": "SPADKOWY",
            "U.S. Stock Futures Slip as Oil Jumps on Last Day of 2026": "SPADKOWY",
            "Oil futures: Crude rebounds on report US considering strikes on Iran": "SPADKOWY",
            "FTSE 100 beats Wall Street as London’s blue chips head for sixth successive annual gain": "NEUTRALNY",
            "Copper Futures, Mining Stocks Surge On New Trump Tariff": "SPADKOWY",
            "Nvidia Open Weight Model Can Rival Frontier Labs, Says Daniel Newman - NVIDIA (NASDAQ:NVDA)": "NEUTRALNY",
            "US airlines urge Trump not to impose 10% tariffs on imports of Brazilian airplanes": "NEUTRALNY",
            "Anthropic Jumped 13% Before Joining the Nasdaq-100, Then Fell 4.2% on Day One": "NEUTRALNY",
            "Wall Street Rallies to Close Shortened Week as AI Stocks Rebound Despite Nvidia Drag": "WZROSTOWY",
        }
        for t, d in cases.items():
            self.assertEqual(ss.direction(t), d, t)
        self.assertEqual((ROOT / "docs/news_scoring_rules.json").read_text(),
                         (ROOT / "android/app/src/main/resources/news_scoring_rules.json").read_text())

    def test_stored_forum_and_duplicates_hidden_from_phone(self):
        from datetime import datetime
        import news_cleanup_midday as cleanup
        forum = item(1, FORUM, "10:18")
        older = item(2, "Turkey says US must lift sanctions, restrictions after removal of S-400 systems", "10:24")
        newer = item(3, "Turkey expects US to start lifting sanctions, restrictions as Russian-made S-400s removed", "11:48")
        iran = item(4, "Iran says US must lift sanctions", "11:00")
        now = datetime.fromisoformat("2026-12-31T12:40:00+01:00")
        out = cleanup.stored_phone_suppressions([forum, older, newer, iran], [newer], now)
        self.assertEqual(set(out), {FORUM, older["title_original"]})
        later = datetime.fromisoformat("2027-01-02T12:40:00+01:00")
        self.assertEqual(cleanup.stored_phone_suppressions([forum, older], [newer], later), {})
        self.assertEqual(ss.direction("Cybersecurity Stocks Run Following Google Cyber Attack"), "SPADKOWY")
        self.assertEqual(ss.direction("Can Cybersecurity Stocks Repeat Their Scare Rally in 2027?"), "NEUTRALNY")
        self.assertEqual(ss.direction("Hindustan Copper share price jumps nearly 10% after Trump imposes tariffs on copper imports; MCX copper futures surge 9%"), "SPADKOWY")
        self.assertEqual(ss.direction("Google says attacker stole code of Gemini AI models in cyber breach"), "SPADKOWY")

if __name__ == "__main__":
    unittest.main()
