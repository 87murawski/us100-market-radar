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
        p = mock.patch.object(nr, "scheduled_fed", return_value=False)
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        nr.reset({}, NOW, enabled=False)

    def official(self, date="Wed, 09 Dec 2026 19:00:00 GMT"):
        return (f"<rss><channel><item><title>Federal Reserve issues FOMC statement</title>"
                f"<pubDate>{date}</pubDate></item></channel></rss>").encode()

    def page(self, title, date):
        return (f'<html><head><meta property="og:title" content="{escape(title, {chr(34): "&quot;"})}">'
                f'<meta property="article:published_time" content="{date}"></head></html>').encode()

    def test_old_republished_article_removed_and_blocked_on_phone(self):
        old = item()
        calls = []
        def get(url, timeout=20):
            calls.append(url)
            self.assertEqual(nr.FED_FEED, url)
            return self.official()
        data = rss([(OLD, "ABC News - Breaking News, Latest News and Videos", "Wed, 16 Sep 2026 07:00:00 GMT")])
        self.assertIsNotNone(nr.find_original(old, data))
        with mock.patch.object(u, "http_get", side_effect=get):
            self.assertEqual([], nr.filter_items(u, [old], NOW))
            self.assertEqual([], nr.filter_items(u, [old], NOW))
        self.assertEqual([nr.FED_FEED], calls)
        records = nr.add_phone_suppressions({}, [], [], NOW)
        bounded = phone_suppression.bound(records, NOW, [])
        self.assertIn(OLD.lower(), bounded)
        self.assertIn((OLD + " - ABC News").lower(), bounded)
        nr.reset({"meta": {"republication_checks": nr.export()}}, NOW + timedelta(minutes=5))
        with mock.patch.object(u, "http_get", return_value=self.official()):
            self.assertEqual([], nr.filter_items(u, [old], NOW + timedelta(minutes=5)))

        # Nowa decyzja Fed przywraca ten sam typ wiadomości.
        nr.reset({"meta": {"republication_checks": nr.export()}}, NOW + timedelta(minutes=10))
        with mock.patch.object(u, "http_get", return_value=self.official("Sat, 02 Jan 2027 12:00:00 GMT")):
            self.assertEqual([old], nr.filter_items(u, [old], NOW + timedelta(minutes=10)))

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
        with mock.patch.object(u, "http_get", return_value=self.page(fresh["title_original"], "2027-01-02T10:00:00+0000")):
            self.assertEqual([fresh], nr.filter_items(u, [fresh], NOW))
        unrelated = self.page("A completely different article about European markets", "2026-09-16T10:00:00Z")
        self.assertIsNone(nr.page_original(fresh, unrelated))

    def test_publisher_date_removes_old_direct_article(self):
        import json
        n = item("United States imposes new tariffs on imported European vehicles", "CNBC Top News")
        data = ('<script type="application/ld+json">' + json.dumps({
            "@graph": [{"@type": "NewsArticle", "headline": n["title_original"],
                        "datePublished": "2026-10-01T10:00:00Z"}]}) + '</script>').encode()
        with mock.patch.object(u, "http_get", return_value=data):
            self.assertEqual([], nr.filter_items(u, [n], NOW))

    def test_phone_only_fed_news_and_no_extra_google_requests(self):
        old = {"title": OLD + " - ABC News", "source": "Google News Fed",
               "published": NOW, "url": "https://news.google.com/rss/articles/example"}
        other = {"title_original": "United States imposes new tariffs on imported European vehicles",
                 "source": "Google News Nasdaq / CNBC", "published_at": NOW.isoformat(),
                 "url": "https://news.google.com/rss/articles/other"}
        with mock.patch.object(u, "http_get", side_effect=AssertionError("unexpected request")):
            self.assertEqual([other], nr.filter_items(u, [other], NOW))
        with mock.patch.object(u, "http_get", return_value=self.official()) as get:
            nr.check_phone_fed(u, [old, other], NOW)
            get.assert_called_once()
        records = nr.add_phone_suppressions({}, [old, other], [], NOW)
        self.assertIn(old["title"], records)
        self.assertNotIn(other["title_original"], records)

    def test_fed_predictions_and_emergency_news_kept(self):
        for t in [
            "Will the Fed raise interest rates this year?",
            "Fed officials say central bank could cut interest rates soon",
            "Federal Reserve cuts interest rates in emergency meeting",
            "Traders expect the Federal Reserve to cut interest rates",
        ]:
            self.assertFalse(nr.fed_decision(item(t, "CNBC")), t)
        nr.reset({}, NOW)
        with mock.patch.object(u, "http_get", side_effect=RuntimeError("offline")):
            n = item()
            self.assertEqual([n], nr.filter_items(u, [n], NOW))

    def test_known_important_headlines_translate_without_network(self):
        for t in [
            "US Drops Its Biggest Non-Nuclear Bomb in Escalating Iran War",
            "US military drops 'mother of all bombs' on IRGC-held Iranian island",
            "US Launches Missile and Drone Strikes in Iran, Trump Says",
        ]:
            with mock.patch.object(u, "http_get", side_effect=AssertionError("unexpected request")):
                out = u.ensure_published_polish([{"title_original": t}])
            self.assertEqual(1, len(out), t)
            self.assertTrue(u._valid_translation(t, out[0]["title_pl"]), out)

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
