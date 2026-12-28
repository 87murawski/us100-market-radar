import sys, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as ur
import timed_alerts as ta

W = timezone(timedelta(hours=1))

def item(title, hour, minute=0, impact=5, ai="fallback", title_pl=None, day=28):
    t = datetime(2026, 12, day, hour, minute, tzinfo=W)
    return {"id": ur.item_id({"title": title, "url": ""}), "title_original": title, "title_pl": title_pl or title,
            "impact": impact, "ai": ai, "_published": t, "published_at": t.isoformat()}

CUBA = [
    "Nasdaq 100 Futures Drop Nearly 1.5% After US Launches Military Strike on Cuba",
    "Stock Market Today, Dec. 28: Markets Weigh Cuba Strike and Trump’s Chip Bill Reversal as Final Trading Week Begins",
    "US Markets today: Nasdaq Futures down 1%; Nvidia, Anthropic, Micron fall up to 4%; can Cuba tensions spoil Santa Rally?",
    "Stock Market Today: Dow Jones, S&P 500 Futures Fall After Trump Announces US Strike on Cuba— SMCI, RKLB",
    "US stock futures fall as China chip curbs and Cuba strikes unsettle investors",
    "Airline, cruise stocks fall premarket after U.S. attacks Cuba",
    "US Stock Futures Drop as China Curbs, Cuba Strike Hit Sentiment",
    "U.S. Stock Futures Fall After Trump Says U.S. Struck Cuba",
    "US stocks fall as traders weigh Cuba strike",
    "Stock futures fall after U.S. strikes Cuba (SPX)",
    "Hong Kong stocks deepen losses as US strike on Cuba compounds AI chip-curb jitters",
    "The dollar is rising, and U.S. stocks are falling following Trump's statement about a strike on Cuba",
    "Stocks falter on chip worries; US attack on Cuba lifts dollar",
    "Trump Announces Precision U.S. Military Strike on Cuba; Taiwan Index Futures Night Session Turns Negative, Plunging Nearly 500 Points",
]


class StrikeTranslationTest(unittest.TestCase):
    def test_military_phrases_normalised(self):
        cases = {
            "Stock Market Today: Dow Jones, S&P 500 Futures Fall After Trump Announces US Strike on Cuba": "US Attack on Cuba",
            "US stocks fall as traders weigh Cuba strike": "Cuba attack",
            "The dollar is rising following Trump's statement about a strike on Cuba": "attack on Cuba",
            "Israel launches airstrikes on Gaza": "air attacks on Gaza",
            "Pentagon confirms precision strike": "precision attack",
            "U.S. struck Cuba overnight": "attacked Cuba",
        }
        for src, expected in cases.items():
            self.assertTrue(ur.is_military_strike(src), src)
            self.assertIn(expected.lower(), ur.prepare_for_translation(src).lower(), src)

    def test_labor_strikes_untouched(self):
        for src in [
            "Boeing workers go on strike over pay",
            "Port workers strike on US East Coast threatens supply chains",
            "Union announces strike on Monday at Amazon warehouses",
            "General strike hits France, stocks fall",
            "Samsung workers strike in South Korea",
        ]:
            self.assertFalse(ur.is_military_strike(src), src)
            self.assertEqual(ur.prepare_for_translation(src), src)
            self.assertEqual(ur.fix_military_strike_pl(src, "Pracownicy rozpoczynają strajk"), "Pracownicy rozpoczynają strajk")

    def test_polish_strajk_fixed_only_for_military(self):
        self.assertEqual(
            ur.fix_military_strike_pl("US stocks fall as traders weigh Cuba strike",
                                      "Giełdy w USA spadają, gdy inwestorzy rozważają strajk na Kubie"),
            "Giełdy w USA spadają, gdy inwestorzy rozważają atak na Kubie")
        self.assertEqual(
            ur.fix_military_strike_pl("Markets Weigh Cuba Strike", "Rynki grożą strajkiem Kuby"),
            "Rynki grożą atakiem Kuby")
        self.assertEqual(ur.fix_military_strike_pl("Stock futures fall after U.S. strikes Cuba", "atak USA na Kubę"), "atak USA na Kubę")


class SimilarHeadlineTest(unittest.TestCase):
    def test_cuba_headlines_collapse_to_one_preferring_gemini(self):
        news = [item(t, 8 + i % 4, 5 * (i % 12)) for i, t in enumerate(CUBA)]
        news[0]["ai"] = "gemini"
        news[0]["title_pl"] = "Kontrakty na Nasdaq 100 tracą prawie 1,5% po amerykańskim uderzeniu militarnym na Kubę"
        chips = [
            item("Chips Crash Pre-Market: Nvidia, AMD, Micron Slide Up To 5% As Trump Lets China Chip Curbs Become Law", 11, 3),
            item("U.S. stock futures fall as Trump lets China AI chip bill become law", 1, 12),
            item("Asian Stocks Fall as U.S. Chip-Export Curbs Loom", 6, 12),
            item("EXCLUSIVE: Chinese military university seeks Nvidia chips despite US export curbs", 10, 23, impact=4),
            item("Trump Rips Chip Bill, Veers From Taiwan Policy", 11, 24, impact=4),
        ]
        out = ur.cluster_similar_news(news + chips)
        cuba_left = [n for n in out if n in news]
        self.assertEqual(len(cuba_left), 1, [n["title_original"] for n in cuba_left])
        self.assertEqual(cuba_left[0]["ai"], "gemini")
        # różne historie o chipach nie są łączone z Kubą ani między sobą (poza tą samą ustawą)
        titles = [n["title_original"] for n in out]
        self.assertIn(chips[2]["title_original"], titles)
        self.assertIn(chips[3]["title_original"], titles)
        self.assertIn(chips[4]["title_original"], titles)
        self.assertEqual(sum(1 for c in chips[:2] if c["title_original"] in titles), 1)

    def test_different_places_not_merged(self):
        self.assertFalse(ur.same_event("US strikes Cuba", "Israel strikes Gaza"))
        self.assertFalse(ur.same_event("US strikes Cuba", "Chips Crash: Nvidia slides as China chip curbs become law"))

    def test_outside_time_window_not_merged(self):
        a = item("US stocks fall as traders weigh Cuba strike", 10)
        b = item("Stock futures fall after U.S. strikes Cuba", 11, day=26)
        self.assertEqual(len(ur.cluster_similar_news([a, b])), 2)


class SummaryRefreshTest(unittest.TestCase):
    def test_morning_run_refreshes_summary_scheduled_previous_evening(self):
        import os, tempfile, json
        tmp = Path(tempfile.mkdtemp())
        state = tmp / "notify_state.json"
        state.write_text(json.dumps({"summary_sent": {}, "reminders_sent": {},
                                     "summary_sched": {"2026-12-28": {"seq": "us100s20261228", "deliver_at": "2026-12-28T14:15:00+00:00",
                                                                     "updated_at": "2026-12-27T22:32:36+00:00"}},
                                     "reminders_sched": {}}))
        old_state, old_sync = ta.STATE_PATH, ta.sync_from_remote
        old_topic = os.environ.pop("NTFY_TOPIC", None)
        try:
            ta.STATE_PATH = state
            ta.sync_from_remote = lambda: None
            now = datetime(2026, 12, 28, 9, 0, tzinfo=W).astimezone(timezone.utc)  # 09:00 PL, ponad 3 h przed 15:15
            p = ta.Planner(now, dry=True)
            p.handle_summary({})
            self.assertTrue(any("odśwież zaplanowane podsumowanie" in a for a in p.actions), p.actions)
        finally:
            ta.STATE_PATH, ta.sync_from_remote = old_state, old_sync
            if old_topic is not None:
                os.environ["NTFY_TOPIC"] = old_topic


if __name__ == "__main__":
    unittest.main()
