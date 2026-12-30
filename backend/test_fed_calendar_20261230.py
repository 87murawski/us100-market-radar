import sys
import unittest
from contextlib import ExitStack
from datetime import date, datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import calendar_feed as cf
import update_radar as ur
import analysis_concrete as ac
import timed_alerts as ta

DEC = "Decyzja Fed w sprawie stóp procentowych"
PRESS = "Konferencja prasowa Fed"
MIN = "Protokół z posiedzenia Fed (FOMC)"
PAGE = (Path(__file__).resolve().parent / "testdata_fomc_20261230.txt").read_text(encoding="utf-8")


class FedCalendarTests(unittest.TestCase):
    def setUp(self):
        self.ev = cf.parse_fed_calendar(PAGE)

    def days(self, title, year):
        return [e["date"] for e in self.ev if e["title_pl"] == title and e["date"].startswith(str(year))]

    def ff_minutes(self):
        return cf._event(MIN, cf._ny(date(2026, 12, 30), 14, 0), "wysoka", "Forex Factory", key=MIN)

    def test_2026_decisions_only_on_second_meeting_day(self):
        expected = ["2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17",
                    "2026-07-29", "2026-09-16", "2026-10-28", "2026-12-09"]
        self.assertEqual(expected, self.days(DEC, 2026))
        self.assertEqual(expected, self.days(PRESS, 2026))

    def test_2026_release_dates_are_minutes(self):
        self.assertEqual(
            ["2026-02-18", "2026-04-08", "2026-05-20", "2026-07-08",
             "2026-08-19", "2026-10-07", "2026-11-18", "2026-12-30"],
            self.days(MIN, 2026))
        today = [(e["title_pl"], e["hour_pl"]) for e in self.ev if e["date"] == "2026-12-30"]
        self.assertEqual([(MIN, "20:00")], today)
        self.assertFalse(any(e["id"] in cf.FALSE_FED_EVENT_IDS for e in self.ev))

    def test_2027_schedule(self):
        expected = ["2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09",
                    "2027-07-28", "2027-09-15", "2027-11-17"]
        # 26-27.10.2027 to posiedzenie strategiczne bez decyzji o stopach.
        self.assertEqual(expected, self.days(DEC, 2027))
        self.assertEqual(expected, self.days(PRESS, 2027))
        self.assertEqual(["2027-02-17", "2027-04-07", "2027-05-19", "2027-06-30",
                          "2027-08-18", "2027-10-06", "2027-12-08"], self.days(MIN, 2027))
        self.assertEqual(["2028-01-26"], self.days(DEC, 2028))

    def test_minutes_deduplicated_with_forex_factory(self):
        with ExitStack() as st:
            st.enter_context(mock.patch.object(cf, "_get", return_value=PAGE.encode()))
            st.enter_context(mock.patch.object(cf, "from_forexfactory", return_value=[self.ff_minutes()]))
            for name in ("from_bea", "from_census", "from_bls_schedule", "weekly_claims", "weekly_eia_crude"):
                st.enter_context(mock.patch.object(cf, name, return_value=[]))
            cal = cf.build_calendar(datetime(2026, 12, 30, 20, 10, tzinfo=cf.WARSAW))
        today = [e for e in cal["events"] if e["date"] == "2026-12-30"]
        self.assertEqual(1, len(today))
        self.assertEqual(MIN, today[0]["title_pl"])
        self.assertEqual("Forex Factory", today[0]["source"])

    def test_saved_false_events_do_not_trigger_reminders(self):
        fake = [
            cf._event(DEC, cf._ny(date(2026, 12, 30), 14, 0), "wysoka", "Rezerwa Federalna", key=DEC),
            cf._event(PRESS, cf._ny(date(2026, 12, 30), 14, 30), "średnia", "Rezerwa Federalna", key=PRESS),
        ]
        cal = {"events": fake + [self.ff_minutes()]}
        fixed, changed = cf.remove_false_fed_events(cal)
        self.assertTrue(changed)
        self.assertEqual([MIN], [e["title_pl"] for e in fixed["events"]])
        at = datetime(2026, 12, 30, 20, 16, tzinfo=cf.WARSAW)
        self.assertEqual([], ur.macro_reminder_items(cal, at))
        planner = ta.Planner.__new__(ta.Planner)
        planner.now = datetime(2026, 12, 30, 19, 40, tzinfo=cf.WARSAW)
        planner.dry = True
        planner.topic = ""
        planner.state = {"reminders_sent": {}, "reminders_sched": {}}
        planner.known = set()
        planner.known_loaded = True
        planner.actions = []
        with mock.patch.object(planner, "save"), mock.patch.object(ta, "log"):
            planner.handle_reminders(cal)
        self.assertNotIn(fake[0]["id"], planner.state["reminders_sched"])
        self.assertIn(self.ff_minutes()["id"], planner.state["reminders_sched"])

    def test_false_press_conference_detected_only_on_that_day(self):
        t = "O 19:32 podano informację, a o 20:30 odbędzie się konferencja prasowa Fed."
        self.assertTrue(ac.false_fed_mention(t, datetime(2026, 12, 30, 20, 5, tzinfo=cf.WARSAW)))
        self.assertFalse(ac.false_fed_mention(t, datetime(2027, 1, 27, 19, 5, tzinfo=cf.WARSAW)))
        self.assertFalse(ac.false_fed_mention("O 20:00 opublikowano protokół z posiedzenia Fed.",
                                              datetime(2026, 12, 30, 20, 5, tzinfo=cf.WARSAW)))


if __name__ == "__main__":
    unittest.main()
