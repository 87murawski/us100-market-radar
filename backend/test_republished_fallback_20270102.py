import copy
import unittest
from datetime import datetime, timezone, timedelta
from unittest import mock
from xml.sax.saxutils import escape

import update_radar as u
import news_republished as nr
import phone_suppression
import impact_scale

NOW = datetime(2027, 1, 2, 12, 50, tzinfo=timezone.utc)
OLD = "Federal Reserve raises interest rates for the 1st time since 2023"

def rss(rows):
    body = "".join(
        f"<item><title>{escape(t)} - {escape(src)}</title><link>https://example.com/{i}</link>"
        f"<pubDate>{d}</pubDate><source>{escape(src)}</source></item>"
        for i, (t, src, d) in enumerate(rows))
    return f"<rss><channel>{body}</channel></rss>".encode()

def item(title=OLD + " - ABC News",
         source="Google News Fed / Breaking News, Latest News and Videos",
         when=NOW):
    return {"id": "x", "title_original": title, "source": source,
            "published_at": when.isoformat(), "_published": when,
            "title_pl": "Polski nagłówek", "url": "https://example.com/x"}

class RepublishedTests(unittest.TestCase):
    def setUp(self):
        nr.reset({}, NOW)

    def tearDown(self):
        nr.reset({}, NOW, enabled=False)

    def test_old_republished_article_removed_and_blocked_on_phone(self):
        old = item()
        data = rss([(OLD, "ABC News - Breaking News, Latest News and Videos", "Wed, 16 Sep 2026 07:00:00 GMT")])
        with mock.patch.object(u, "http_get", return_value=data):
            self.assertEqual([], nr.filter_items(u, [old], NOW))
        records = nr.add_phone_suppressions({}, [], [], NOW)
        bounded = phone_suppression.bound(records, NOW, [])
        self.assertIn(OLD.lower(), bounded)
        self.assertIn((OLD + " - ABC News").lower(), bounded)
        nr.reset({"meta": {"republication_checks": nr.export()}}, NOW + timedelta(minutes=5))
        with mock.patch.object(u, "http_get", side_effect=AssertionError("cache expected")):
            self.assertEqual([], nr.filter_items(u, [old], NOW + timedelta(minutes=5)))

    def test_recent_similar_and_unrelated_news_kept(self):
        fresh = item("United States imposes new tariffs on imported European vehicles", "CNBC Top News")
        cases = [
            (fresh["title_original"], "CNBC", "Sat, 02 Jan 2027 10:00:00 GMT"),
            (OLD + " explained by analysts", "ABC News", "Wed, 16 Sep 2026 07:00:00 GMT"),
            ("", "ABC News", "Wed, 16 Sep 2026 07:00:00 GMT"),
        ]
        data = rss(cases)
        self.assertIsNone(nr.find_original(fresh, data))
        self.assertIsNone(nr.find_original(item(), data))
        other = rss([(OLD, "Unrelated Publisher", "Wed, 16 Sep 2026 07:00:00 GMT")])
        self.assertIsNone(nr.find_original(item(), other))
        with mock.patch.object(u, "http_get", return_value=data):
            self.assertEqual([fresh], nr.filter_items(u, [fresh], NOW))

    def test_network_failure_keeps_breaking_news(self):
        n = item("The US and Israel launch new joint strikes on Iran", "CNBC Top News")
        with mock.patch.object(u, "http_get", side_effect=RuntimeError("offline")):
            self.assertEqual([n], nr.filter_items(u, [n], NOW))

    def test_closed_financialjuice_uses_fallback_and_recovers(self):
        closed = (b'<rss><channel><item><title>FinancialJuice: This RSS feed has closed. Use the FinancialJuice API instead</title>'
                  b'<link>https://www.financialjuice.com/developers</link><pubDate>Thu, 31 Dec 2026 12:00:00 GMT</pubDate></item></channel></rss>')
        important = "The US and Israel launch new joint strikes on Iran"
        minor = "Burnham holds Iran meeting as UK government evacuates diplomats"

        def plain(title):
            return (f"<rss><channel><item><title>{escape(title)}</title><link>https://example.com/{abs(hash(title))}</link>"
                    f"<pubDate>Sat, 02 Jan 2027 12:00:00 GMT</pubDate></item></channel></rss>").encode()

        primary = [("FinancialJuice", "https://primary.test")]
        fallback = [("CNBC World", "https://fallback.test")]
        responses = {"https://primary.test": closed, "https://fallback.test": plain(important)}
        with mock.patch.object(u, "RSS_FEEDS", primary), mock.patch.object(u, "FALLBACK_NEWS_FEEDS", fallback), \
             mock.patch.object(u, "now_utc", return_value=NOW), \
             mock.patch.object(u, "http_get", side_effect=lambda url, timeout=20: responses[url]):
            news, status = u.fetch_news()
            self.assertEqual([important], [n["title"] for n in news])
            self.assertIn("FinancialJuice: 0 (RSS zamknięty; źródła zastępcze aktywne)", status)
            self.assertFalse(any("closed" in str(x.get("title", "")).lower() for x in news))

            responses["https://fallback.test"] = plain(minor)
            news, status = u.fetch_news()
            self.assertEqual([], news)

            del responses["https://fallback.test"]
            news, status = u.fetch_news()
            self.assertTrue(any(s.startswith("FinancialJuice: BLAD") for s in status))

            responses["https://primary.test"] = plain(important)
            news, status = u.fetch_news()
            self.assertEqual(["FinancialJuice: 1"], status)
            self.assertEqual("FinancialJuice", news[0]["source"])

    def test_direct_military_escalation(self):
        for t in [
            "US Drops Its Biggest Non-Nuclear Bomb in Escalating Iran War",
            "US Launches Missile and Drone Strikes in Iran, Trump Says",
            "US military drops 'mother of all bombs' on IRGC-held Iranian island",
        ]:
            self.assertEqual((5, "poważny atak wojskowy"), impact_scale.base_score({"title_original": t}), t)
        for t in [
            "US could launch missile and drone strikes on Iran",
            "US drops tariffs on China",
            "Flights across the Middle East disrupted after U.S. and Israel resume Iran strikes",
        ]:
            self.assertNotEqual("poważny atak wojskowy", impact_scale.base_score({"title_original": t})[1], t)

if __name__ == "__main__":
    unittest.main()
