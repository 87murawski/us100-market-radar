import csv
import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as ur

W = ZoneInfo("Europe/Warsaw")
FIX = Path(__file__).resolve().parent / "testdata_nq_5m.csv"


def load():
    rows = []
    with open(FIX) as f:
        for r in csv.DictReader(f):
            rows.append(({"t": int(r["t"]), "o": float(r["o"]), "h": float(r["h"]), "l": float(r["l"]), "c": float(r["c"])}, r["state"]))
    return rows


def state_at(rows, i):
    bars = [b for b, _ in rows[: i + 1]]
    closed = ur.move_closed_only(bars, bars[-1]["t"] + 300)
    m = ur.compute_move_now(closed)
    return m["status"] if m else None


def find(rows, day, hour, minute):
    for i, (b, _) in enumerate(rows):
        d = datetime.fromtimestamp(b["t"], W)
        if d.day == day and d.month == 12 and d.hour == hour and d.minute == minute:
            return i
    raise AssertionError(f"brak świecy {day} {hour}:{minute}")


class MoveNowTest(unittest.TestCase):
    def test_fixture_states_reproducible(self):
        rows = load()
        for i, (_, exp) in enumerate(rows):
            if exp:
                self.assertEqual(exp, state_at(rows, i), i)

    def test_today(self):
        rows = load()
        for hm in [(8, 30), (8, 50), (9, 0), (9, 20)]:
            self.assertEqual("SPADKOWY", state_at(rows, find(rows, 28, *hm)), hm)
        for hm in [(9, 45), (10, 30), (11, 0), (11, 30), (12, 0), (12, 30), (12, 55), (13, 5)]:
            self.assertEqual("KONSOLIDACJA", state_at(rows, find(rows, 28, *hm)), hm)

    def test_other_days_all_states(self):
        rows = load()
        seen = set()
        for i, (b, _) in enumerate(rows):
            if datetime.fromtimestamp(b["t"], W).day in (22, 23, 24):
                seen.add(state_at(rows, i))
        self.assertTrue({"WZROSTOWY", "SPADKOWY", "KONSOLIDACJA"} <= seen, seen)

    def test_forming_candle_ignored(self):
        rows = load()
        i = find(rows, 28, 12, 50)
        bars = [b for b, _ in rows[: i + 1]]
        before = ur.compute_move_now(ur.move_closed_only(bars, bars[-1]["t"] + 300))
        forming = {"t": bars[-1]["t"] + 300, "o": bars[-1]["c"], "h": bars[-1]["c"], "l": 27000.0, "c": 27000.0}
        during = ur.compute_move_now(ur.move_closed_only(bars + [forming], forming["t"] + 60))
        self.assertEqual(before["status"], during["status"])
        self.assertEqual(before["bar_ts"], during["bar_ts"])

    def test_synthetic(self):
        t0 = 1798000200 - 1798000200 % 300
        up = [{"t": t0 + k * 300, "o": 27000 + k * 12, "h": 27000 + k * 12 + 14, "l": 27000 + k * 12 - 3, "c": 27000 + k * 12 + 11} for k in range(40)]
        self.assertEqual("WZROSTOWY", ur.compute_move_now(up)["status"])
        down = [{"t": t0 + k * 300, "o": 28000 - k * 12, "h": 28000 - k * 12 + 3, "l": 28000 - k * 12 - 14, "c": 28000 - k * 12 - 11} for k in range(40)]
        self.assertEqual("SPADKOWY", ur.compute_move_now(down)["status"])
        flat = []
        for k in range(40):
            o = 28000 + (0 if k % 2 == 0 else 15)
            c = 28000 + (15 if k % 2 == 0 else 0)
            flat.append({"t": t0 + k * 300, "o": o, "h": max(o, c) + 4, "l": min(o, c) - 4, "c": c})
        self.assertEqual("KONSOLIDACJA", ur.compute_move_now(flat)["status"])
        self.assertIsNone(ur.compute_move_now(flat[:5]))
        bars = list(flat)
        for c in (28060, 28095, 28130):
            o = bars[-1]["c"]
            bars.append({"t": bars[-1]["t"] + 300, "o": o, "h": c + 3, "l": o - 3, "c": c})
        self.assertEqual("WZROSTOWY", ur.compute_move_now(bars)["status"])


if __name__ == "__main__":
    unittest.main()
