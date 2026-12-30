import copy
import json
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as ur
import analysis_concrete as ac
import calendar_feed as cf

NOW = datetime(2026, 12, 30, 19, 0, tzinfo=ur.WARSAW)
FRESH = "Nvidia shares fall 4% after export restrictions on China"
CPI = "US CPI m/m Actual 0.4% (Forecast 0.3%, Previous 0.2%)"
RALLY = "AI Stocks Rally at US Market Open; Cybersecurity Names Lead Gains as CrowdStrike Jumps 3.67%"


def item(title=FRESH, age=2, source="FinancialJuice", ident=None):
    pub = NOW - timedelta(minutes=age)
    ident = ident or ur.item_id({"title": title, "url": ""})
    c = ur.news_filter.classify(title)
    return {
        "id": ident, "title_original": title, "title_pl": title,
        "summary_pl": "Informacja rynkowa.", "source": source,
        "url": "https://example.com/" + ident,
        "published_at": pub.isoformat(timespec="minutes"), "_published": pub,
        "impact": 4, "category": "WAŻNE", "direction": c.get("direction", "NEUTRALNY"),
        "time_pl": pub.strftime("%H:%M"), "ai": "fallback",
    }


class PushQualityTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.docs = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        for name, fn in {
            "DOCS": "", "RADAR_PATH": "radar.json", "SEEN_PATH": "seen_ids.json",
            "HISTORY_PATH": "history.json", "INDEX_PATH": "index.html"
        }.items():
            self.stack.enter_context(mock.patch.object(ur, name, self.docs / fn if fn else self.docs))
        self.stack.enter_context(mock.patch.object(ur, "now_utc", return_value=NOW))
        self.stack.enter_context(mock.patch.dict(os.environ, {
            "GITHUB_ACTIONS": "false", "RADAR_DRY_RUN": "0", "NTFY_TOPIC": "test-topic",
            "GEMINI_API_KEY": "", "RADAR_MIN_GAP_SEC": "0"}))
        self.stack.enter_context(mock.patch.object(ur, "_PUSH_CONTEXT", None))
        self.stack.enter_context(mock.patch.object(ur, "_PUSH_SENT_PROCESS", []))
        self.stack.enter_context(mock.patch.object(ur, "log", lambda *a: None))
        resp = mock.MagicMock()
        resp.__enter__.return_value.status = 200
        self.net = self.stack.enter_context(mock.patch.object(ur.urllib.request, "urlopen", return_value=resp))

    def save(self, name, data):
        (self.docs / name).write_text(json.dumps(data), encoding="utf-8")

    def test_fresh_item_is_sent_once(self):
        n = item()
        self.assertTrue(ur.send_ntfy("test-topic", n))
        self.assertFalse(ur.send_ntfy("test-topic", n))
        self.assertEqual(1, self.net.call_count)

    def test_stale_item_not_pushed(self):
        self.assertFalse(ur.send_ntfy("test-topic", item(age=16)))
        self.assertFalse(ur.send_ntfy("test-topic", item(CPI, age=11)))
        self.assertFalse(ur.send_ntfy("test-topic", item("US Chicago PMI Actual 53.9 (Forecast 56, Previous 57.4)", age=195)))
        missing = item()
        missing.pop("_published")
        missing.pop("published_at")
        self.assertFalse(ur.send_ntfy("test-topic", missing))
        undated = item()
        undated["published_missing"] = True
        self.assertFalse(ur.send_ntfy("test-topic", undated))
        self.net.assert_not_called()

    def test_time_limits(self):
        self.assertEqual("", ur.push_block_reason(item(age=15), NOW))
        self.assertEqual("", ur.push_block_reason(item(CPI, age=10), NOW))
        self.assertTrue(ur.push_block_reason(item(CPI, age=11), NOW))

    def test_macro_uses_calendar_release_time(self):
        self.save("calendar.json", {"events": [{
            "title_pl": "Chicago PMI",
            "time_utc": (NOW - timedelta(minutes=12)).isoformat()}]})
        n = item("US Chicago PMI Actual 53.9 (Forecast 56, Previous 57.4)", age=2)
        self.assertFalse(ur.send_ntfy("test-topic", n))
        self.net.assert_not_called()

    def test_rescored_and_backfilled_items_not_pushed(self):
        n = item()
        old = dict(ur._push_compact(n), impact=3)
        self.save("radar.json", {"news": [old]})
        self.assertFalse(ur.send_ntfy("test-topic", n))
        self.save("radar.json", {"news": []})
        self.save("history.json", {"items": [old]})
        self.assertFalse(ur.send_ntfy("test-topic", n))
        self.save("history.json", {"items": []})
        self.save("seen_ids.json", {"seen": {n["id"]: NOW.isoformat()}})
        self.assertFalse(ur.send_ntfy("test-topic", n))
        self.save("seen_ids.json", {})
        for flag in ("backfilled", "rescored", "no_push"):
            self.assertFalse(ur.send_ntfy("test-topic", dict(n, **{flag: True})))
        self.net.assert_not_called()

    def test_previously_pushed_title_variant_not_pushed(self):
        old = item()
        self.save("seen_ids.json", {"notified_events": [{
            "id": old["id"], "title": FRESH, "at": NOW.isoformat()}]})
        variant = item("BREAKING: " + FRESH + "!", ident="different-id")
        self.assertFalse(ur.send_ntfy("test-topic", variant))
        self.net.assert_not_called()

    def test_remote_state_blocks_duplicate(self):
        n = item()
        remote_seen = {"notified_events": [{"id": n["id"], "title": FRESH, "at": NOW.isoformat()}]}
        def fake_run(args, **kwargs):
            r = mock.Mock()
            if args[1] == "show":
                payload = remote_seen if args[2].endswith("seen_ids.json") else {}
                r.stdout = json.dumps(payload)
            return r
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}), mock.patch("subprocess.run", side_effect=fake_run):
            self.assertFalse(ur.send_ntfy("test-topic", n))
        self.net.assert_not_called()

    def test_aggregator_cap(self):
        state = {"day_pct": 0.0, "move30_pct": 0.0}
        for source in ("Google News Big Tech", "Google News Nasdaq / Newsweek", "BigGo Finance"):
            n = item(source=source)
            ur.apply_news_quality([n], NOW, state)
            self.assertEqual(3, n["impact"])
            self.assertNotEqual("WAŻNE", n["category"])
        direct = item(source="FinancialJuice")
        ur.apply_news_quality([direct], NOW, state)
        self.assertEqual(4, direct["impact"])
        confirmed = item(source="Google News Big Tech / BigGo Finance")
        wire = item(source="Google News Nasdaq / Reuters")
        ur.apply_news_quality([confirmed], NOW, state, [wire])
        self.assertEqual(4, confirmed["impact"])
        self.assertEqual("Reuters", confirmed["corroborated_by"])

    def test_unrelated_wire_in_same_category_does_not_corroborate(self):
        n = item("One of China’s budding Nvidia challengers debuts a new AI training chip just days before new U.S. export controls take effect",
                 source="Google News Big Tech / Fortune")
        n["corroborated_by"] = "FinancialJuice"
        wire = item("Oracle's loan comes from Broadcom, OpenAI's partner in developing AI chip Jalapeno - The Information")
        ur.apply_news_quality([n], NOW, {"day_pct": 0, "move30_pct": 0}, [wire])
        self.assertEqual(3, n["impact"])
        self.assertNotIn("corroborated_by", n)

    def test_generic_rally_capped_and_consistent_with_market(self):
        title = "AI Stocks Rally as Investors Weigh Technology Outlook"
        for state in ({"day_pct": -0.76, "move30_pct": 0.1},
                      {"day_pct": 0.1, "move30_pct": -0.1}):
            n = item(title, source="FinancialJuice")
            n["direction"] = "WZROSTOWY"
            ur.apply_news_quality([n], NOW, state)
            self.assertEqual(3, n["impact"])
            self.assertEqual("NEUTRALNY", n["direction"])
            self.assertEqual("NEUTRALNA", n["sentiment_pl"])
            self.assertIsNone(ac._headline_bucket(n))
        n = item(title)
        n["direction"] = "WZROSTOWY"
        ur.apply_news_quality([n], NOW, {"day_pct": 0.5, "move30_pct": 0.1})
        self.assertEqual(3, n["impact"])
        self.assertEqual("WZROSTOWY", n["direction"])

    def test_both_1635_variants_corrected(self):
        a = item(RALLY, source="Google News Big Tech / BigGo Finance", ident=ur.TARGET_1635_ID)
        b = item("Akcje AI rosną na otwarciu sesji w USA", source="Google News Big Tech / BigGo Finance", ident="other")
        for n in (a, b):
            n["_published"] = NOW.replace(hour=16, minute=35)
            n["published_at"] = n["_published"].isoformat()
            n["direction"] = "WZROSTOWY"
        ur.apply_news_quality([a, b], NOW, {"day_pct": -0.8, "move30_pct": -0.2})
        for n in (a, b):
            self.assertEqual(3, n["impact"])
            self.assertEqual("NEUTRALNA", n["sentiment_pl"])
            self.assertTrue(n["no_push"])
            self.assertTrue(ur._history_record(n)["stale_duplicate_push"])
        hist_a = ur._history_record(a)
        ur.apply_news_quality([hist_a], NOW, None, historical=True)
        self.assertEqual(a["summary_pl"], hist_a["summary_pl"])

    def run_pipeline(self, items, now=NOW):
        raw = []
        for n in items:
            raw.append({"source": n["source"], "title": n["title_original"], "url": n["url"],
                        "desc": "", "published": n["_published"], "id": n["id"],
                        "relevance": 5, "age_h": 0})
        import timed_alerts
        with ExitStack() as st:
            st.enter_context(mock.patch.object(ur, "now_utc", return_value=now))
            st.enter_context(mock.patch.object(ur, "fetch_news", side_effect=lambda: (copy.deepcopy(raw), ["FinancialJuice: 1"])))
            st.enter_context(mock.patch.object(ur, "fetch_market", side_effect=RuntimeError("offline test")))
            st.enter_context(mock.patch.object(ur, "http_get", side_effect=RuntimeError("offline test")))
            st.enter_context(mock.patch.object(ur, "translate_to_polish", side_effect=lambda x: (self.real_translate(x) if getattr(self, "real_translation", False) else ( "Wiadomość rynkowa nr " + __import__("hashlib").sha1(x.encode()).hexdigest()[:12] + " dla inwestorów"))))
            st.enter_context(mock.patch.object(cf, "build_calendar", return_value={"events": []}))
            st.enter_context(mock.patch.object(timed_alerts, "process", return_value=None))
            st.enter_context(mock.patch.object(ur, "_git_seed_news", return_value=[]))
            self.assertEqual(0, ur.main())
        return json.loads((self.docs / "radar.json").read_text())

    def test_pipeline_only_sends_new_fresh_news(self):
        self.save("seen_ids.json", {"initialized": True, "seen": {}, "notified": {}})
        previous = item(FRESH, age=4)
        previous["impact"] = 3
        previous.pop("_published")
        self.save("radar.json", {"news": [previous], "updated_at": (NOW - timedelta(minutes=3)).isoformat()})
        stale = item("Trump announces new tariffs on European cars", age=40)
        fresh = item("Apple agrees to acquire cybersecurity company for billions", age=2, source="CNBC")
        agg = item("Microsoft announces major cloud outage affecting customers worldwide", age=2,
                   source="Google News Big Tech / BigGo Finance")
        fresh["impact"] = 4
        radar = self.run_pipeline([dict(previous, _published=ur._push_dt(previous["published_at"])), stale, fresh, agg])
        sent = radar["meta"]["push_sent"]
        titles = {n["title_original"]: n for n in radar["news"]}
        self.assertNotIn(stale["title_pl"], sent)
        self.assertNotIn(FRESH, sent)
        self.assertNotIn(agg["title_pl"], sent)
        if agg["title_original"] in titles:
            self.assertLessEqual(titles[agg["title_original"]]["impact"], 3)
        # Następny przebieg niczego nie powtarza.
        before = self.net.call_count
        again = self.run_pipeline([dict(previous, _published=ur._push_dt(previous["published_at"])), stale, fresh, agg],
                                  NOW + timedelta(minutes=3))
        self.assertEqual([], again["meta"]["push_sent"])
        self.assertEqual(before, self.net.call_count)

    def test_pipeline_sends_fresh_important_news(self):
        self.save("seen_ids.json", {"initialized": True, "seen": {}, "notified": {}})
        n = item(FRESH, age=2)
        radar = self.run_pipeline([n])
        self.assertEqual(1, len(radar["meta"]["push_sent"]))
        self.assertEqual(1, self.net.call_count)
        again = self.run_pipeline([n], NOW + timedelta(minutes=3))
        self.assertEqual([], again["meta"]["push_sent"])
        self.assertEqual(1, self.net.call_count)


if __name__ == "__main__":
    unittest.main()
