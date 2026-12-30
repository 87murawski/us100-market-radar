import copy
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as u
import futures_fallback as ff
import analysis_concrete as ac
import health_check as hc


def at(h, m=0, day=30):
    return datetime(2026, 12, day, h, m, tzinfo=u.WARSAW)


def bars(end, price=27800.0, count=180, step=60):
    out = []
    ts = int(end.timestamp())
    for i in range(count):
        p = price + (i % 5)
        out.append({"t": ts - (count - 1 - i) * step, "o": p, "h": p + 3, "l": p - 3, "c": p})
    return out


def chart(symbol, b, prev, time=None, price=None):
    return {
        "symbol": symbol, "bars": b, "frame": ff.frame_from_bars(b),
        "price": price or b[-1]["c"], "time": int(time or b[-1]["t"]),
        "prev_close": prev,
        "change_pct": ((price or b[-1]["c"]) / prev - 1) * 100,
        "day_high": max(x["h"] for x in b), "day_low": min(x["l"] for x in b),
        "last_bar_time": b[-1]["t"], "last_bar_price": b[-1]["c"],
    }


class FuturesFallbackTests(unittest.TestCase):
    def setUp(self):
        self.now = at(22, 4)
        self.cnbc = True
        self.yahoo = False
        self.ndx = chart("^NDX", bars(at(21, 59), 27550, 30), 27755.77,
                         time=at(22, 4).timestamp(), price=27555.2)
        self.qqq = chart("QQQ", bars(at(22, 3), 669, 60), 674.72)
        self.patches = [
            mock.patch.object(u, "fetch_chart", side_effect=self.fetch_chart),
            mock.patch.object(u, "http_get", side_effect=self.http),
            mock.patch.object(hc, "cnbc_quote", side_effect=self.quote),
            mock.patch.object(u, "now_utc", side_effect=lambda: self.now.astimezone(timezone.utc)),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def fetch_chart(self, symbol, interval, rng):
        if symbol == "QQQ":
            return copy.deepcopy(self.qqq)
        if symbol == "^NDX":
            return copy.deepcopy(self.ndx)
        raise RuntimeError("brak Yahoo")

    def http(self, url, timeout=20):
        if "ts-api.cnbc.com" in url and self.cnbc:
            b = bars(self.now - timedelta(minutes=1), count=900)
            return json.dumps({"barData": {"priceBars": [
                {"close": str(x["c"]), "open": str(x["o"]), "high": str(x["h"]),
                 "low": str(x["l"]), "tradeTimeinMills": x["t"] * 1000} for x in b]}}).encode()
        if "v8/finance/chart" in url:
            if not self.yahoo:
                return json.dumps({"chart": {"result": [{"meta": {
                    "symbol": "NQ=F", "regularMarketPrice": 27698.25,
                    "regularMarketTime": int(at(21, 4).timestamp())}, "indicators": {"quote": [{}]}}]}}).encode()
            b = bars(self.now - timedelta(minutes=2), count=180, step=300)
            return json.dumps({"chart": {"result": [{
                "meta": {"symbol": "NQ=F", "regularMarketPrice": b[-1]["c"],
                         "regularMarketTime": b[-1]["t"], "previousClose": 28020.75},
                "timestamp": [x["t"] for x in b],
                "indicators": {"quote": [{"open": [x["o"] for x in b], "high": [x["h"] for x in b],
                                           "low": [x["l"] for x in b], "close": [x["c"] for x in b]}]},
            }]}}).encode()
        raise RuntimeError("źródło niedostępne")

    def quote(self, symbol):
        if not self.cnbc:
            return None
        return {"price": 27799.0, "time": (self.now - timedelta(minutes=10)).isoformat(),
                "previous_close": 28020.75}

    def market(self, age=60, last_bar=None):
        last = self.now - timedelta(minutes=age)
        b = bars(last_bar or last, 27698, 120, 900)
        return {"symbol": "NQ=F", "price": 27698.25, "prev_close": 28020.75,
                "change_pct": -1.15, "last_trade_time": last, "m15": ff.frame_from_bars(b),
                "market_open": u.schedule_open(self.now),
                "data_stale": u.futures_price_stale(self.now, last),
                "day_high": 28196.0, "day_low": 27631.0}

    def facts(self, m, info):
        trend = info.get("trend_obj") or dict(u.compute_trend(m["m15"], m["change_pct"], m["price"]), source="NQ=F")
        mm = dict(m)
        mm["live_qqq"] = u.qqq_live_change(info.get("qqq"), self.now)
        p1 = info.get("index_close_bars") if m.get("index_close_fallback") else info.get("futures_1m")
        p15 = ac.frame_bars(m["m15"])
        tc = info.get("trend_chart_15") or {}
        f = ac.build_facts(mm, trend, [], self.now, price_bars_1m=p1 or [], price_bars_15m=p15,
                           level_bars_15m=tc.get("bars") or p15, level_last_price=trend.get("close_15m"),
                           qqq_bars_1m=self.qqq["bars"], calendar=None, prev_analysis=None)
        return f, trend

    def health(self, m, info):
        f, tr = self.facts(m, info)
        a = {"text_pl": "(22:04) " + ac.fallback_concrete(f), "concrete": True,
             "generated_at": self.now.isoformat(), "facts_sig": ac.facts_sig(f)}
        published = {
            "symbol": m["symbol"], "label": m["label"], "price": m["price"],
            "price_pl": u.pl_number(m["price"], 1), "prev_close": m.get("prev_close"),
            "change_pct": m["change_pct"], "market_open": m["market_open"],
            "data_ok": True, "data_stale": m["data_stale"],
            "status": u.market_status_label(m, self.now),
            "last_trade_ts": int(m["last_trade_time"].timestamp()),
            "day_high": m.get("day_high"), "day_low": m.get("day_low"),
            "live_qqq": u.qqq_live_change(info.get("qqq"), self.now),
        }
        for k in ("futures_feed", "index_close_fallback", "index_close_label"):
            if k in m:
                published[k] = m[k]
        radar = {"market": published, "trend": tr, "analysis": a, "news": [], "meta": {}}
        result, _ = hc.run(u, radar, {}, self.now, facts=f, live_info=info, dry=True)
        return result, f

    def test_fresh_yahoo_does_not_request_fallback(self):
        self.cnbc = False
        m = self.market(age=10)
        info = u.apply_realtime_sources(m, self.now)
        self.assertEqual(m["price_provider"], "Yahoo Finance")
        self.assertNotIn("futures_feed", m)
        self.assertEqual(m["label"], u.NQ_DELAYED_LABEL)

    def test_stale_yahoo_uses_current_cnbc(self):
        m = self.market()
        info = u.apply_realtime_sources(m, self.now)
        self.assertEqual(m["symbol"], "NQ=F")
        self.assertEqual(m["price_provider"], "CNBC")
        self.assertEqual(m["last_trade_time"], self.now - timedelta(minutes=1))
        self.assertFalse(m["data_stale"])
        r, f = self.health(m, info)
        issue = next(i for i in r["health"]["issues"] if i["code"] == "futures_feed")
        self.assertEqual(issue["severity"], "critical")
        self.assertTrue(issue["auto_fallback"])
        self.assertFalse(r["market"]["data_stale"])
        self.assertIn("CNBC", f["price_source"])

    def test_alternative_yahoo_parameters(self):
        self.cnbc = False
        self.yahoo = True
        m = self.market()
        u.apply_realtime_sources(m, self.now)
        self.assertFalse(m["data_stale"])
        self.assertEqual(m["symbol"], "NQ=F")
        self.assertIn("Yahoo", m["futures_feed"]["resolved_by"])

    def test_fresh_metadata_without_candles_triggers_fallback(self):
        m = self.market(age=10)
        m["m15"] = None
        self.assertIn("świec", ff.feed_problem(u, m, self.now))
        u.apply_realtime_sources(m, self.now)
        self.assertEqual(m["price_provider"], "CNBC")

    def test_old_candles_trigger_fallback(self):
        m = self.market(age=10, last_bar=self.now - timedelta(minutes=70))
        self.assertIn("świece", ff.feed_problem(u, m, self.now))
        u.apply_realtime_sources(m, self.now)
        self.assertEqual(m["price_provider"], "CNBC")

    def test_no_futures_shows_index_close_and_qqq_after_close(self):
        self.cnbc = False
        m = self.market()
        info = u.apply_realtime_sources(m, self.now)
        self.assertEqual(m["symbol"], "^NDX")
        self.assertEqual(m["price"], 27555.2)
        self.assertEqual(m["label"], "US100 (^NDX · zamknięcie 22:00 · nie XTB)")
        self.assertIn("QQQ na żywo po sesji", m["note"])
        self.assertLess(m["day_high"], 28196)
        r, f = self.health(m, info)
        self.assertFalse(r["market"]["data_stale"])
        self.assertEqual(r["market"]["status"], "OTWARTY")
        text = r["analysis"]["text_pl"]
        self.assertIn("zamknięcie 22:00", text)
        self.assertIn("QQQ", text)
        self.assertIn("według ^NDX", text)
        self.assertNotIn("28 196", text)
        issue = next(i for i in r["health"]["issues"] if i["code"] == "futures_feed")
        self.assertTrue(issue["auto_fallback"])

    def test_premarket_index_close_names_previous_day(self):
        self.cnbc = False
        self.now = at(15, 25, day=31)
        self.qqq = chart("QQQ", bars(self.now - timedelta(minutes=1), 669, 60), 674.72)
        m = self.market()
        info = u.apply_realtime_sources(m, self.now)
        self.assertTrue(m["index_close_fallback"])
        self.assertIn("zamknięcie 30.12 22:00", m["label"])
        self.assertIn("QQQ na żywo przed sesją", m["note"])

    def test_all_sources_unavailable_reports_actual_age(self):
        self.cnbc = False
        m = self.market(age=59)
        with mock.patch.object(ff, "ndx_close", return_value=None):
            info = u.apply_realtime_sources(m, self.now)
        self.assertTrue(m["data_stale"])
        self.assertIn("59 min", m["label"])
        r, f = self.health(m, info)
        self.assertNotIn("opóźnienie ok. 10 min", r["analysis"]["text_pl"])
        self.assertIn("59 min", r["analysis"]["text_pl"])
        issue = next(i for i in r["health"]["issues"] if i["code"] == "futures_feed")
        self.assertFalse(issue["auto_fallback"])

        bad = {"text_pl": "(22:01) NQ=F: 27 698,3, opóźnienie ok. 10 min, nie XTB; zakres dnia 27 631,0 do 28 196,0 (13:45)."}
        issues = hc.source_age_issues(bad["text_pl"], r["market"] | {"symbol": "NQ=F"}, f, self.now)
        self.assertTrue(any("opóźnienie" in x for x in issues))

    def test_day_range_requires_source(self):
        m = self.market(age=10)
        info = u.apply_realtime_sources(m, self.now)
        f, _ = self.facts(m, info)
        good = ac.fallback_concrete(f)
        self.assertIn("według NQ=F", good)
        self.assertIn("Najbliższe poziomy w skali NQ=F", good)
        bad = "Wartość 27 698,3 (NQ=F, nie XTB). Szczyt dnia 28 196,0 (13:45)."
        self.assertTrue(any("bez oznaczenia" in x for x in
                            hc.source_age_issues(bad, {"symbol": "NQ=F"}, f, self.now)))

    def test_cme_break_is_normal(self):
        self.now = at(23, 20)
        self.cnbc = False
        m = self.market(age=30)
        info = u.apply_realtime_sources(m, self.now)
        self.assertEqual(m["symbol"], "NQ=F")
        self.assertEqual(u.market_status_label(m, self.now), "PRZERWA")
        r, _ = self.health(m, info)
        self.assertFalse(any(i["code"] in ("futures_feed", "market_stale") for i in r["health"]["issues"]))

    def test_regular_session_keeps_live_index_and_reports_futures(self):
        self.now = at(17, 0)
        self.ndx = chart("^NDX", bars(self.now, 27550, 60), 27755.77)
        m = self.market()
        info = u.apply_realtime_sources(m, self.now)
        self.assertEqual(m["symbol"], "^NDX")
        self.assertEqual(m["futures_feed"]["resolved_by"], "^NDX na żywo")

    def test_total_yahoo_failure_builds_market_from_cnbc(self):
        with mock.patch.object(u, "_fetch_market_primary", side_effect=RuntimeError("primary")),              mock.patch.object(u, "_fetch_market_chart_fallback", side_effect=RuntimeError("fallback")):
            m = u.fetch_market()
        self.assertIsNotNone(m["m15"])
        info = u.apply_realtime_sources(m, self.now)
        self.assertEqual(m["price_provider"], "CNBC")
        self.assertFalse(m["data_stale"])

    def test_total_yahoo_and_cnbc_failure_uses_index(self):
        self.cnbc = False
        m = ff.initial_fallback(u, self.now)
        self.assertTrue(m["index_close_fallback"])
        info = u.apply_realtime_sources(m, self.now)
        self.assertEqual(m["symbol"], "^NDX")

    def test_cnbc_quote_only(self):
        original = self.http
        def only_quote(url, timeout=20):
            if "ts-api.cnbc.com" in url:
                raise RuntimeError("brak wykresu")
            return original(url, timeout)
        with mock.patch.object(u, "http_get", side_effect=only_quote):
            m = self.market()
            u.apply_realtime_sources(m, self.now)
        self.assertEqual(m["price"], 27799.0)
        self.assertEqual(m["price_provider"], "CNBC")


if __name__ == "__main__":
    unittest.main()
