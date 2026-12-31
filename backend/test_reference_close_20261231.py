import copy
import json
import sys
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as u
import reference_close as rc
import futures_fallback as ff
import news_events


def ny(day, hour, minute=0, month=12, year=2026):
    return datetime(year, month, day, hour, minute, tzinfo=u.NEW_YORK).astimezone(timezone.utc)


DAILY = {
    "QQQ": {"2026-12-23": 677.26, "2026-12-24": 680.84, "2026-12-28": 678.67,
            "2026-12-29": 674.72, "2026-12-30": 669.63},
    "^NDX": {"2026-12-23": 27865.04, "2026-12-24": 28003.51, "2026-12-28": 27924.64,
             "2026-12-29": 27755.77, "2026-12-30": 27555.18},
    "NQ=F": {"2026-12-23": 28142.50, "2026-12-24": 28272.50, "2026-12-28": 28184.75,
             "2026-12-29": 28020.75, "2026-12-30": 27819.25},
}


class ReferenceCloseTests(unittest.TestCase):
    def setUp(self):
        self.now = ny(31, 4, 55)
        self.data = copy.deepcopy(DAILY)
        self.cnbc = copy.deepcopy(DAILY)
        self.down = set()
        self.stale_meta = {"QQQ": 674.72, "^NDX": 27755.77, "NQ=F": 28020.75}
        self.patches = [
            mock.patch.object(u, "http_get", side_effect=self.http),
            mock.patch.object(u, "now_utc", side_effect=lambda: self.now),
            mock.patch.object(u, "log", lambda *a: None),
        ]
        for p in self.patches:
            p.start()
        self.addCleanup(self.cleanup)
        rc.start(u, self.now, {})

    def cleanup(self):
        rc.stop()
        for p in reversed(self.patches):
            p.stop()

    def at(self, now):
        self.now = now
        rc.start(u, now, {})

    def http(self, url, timeout=20):
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        if parsed.netloc == "ts-api.cnbc.com":
            if "cnbc" in self.down:
                raise RuntimeError("CNBC down")
            cs = qs["symbol"][0]
            sym = next(k for k, v in rc.CNBC.items() if v == cs)
            if "/1M.json" in parsed.path:
                bars = [{"tradeTime": d.replace("-", "") + "000000", "close": str(v),
                         "high": str(v + 300), "low": str(v - 300)} for d, v in self.cnbc[sym].items()]
            else:
                bars = []
                for d, v in self.cnbc[sym].items():
                    dd = datetime.fromisoformat(d).date()
                    t = rc.close_time(u, dd) - timedelta(minutes=3)
                    bars.append({"tradeTimeinMills": int(t.timestamp() * 1000), "close": v})
            return json.dumps({"barData": {"priceBars": bars}}).encode()
        if "yahoo.com" in parsed.netloc:
            sym = urllib.parse.unquote(parsed.path.rsplit("/", 1)[-1])
            interval = qs.get("interval", [""])[0]
            if interval == "1d":
                if "yahoo" in self.down:
                    raise RuntimeError("Yahoo down")
                ts, closes = [], []
                for d, v in self.data[sym].items():
                    dd = datetime.fromisoformat(d)
                    t = datetime(dd.year, dd.month, dd.day, 0 if sym == "NQ=F" else 9,
                                 0 if sym == "NQ=F" else 30, tzinfo=u.NEW_YORK)
                    ts.append(int(t.timestamp()))
                    closes.append(v)
                return json.dumps({"chart": {"result": [{
                    "meta": {"symbol": sym, "previousClose": self.stale_meta[sym]},
                    "timestamp": ts, "indicators": {"quote": [{"close": closes}]}}]}}).encode()
            ts = int(self.now.timestamp())
            price = {"QQQ": 667.98, "^NDX": 27500.0, "NQ=F": 27717.75}[sym]
            return json.dumps({"chart": {"result": [{
                "meta": {"symbol": sym, "regularMarketPrice": price, "regularMarketTime": ts,
                         "previousClose": self.stale_meta[sym], "chartPreviousClose": 1},
                "timestamp": [ts - 60, ts],
                "indicators": {"quote": [{"close": [price, price]}]}}]}}).encode()
        raise RuntimeError("unexpected URL " + url)

    def market(self, sym, reference, price=None):
        price = price or {"QQQ": 667.98, "^NDX": 27500.0, "NQ=F": 27717.75}[sym]
        label = {"QQQ": u.QQQ_CHANGE_REF, "^NDX": u.NDX_CHANGE_REF, "NQ=F": u.NQ_CHANGE_REF}[sym]
        m = {"symbol": sym, "price": price, "prev_close": reference,
             "change_pct": round((price / reference - 1) * 100, 3),
             "change_reference": label,
             "change_basis": {"symbol": sym, "price": price, "reference": reference}}
        if sym == "QQQ":
            m["symbol"] = "NQ=F"
            m["price"] = 27717.75
            m["change_from"] = "QQQ"
            m["live_qqq"] = {"price": price, "prev_close": reference, "change_pct": m["change_pct"]}
        return m

    def test_reported_premarket_error_corrected_for_all_symbols(self):
        for sym, expected in (("QQQ", 669.63), ("^NDX", 27555.18), ("NQ=F", 27819.25)):
            c = u.fetch_chart(sym, "1m", "1d")
            self.assertAlmostEqual(c["prev_close"], expected, places=2)
            self.assertEqual(c["reference_date"], "2026-12-30")
            problems, report = rc.validate(u, self.market(sym, c["prev_close"]), now=self.now)
            self.assertEqual(problems, [])
            self.assertEqual(report["checks"][0]["sources"], ["Yahoo Finance 1d", "CNBC 1d"])
        q = u.fetch_chart("QQQ", "15m", "5d")
        self.assertAlmostEqual(q["change_pct"], -0.2464, places=3)

    def test_session_transitions_holiday_weekend_and_dst(self):
        cases = [
            (ny(30, 16, 0), "2026-12-29"),   # postmarket retains that day's reference
            (ny(30, 19, 59), "2026-12-29"),
            (ny(30, 23, 59), "2026-12-29"),
            (ny(31, 0, 0), "2026-12-30"),    # new New York day
            (ny(31, 4, 0), "2026-12-30"),
            (ny(31, 9, 25), "2026-12-30"),   # 15:25 Warsaw
            (ny(31, 9, 30), "2026-12-30"),
            (ny(31, 16, 1), "2026-12-30"),
            (ny(1, 4, 0, month=1, year=2027), "2026-12-31"),  # New Year holiday
            (ny(1, 10, 0, month=1, year=2027), "2026-12-31"),
            (ny(2, 12, 0, month=1, year=2027), "2026-12-31"),
            (ny(3, 18, 0, month=1, year=2027), "2026-12-31"),
            (ny(4, 4, 0, month=1, year=2027), "2026-12-31"),
            (ny(28, 4, 0), "2026-12-24"),    # weekend + Christmas
            (ny(15, 9, 30, month=3, year=2027), "2027-03-12"),  # DST Monday
        ]
        for when, expected in cases:
            for sym in ("QQQ", "^NDX"):
                with self.subTest(when=when.isoformat(), sym=sym):
                    self.assertEqual(rc.expected_day(u, sym, when).isoformat(), expected)

    def add_new_year_closes(self):
        for data in (self.data, self.cnbc):
            data["QQQ"]["2026-12-31"] = 670.10
            data["^NDX"]["2026-12-31"] = 27600.0
            data["NQ=F"]["2026-12-31"] = 27860.0

    def test_values_across_full_cycle(self):
        self.add_new_year_closes()
        cases = [
            (ny(30, 17), "2026-12-29"),
            (ny(30, 21), "2026-12-29"),
            (ny(31, 2), "2026-12-30"),
            (ny(31, 5), "2026-12-30"),
            (ny(31, 11), "2026-12-30"),
            (ny(31, 17), "2026-12-30"),
            (ny(1, 10, month=1, year=2027), "2026-12-31"),
            (ny(2, 10, month=1, year=2027), "2026-12-31"),
            (ny(3, 19, month=1, year=2027), "2026-12-31"),
            (ny(4, 5, month=1, year=2027), "2026-12-31"),
        ]
        for when, d in cases:
            self.at(when)
            for sym in ("QQQ", "^NDX"):
                with self.subTest(when=when.isoformat(), sym=sym):
                    c = u.fetch_chart(sym, "1m", "1d")
                    self.assertEqual(c["prev_close"], self.data[sym][d])
                    self.assertEqual(rc.validate(u, self.market(sym, c["prev_close"]))[0], [])

    def test_futures_and_cash_close_references(self):
        self.add_new_year_closes()
        cases = [
            (ny(30, 15), "2026-12-29", "2026-12-29"),
            (ny(30, 16, 30), "2026-12-29", "2026-12-30"),
            (ny(30, 18), "2026-12-30", "2026-12-30"),
            (ny(31, 18, 30), "2026-12-31", "2026-12-31"),
            (ny(1, 12, month=1, year=2027), "2026-12-31", "2026-12-31"),
            (ny(3, 19, month=1, year=2027), "2026-12-31", "2026-12-31"),
        ]
        bars = []
        for d, v in self.data["NQ=F"].items():
            dd = datetime.fromisoformat(d).date()
            t = int((rc.close_time(u, dd) - timedelta(minutes=15)).timestamp())
            bars.append({"t": t, "o": v, "h": v, "l": v, "c": v})
        # Use a simple sequential frame sufficient for the reference lookup.
        import pandas as pd
        frame = pd.DataFrame(
            [{"Close": b["c"]} for b in bars],
            index=[datetime.fromtimestamp(b["t"], timezone.utc) for b in bars])
        for when, settlement_day, cash_day in cases:
            self.at(when)
            with self.subTest(when=when.isoformat()):
                self.assertEqual(rc.futures_value(u), self.data["NQ=F"][settlement_day])
                chosen = {"provider": "Yahoo Finance", "detail": "Yahoo 1m", "price": 27717.75,
                          "time": when, "bars": [], "prev_close": 1.0}
                m = {"symbol": "NQ=F", "m15": frame, "price": 1.0}
                ff.use_candidate(u, m, when, {}, chosen)
                self.assertEqual(m["prev_close"], self.data["NQ=F"][settlement_day])
                value = u.nq_cash_close_ref(frame, when)
                self.assertEqual(value, self.data["NQ=F"][cash_day])
                cash = self.market("NQ=F", value)
                cash["change_reference"] = u.NQ_SESSION_CHANGE_REF
                self.assertEqual(rc.validate(u, cash)[0], [])

    def test_missing_latest_futures_close_does_not_use_older_day(self):
        import pandas as pd
        t = ny(29, 15, 45)
        frame = pd.DataFrame([{"Close": 28000.0}], index=[t])
        self.assertEqual(u.nq_cash_close_ref(frame, self.now), self.data["NQ=F"]["2026-12-30"])
        self.down.add("cnbc")
        self.at(self.now)
        self.assertIsNone(u.nq_cash_close_ref(frame, self.now))

    def test_index_close_fallback_uses_session_before_displayed_close(self):
        for when in (ny(31, 5), ny(1, 10, month=1, year=2027)):
            if when.year == 2027:
                self.add_new_year_closes()
            self.at(when)
            day = rc.latest_completed_cash_day(u, when)
            end = rc.close_time(u, day)
            price = self.data["^NDX"][day.isoformat()]
            c = {"symbol": "^NDX", "price": price, "time": int(end.timestamp()),
                 "prev_close": 1,
                 "bars": [{"t": int((end - timedelta(minutes=1)).timestamp()),
                           "o": price, "h": price, "l": price, "c": price}]}
            got = ff._ndx_close_from(u, c, when)
            expected = self.data["^NDX"][rc.previous_cash_day(u, day).isoformat()]
            self.assertEqual(got["prev_close"], expected)
            m = self.market("^NDX", expected, price=price)
            m.update(index_close_fallback=True, last_trade_time=end,
                     change_reference="zmiana ostatniej sesji ^NDX")
            m["change_basis"] = {"symbol": "^NDX", "price": price, "reference": expected}
            self.assertEqual(rc.validate(u, m)[0], [])

    def test_validator_blocks_original_wrong_values(self):
        for sym in ("QQQ", "^NDX", "NQ=F"):
            with self.subTest(sym=sym):
                m = self.market(sym, self.stale_meta[sym])
                radar = {"updated_at": self.now.isoformat(), "market": m, "trend": {}}
                with self.assertRaises(rc.ReferenceError_):
                    rc.require(u, radar)
                self.assertTrue(rc.offline_check(radar))
        good = self.market("QQQ", 669.63)
        trend = {"source": "QQQ", "source_change_pct": -0.999}
        self.assertTrue(rc.validate(u, good, trend)[0])
        radar = {"updated_at": self.now.isoformat(), "market": good, "trend": {}}
        good["reference_check"] = rc.require(u, radar)
        self.assertEqual(rc.offline_check(radar), [])
        good["change_basis"]["reference"] = 674.72
        self.assertTrue(rc.offline_check(radar))

    def test_single_source_outage_and_missing_bar(self):
        self.down = {"cnbc"}
        self.at(self.now)
        self.assertEqual(rc.current(u, "QQQ")["sources"], ["Yahoo Finance 1d"])
        self.down = {"yahoo"}
        self.at(self.now)
        self.assertEqual(rc.current(u, "QQQ")["sources"], ["CNBC 1d"])
        self.down = set()
        del self.data["QQQ"]["2026-12-30"]
        self.at(self.now)
        self.assertEqual(u.fetch_chart("QQQ", "1m", "1d")["prev_close"], 669.63)
        del self.cnbc["QQQ"]["2026-12-30"]
        self.at(self.now)
        self.assertIsNone(u.fetch_chart("QQQ", "1m", "1d")["prev_close"])

    def test_disagreement_between_sources_is_not_published(self):
        self.cnbc["QQQ"]["2026-12-30"] = 660.0
        self.at(self.now)
        c = u.fetch_chart("QQQ", "1m", "1d")
        self.assertIsNone(c["prev_close"])
        self.assertTrue(rc.validate(u, self.market("QQQ", 669.63))[0])

    def test_cached_verified_reference_requires_same_date(self):
        good = self.market("QQQ", 669.63)
        report = rc.validate(u, good)[1]
        prev = {"market": {"reference_check": report}}
        self.down = {"yahoo", "cnbc"}
        rc.start(u, self.now, prev)
        self.assertEqual(rc.current(u, "QQQ")["value"], 669.63)
        self.now = ny(1, 10, month=1, year=2027)
        rc.start(u, self.now, prev)
        self.assertIsNone(rc.current(u, "QQQ"))

    def test_early_close(self):
        before = ny(24, 12, 59)
        after = ny(24, 13, 0)
        self.assertEqual(rc.latest_completed_cash_day(u, before).isoformat(), "2026-12-23")
        self.assertEqual(rc.latest_completed_cash_day(u, after).isoformat(), "2026-12-24")
        self.assertEqual(rc.expected_day(u, "QQQ", after).isoformat(), "2026-12-23")

    def test_oil_geopolitical_news_is_unfavorable(self):
        from shared_news_score import direction, direction_override
        titles = [
            "Oil prices jump over 5% on reports Trump is considering new strikes on Iran",
            "Ceny ropy rosną ponad 5% wobec doniesień o rozważaniu przez Trumpa ataków na Iran",
        ]
        for t in titles:
            self.assertEqual(direction(t), "SPADKOWY")
            n = {"title_original": t, "direction": "NEUTRALNY", "sentiment_pl": "NEUTRALNA",
                 "summary_pl": "Wiadomość wskazuje na napięcie regionalne, które na razie nie ma bezpośredniego wpływu na US100."}
            news_events.correct(n)
            self.assertEqual(n["direction"], "SPADKOWY")
            self.assertEqual(n["sentiment_pl"], "NIEKORZYSTNA")
            self.assertIn("niekorzystny dla US100", n["summary_pl"])
        for t in ("Oil prices fall on hopes Iran strikes will end",
                  "Oil prices rise after inventory data",
                  "Nasdaq rises as oil jumps on Iran strikes"):
            self.assertNotEqual(direction_override(t), "SPADKOWY")


if __name__ == "__main__":
    unittest.main()
