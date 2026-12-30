import unittest
from datetime import datetime, timedelta

import macro_release as m
import update_radar as u


class MacroReleaseTests(unittest.TestCase):
    def setUp(self):
        self.release = datetime.fromisoformat("2026-12-30T20:00:00+01:00")
        self.cal = {"events": [{
            "id": "minutes", "title_pl": "Protokół z posiedzenia Fed (FOMC)",
            "time_utc": "2026-12-30T19:00:00+00:00", "hour_pl": "20:00",
            "importance": "wysoka",
        }]}

    def item(self, sec, title, source="FinancialJuice", pl=""):
        return {
            "id": u.item_id({"title": title, "url": ""}),
            "title_original": title, "title_pl": pl,
            "source": source, "url": "",
            "_published": self.release + timedelta(seconds=sec),
            "published_at": (self.release + timedelta(seconds=sec)).isoformat(timespec="minutes"),
        }

    def headlines(self):
        return [
            self.item(0, "Minutes of the Federal Open Market Committee, December 8-9, 2026",
                      "Federal Reserve", "Protokół posiedzenia Federalnego Komitetu Otwartego Rynku"),
            self.item(1, "Fed Minutes Show All Officials Supported December Rate Hike",
                      "Google News / Bloomberg", "Protokół Fed pokazuje, że wszyscy poparli podwyżkę stóp"),
            self.item(24, "Fed Minutes: All participants supported a 25-basis-point rate hike",
                      pl="Protokół Fed: Wszyscy uczestnicy poparli podwyżkę stóp o 25 punktów bazowych"),
            self.item(51, "Fed Minutes: A couple of participants judged that rate hikes greater than 25 basis points might become appropriate if inflation failed to show convincing progress to 2%",
                      pl="Protokół Fed: Kilku uczestników dopuściło większe podwyżki stóp"),
            self.item(103, "Fed Minutes: Most participants assessed progress toward the 2% inflation goal had stalled",
                      pl="Protokół Fed: Większość uczestników oceniła, że postęp w kierunku celu inflacyjnego 2% utknął"),
        ]

    def test_countdown_before_at_and_after_release(self):
        before = self.release - timedelta(minutes=14)
        reminders = u.macro_reminder_items(self.cal, before)
        self.assertEqual(len(reminders), 1)
        self.assertEqual(reminders[0]["title_pl"], "Za 14 min (20:00): Protokół z posiedzenia Fed (FOMC)")
        legacy = {k: v for k, v in reminders[0].items() if k != "event_time"}
        ordinary = {"id": "news", "title_pl": "Wiadomość"}
        for now in (self.release, self.release + timedelta(seconds=1), self.release + timedelta(minutes=12)):
            self.assertEqual(u.macro_reminder_items(self.cal, now), [])
            self.assertEqual(u.refresh_macro_countdowns([legacy, ordinary], self.cal, now), [ordinary])
        refreshed = u.refresh_macro_countdowns([legacy, ordinary], self.cal, self.release - timedelta(minutes=5))
        self.assertEqual(len(refreshed), 2)
        self.assertTrue(refreshed[0]["title_pl"].startswith("Za 5 min"))

    def test_first_substantive_wire_headline_is_restored_and_pinned(self):
        hs = self.headlines()
        now = self.release + timedelta(minutes=15)
        news = [dict(h) for h in hs[3:]]
        out = u.restore_first_release_headlines(news, hs, [], self.cal, now)
        ids = [n["id"] for n in out]
        self.assertIn(hs[2]["id"], ids)
        first = next(n for n in out if n["id"] == hs[2]["id"])
        self.assertEqual(first["release_published_at"], "2026-12-30T20:00:24+01:00")
        limited = u.limit_news([dict(h) for h in hs[3:]] + [first], now, limit=2)
        self.assertIn(first["id"], [n["id"] for n in limited])
        # Po zniknięciu z RSS zostaje ta sama pierwsza depesza z poprzedniej listy.
        saved = {k: v for k, v in first.items() if not k.startswith("_")}
        later = {k: v for k, v in hs[3].items() if not k.startswith("_")}
        again = u.restore_first_release_headlines([later], [], [later, saved], self.cal, now)
        self.assertIn(first["id"], [n["id"] for n in again])

    def test_analysis_quotes_verified_content_for_60_minutes(self):
        hs = self.headlines()
        base = {"text_pl": "(20:15) BRAK PRZEWAGI. Rynek jest w konsolidacji."}
        def usable(h):
            return bool(h.get("title_pl"))
        c = m.content_for_analysis(self.cal, hs, self.release + timedelta(minutes=15), usable)
        self.assertEqual(c["headline_id"], hs[4]["id"])
        a = m.add_release_sentence(base, c)
        self.assertTrue(a["text_pl"].startswith("(20:15) BRAK PRZEWAGI."))
        self.assertIn("według FinancialJuice", a["text_pl"])
        self.assertIn(hs[4]["title_pl"], a["text_pl"])
        self.assertEqual(m.add_release_sentence(a, c), a)
        self.assertIsNotNone(m.content_for_analysis(self.cal, hs, self.release + timedelta(minutes=60), usable))
        expired = m.content_for_analysis(self.cal, hs, self.release + timedelta(minutes=60, seconds=1), usable)
        self.assertIsNone(expired)
        self.assertEqual(m.add_release_sentence(a, expired), base)

    def test_no_unverified_preview_or_untranslated_content(self):
        now = self.release + timedelta(minutes=10)
        items = [
            self.item(-60, "Fed Minutes: Most participants assessed progress toward the 2% inflation goal had stalled", pl="Przed publikacją"),
            self.item(20, "Fed Minutes: Most participants assessed progress toward the 2% inflation goal had stalled", pl=""),
            self.item(30, "Fed Minutes: Most participants supported keeping interest rates unchanged", source="Google News / Blog", pl="Protokół Fed: większość uczestników poparła utrzymanie stóp"),
            self.item(40, "What to expect from Fed Minutes this week", pl="Czego oczekiwać po protokole Fed"),
        ]
        self.assertIsNone(m.content_for_analysis(self.cal, items, now, lambda h: bool(h.get("title_pl"))))


if __name__ == "__main__":
    unittest.main()
