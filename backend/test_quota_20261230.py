import io
import sys
import unittest
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as ur
import analysis_concrete as ac


def at(h, m):
    return datetime(2026, 12, 30, h, m, tzinfo=ur.WARSAW)


class QuotaTests(unittest.TestCase):
    def setUp(self):
        ur._GEMINI_LIMITS.clear()

    def tearDown(self):
        ur._GEMINI_LIMITS.clear()

    def headline(self, now, title="Nasdaq futures fall after Iran attack", ident="a"):
        return {"id": ident, "title": title, "published": now - timedelta(minutes=5), "source": "CNBC"}

    def state(self, now, minutes=5):
        t = (now - timedelta(minutes=minutes)).isoformat()
        return {"last_success_at": t, "last_attempt_at": t, "last_ok": True, "submitted_news": []}

    def test_seen_headlines_do_not_trigger_ai(self):
        now = at(11, 0)
        it = self.headline(now)
        st = self.state(now, 120)
        st["submitted_news"] = [ur.news_ai_key(it)]
        self.assertFalse(ur.should_refresh_news_ai(st, [it], now))
        changed = dict(it, title=it["title"] + " again")
        self.assertTrue(ur.should_refresh_news_ai(st, [changed], now))

    def test_normal_and_night_intervals(self):
        title = "Federal Reserve publishes meeting minutes"
        day = at(11, 0)
        it = self.headline(day, title)
        self.assertFalse(ur.should_refresh_news_ai(self.state(day, 20), [it], day))
        self.assertTrue(ur.should_refresh_news_ai(self.state(day, 30), [it], day))
        night = at(2, 0)
        it = self.headline(night, title)
        self.assertFalse(ur.should_refresh_news_ai(self.state(night, 30), [it], night))
        self.assertTrue(ur.should_refresh_news_ai(self.state(night, 60), [it], night))

    def test_preentry_refresh_once(self):
        now = at(15, 16)
        st = {"analysis_ai_attempt_at": at(15, 10).isoformat()}
        self.assertTrue(ur.should_refresh_analysis_ai(st, now))
        st["analysis_ai_attempt_at"] = now.isoformat()
        self.assertFalse(ur.should_refresh_analysis_ai(st, at(15, 21)))
        it = self.headline(now, "Federal Reserve publishes meeting minutes")
        self.assertTrue(ur.should_refresh_news_ai(self.state(now, 10), [it], now))

    def test_failure_backoff_applies_before_entry(self):
        now = at(15, 16)
        st = self.state(now, 10)
        st.update(last_ok=False, rate_limited=True)
        self.assertFalse(ur.should_refresh_news_ai(st, [self.headline(now)], now))
        st = self.state(now, 30)
        st.update(last_ok=False, rate_limited=True)
        self.assertTrue(ur.should_refresh_news_ai(st, [self.headline(now)], now))

    def test_429_skips_immediate_retry_and_later_calls(self):
        def limited(*args, **kwargs):
            raise urllib.error.HTTPError(args[0], 429, "limited", {}, io.BytesIO(b"quota"))
        with mock.patch.dict(ur.os.environ, {"GEMINI_MODEL": ""}), \
             mock.patch.object(ur, "http_post_json", side_effect=limited) as post, \
             mock.patch.object(ur.time, "sleep") as sleep:
            result, info = ur.gemini_generate("x", "test")
            self.assertIsNone(result)
            self.assertIn("429", info)
            self.assertEqual(post.call_count, 3)
            result, info = ur.gemini_generate("x", "test")
            self.assertIsNone(result)
            self.assertEqual(post.call_count, 3)
            sleep.assert_not_called()

            later = ur.now_utc() + timedelta(minutes=16)
            with mock.patch.object(ur, "now_utc", return_value=later):
                post.side_effect = None
                post.return_value = {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]}
                result, _ = ur.gemini_generate("x", "test")
                self.assertEqual(result, {"ok": True})


if __name__ == "__main__":
    unittest.main()
