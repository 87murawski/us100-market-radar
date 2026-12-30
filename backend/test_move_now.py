import csv
import json
import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as ur

W = ZoneInfo("Europe/Warsaw")
HERE = Path(__file__).resolve().parent


def load_1m():
    rows = []
    with open(HERE / "testdata_qqq_1m_20261228.csv") as f:
        for r in csv.DictReader(f):
            rows.append({"t": int(r["t"]), "o": float(r["o"]), "h": float(r["h"]), "l": float(r["l"]), "c": float(r["c"])})
    return rows


def at(bars, hour, minute):
    out = []
    for b in bars:
        d = datetime.fromtimestamp(b["t"], W)
        if d.day == 28 and d.month == 12 and (d.hour, d.minute) <= (hour, minute):
            out.append(b)
    return out


def status_at(bars, hour, minute):
    m = ur.compute_move_now(at(bars, hour, minute))
    return None if m is None else m["status"]


def load_chart(name):
    d = json.loads((HERE / name).read_text())["chart"]["result"][0]
    q = d["indicators"]["quote"][0]
    import pandas as pd
    rows = []
    for i, t in enumerate(d["timestamp"]):
        c = q["close"][i]
        if c is None:
            continue
        rows.append((pd.Timestamp(int(t), unit="s", tz="UTC"), q["open"][i] or c, q["high"][i] or c, q["low"][i] or c, c))
    frame = pd.DataFrame(rows, columns=["t", "Open", "High", "Low", "Close"]).set_index("t")
    one = []
    return frame, d["meta"]


def trend_at(frame, bars1m, prev, hour, minute):
    sub1 = at(bars1m, hour, minute)
    price = sub1[-1]["c"]
    cutoff = datetime(2026, 12, 28, hour, minute, 59, tzinfo=W).timestamp()
    sub = frame[frame.index.map(lambda x: x.timestamp()) <= cutoff].copy()
    chg = (price - prev) / prev * 100.0
    return ur.compute_trend(sub, chg, price)["status"], chg


class MoveNowTest(unittest.TestCase):
    def test_preopen_bounce_and_1525_are_not_down(self):
        bars = load_1m()
        for hm in [(15, 5), (15, 10), (15, 15), (15, 20)]:
            self.assertIn(status_at(bars, *hm), ("WZROSTOWY", "KONSOLIDACJA"), hm)
        self.assertIn(status_at(bars, 15, 25), ("WZROSTOWY", "KONSOLIDACJA"))

    def test_drop_after_open_turns_arrow_down_by_1535(self):
        bars = load_1m()
        self.assertEqual("SPADKOWY", status_at(bars, 15, 35))
        for hm in [(15, 38), (15, 40), (15, 42), (15, 45)]:
            self.assertEqual("SPADKOWY", status_at(bars, *hm), hm)

    def test_forming_bar_is_included(self):
        bars = load_1m()
        base = at(bars, 15, 34)
        before = ur.compute_move_now(base)
        drop = dict(base[-1])
        drop["t"] = base[-1]["t"] + 60
        drop["c"] = drop["c"] * 0.996
        drop["l"] = min(drop["l"], drop["c"])
        during = ur.compute_move_now(base + [drop])
        self.assertEqual(drop["t"], during["bar_ts"])
        self.assertIsNotNone(before)

    def test_synthetic(self):
        t0 = 1798000200 - 1798000200 % 60
        up = [{"t": t0 + k * 60, "o": 100 + k * 0.2, "h": 100 + k * 0.2 + 0.05, "l": 100 + k * 0.2 - 0.02, "c": 100 + k * 0.2 + 0.15} for k in range(40)]
        self.assertEqual("WZROSTOWY", ur.compute_move_now(up)["status"])
        down = [{"t": t0 + k * 60, "o": 100 - k * 0.2, "h": 100 - k * 0.2 + 0.02, "l": 100 - k * 0.2 - 0.05, "c": 100 - k * 0.2 - 0.15} for k in range(40)]
        self.assertEqual("SPADKOWY", ur.compute_move_now(down)["status"])
        self.assertIsNone(ur.compute_move_now(up[:5]))


class TrendGuardTest(unittest.TestCase):
    def test_1525_not_bullish_on_down_day(self):
        frame, meta = load_chart("testdata_qqq_15m_20261228.json")
        bars = load_1m()
        st, chg = trend_at(frame, bars, meta["previousClose"], 15, 25)
        self.assertLess(chg, -0.3)
        self.assertNotEqual("WZROSTOWY", st)
        self.assertEqual("BRAK PRZEWAGI", st)

    def test_after_open_drop_is_down(self):
        frame, meta = load_chart("testdata_qqq_15m_20261228.json")
        bars = load_1m()
        for hm in [(15, 35), (15, 40), (15, 42), (15, 45)]:
            st, chg = trend_at(frame, bars, meta["previousClose"], *hm)
            self.assertEqual("SPADKOWY", st, (hm, chg))

    def test_guard_rules(self):
        self.assertEqual("BRAK PRZEWAGI", ur.guard_trend_status("WZROSTOWY", 99.0, 100.0, 99.5, 55.0, -0.7))
        self.assertEqual("SPADKOWY", ur.guard_trend_status("WZROSTOWY", 99.0, 100.0, 98.5, 44.0, -0.7))
        self.assertEqual("BRAK PRZEWAGI", ur.guard_trend_status("SPADKOWY", 101.0, 100.0, 100.5, 45.0, 0.6))
        self.assertEqual("SPADKOWY", ur.guard_trend_status("KONSOLIDACJA", 99.0, 100.0, 98.0, 47.0, -0.9))
        self.assertEqual("WZROSTOWY", ur.guard_trend_status("WZROSTOWY", 101.0, 100.0, 102.0, 60.0, 0.8))


class SourceChoiceTest(unittest.TestCase):
    def test_choice(self):
        now = datetime(2026, 12, 28, 14, 47, tzinfo=ZoneInfo("UTC"))
        ts = int(now.timestamp())
        qqq = {"time": ts - 10, "last_bar_time": ts - 10}
        ndx = {"time": ts - 5, "last_bar_time": ts - 5, "price": 27700.0}
        self.assertEqual("^NDX", ur.choose_live_sources(qqq, ndx, now)["price"])
        old_ndx = {"time": ts - 3600, "last_bar_time": ts - 3600, "price": 27700.0}
        c = ur.choose_live_sources(qqq, old_ndx, now)
        self.assertEqual("QQQ", c["trend"])
        self.assertEqual("NQ=F", c["price"])
        stale = {"time": ts - 8 * 3600, "last_bar_time": ts - 8 * 3600, "price": 27700.0}
        c = ur.choose_live_sources(stale, stale, now)
        self.assertEqual("NQ=F", c["trend"])


class PluralStrikeTest(unittest.TestCase):
    def test_plural_strajki_with_cuba(self):
        pl = "Ograniczenia eksportu chipów i strajki w sprawie Kuby"
        self.assertEqual("Ograniczenia eksportu chipów i ataki w sprawie Kuby", ur.fix_military_strike_pl("", pl))
        self.assertIn("ataków", ur.fix_military_strike_pl("", "Skutki strajków na Kubę"))
        self.assertEqual(
            "Ograniczenia eksportu chipów i ataki w sprawie Kuby",
            ur.fix_military_strike_pl("US stock futures fall as China chip curbs and Cuba strikes unsettle investors", pl),
        )

    def test_labor_strike_unchanged(self):
        self.assertEqual("Pracownicy Boeinga rozpoczynają strajk", ur.fix_military_strike_pl("Boeing workers go on strike over pay", "Pracownicy Boeinga rozpoczynają strajk"))


if __name__ == "__main__":
    unittest.main()
