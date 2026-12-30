import copy
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from contextlib import ExitStack, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis_concrete as ac
import calendar_feed as cf
import health_check as h
import impact_scale
import news_consistency as nc
import news_filter as nf
import update_radar as u
import watchdog

W = ZoneInfo("Europe/Warsaw")
NY = ZoneInfo("America/New_York")
ac.init(W, u.pl_number, u.pl_pct)


def ny(y, m, d, hh=0, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=NY)


def war(y, m, d, hh=0, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=W)


def offline_calendar(now):
    with mock.patch.object(cf, "_get", side_effect=RuntimeError("offline")):
        return cf.build_calendar(now)


class ScheduleTests(unittest.TestCase):
    def test_dec31_full_session_and_jan1_holiday(self):
        self.assertEqual(u.us_session_phase(war(2026, 12, 31, 15, 29)), "pre")
        self.assertEqual(u.us_session_phase(war(2026, 12, 31, 15, 30)), "regular")
        self.assertEqual(u.us_session_phase(war(2026, 12, 31, 21, 59)), "regular")
        self.assertEqual(u.us_session_phase(war(2026, 12, 31, 22, 0)), "post")
        self.assertTrue(u.schedule_open(ny(2026, 12, 31, 16, 59)))
        self.assertFalse(u.schedule_open(ny(2026, 12, 31, 17, 30)))
        self.assertFalse(u.cme_daily_break(ny(2026, 12, 31, 17, 30)))
        self.assertFalse(u.schedule_open(ny(2026, 12, 31, 18, 0)))
        self.assertEqual(u.us_session_phase(war(2027, 1, 1, 16, 0)), "closed_day")
        self.assertFalse(u.schedule_open(war(2027, 1, 1, 16, 0)))

    def test_weekend_and_reopening(self):
        self.assertTrue(u.cme_daily_break(ny(2026, 12, 30, 17, 30)))
        self.assertFalse(u.schedule_open(ny(2027, 1, 2, 12)))
        self.assertFalse(u.schedule_open(ny(2027, 1, 3, 17, 59)))
        self.assertTrue(u.schedule_open(ny(2027, 1, 3, 18, 0)))
        self.assertTrue(u.schedule_open(ny(2027, 1, 8, 16, 59)))
        self.assertFalse(u.schedule_open(ny(2027, 1, 8, 17, 0)))
        self.assertEqual(u.us_session_phase(war(2027, 1, 18, 16)), "closed_day")
        self.assertEqual(u.us_session_phase(war(2028, 1, 17, 16)), "closed_day")
        self.assertEqual(u.us_session_phase(ny(2028, 7, 3, 13, 1)), "post")

    def test_dst_mismatch_march(self):
        for day, hour in [((2027, 3, 12), 15), ((2027, 3, 15), 14), ((2027, 3, 29), 15)]:
            self.assertEqual(u.us_session_phase(war(*day, hour, 29)), "pre")
            self.assertEqual(u.us_session_phase(war(*day, hour, 30)), "regular")
            self.assertEqual(u.us_session_phase(war(*day, hour + 7, 0)), "post")
        self.assertEqual(u.us_session_phase(war(2027, 3, 26, 15)), "closed_day")

    def test_dst_session_window_excludes_premarket(self):
        bars = [{"t": int(war(2027, 3, 15, hh, mm).timestamp()), "o": 1, "h": 1, "l": 1, "c": 1}
                for hh, mm in ((14, 0), (14, 15), (14, 30), (14, 45), (15, 0))]
        selected = ac.session_window(bars, "^NDX")
        self.assertEqual(len(selected), 3)
        self.assertEqual(datetime.fromtimestamp(selected[0]["t"], W).strftime("%H:%M"), "14:30")

    def test_next_three_weeks_calendar(self):
        cal = offline_calendar(war(2026, 12, 30, 20, 40))
        got = {(e["date"], e["hour_pl"], e["title_pl"]) for e in cal["events"]}
        expected = {
            ("2027-01-05", "16:00", "Wolne miejsca pracy (JOLTS)"),
            ("2027-01-05", "16:00", "ISM przemysł"),
            ("2027-01-07", "16:00", "ISM usługi"),
            ("2027-01-08", "14:30", "Raport z rynku pracy (NFP)"),
            ("2027-01-13", "14:30", "Inflacja CPI"),
            ("2027-01-14", "14:30", "Inflacja PPI (ceny producentów)"),
            ("2027-01-15", "14:30", "Sprzedaż detaliczna"),
        }
        self.assertTrue(expected <= got, expected - got)
        holidays = {e["date"] for e in cal["events"] if e["importance"] == "święto"}
        self.assertIn("2027-01-01", holidays)
        self.assertIn("2027-01-18", holidays)

    def test_calendar_dst(self):
        for day, hour in [(10, "14:30"), (16, "13:30"), (30, "14:30")]:
            e = cf._event("test", cf._ny(datetime(2027, 3, day).date(), 8, 30), "wysoka", "test")
            self.assertEqual(e["hour_pl"], hour)

    def test_retention_when_calendar_source_fails(self):
        now = war(2026, 12, 30, 20, 40)
        saved = cf._event("Bilans handlowy USA", cf._ny(datetime(2027, 1, 7).date(), 8, 30), "średnia", "BEA")
        expired = cf._event("Stary", now - timedelta(days=5), "średnia", "BEA")
        false = cf._event("Decyzja Fed w sprawie stóp procentowych", war(2026, 12, 31, 20), "wysoka", "Rezerwa Federalna")
        false["id"] = next(iter(cf.FALSE_FED_EVENT_IDS))
        previous = {"events": [saved, expired, false]}
        fresh = {"events": [], "sources": ["BEA: błąd URLError", "Fed: błąd URLError"]}
        out = cf.retain_unavailable_calendar(fresh, previous, now)
        self.assertEqual([e["id"] for e in out["events"]], [saved["id"]])
        healthy = {"events": [], "sources": ["BEA: ok"]}
        self.assertEqual(cf.retain_unavailable_calendar(healthy, previous, now)["events"], [])

    def test_calendar_check_fixes_time_duplicates_and_missing(self):
        now = war(2027, 1, 4, 10)
        nfp = next(e for e in cf.from_bls_schedule() if e["date"] == "2027-01-08" and "NFP" in e["title_pl"])
        cal, issues, fixed = h.check_calendar({"events": [dict(nfp, hour_pl="15:30"), copy.deepcopy(nfp)]}, now)
        found = [e for e in cal["events"] if e["title_pl"] == nfp["title_pl"]]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["hour_pl"], "14:30")
        self.assertTrue(any(e["title_pl"] == "Inflacja CPI" for e in cal["events"]))
        self.assertTrue(fixed)


class MarketAndAITests(unittest.TestCase):
    def chart(self, now, symbol="^NDX"):
        ts = int(now.timestamp())
        return {"chart": {"result": [{
            "meta": {"symbol": symbol, "regularMarketPrice": 27500, "regularMarketTime": ts, "previousClose": 27700},
            "timestamp": [ts - 60, ts, ts + 3600],
            "indicators": {"quote": [{"open": [27490, 27500, 1], "high": [27510, 27505, 1],
                                      "low": [27480, 27495, 1], "close": [27500, float("nan"), 1]}]},
        }]}}

    def test_malformed_yahoo_uses_second_host(self):
        now = war(2026, 12, 30, 17)
        responses = [b"<html>changed</html>", json.dumps(self.chart(now)).encode()]
        with mock.patch.object(u, "http_get", side_effect=responses) as get, mock.patch.object(u, "now_utc", return_value=now):
            c = u.fetch_chart("^NDX", "1m", "1d")
        self.assertEqual(get.call_count, 2)
        self.assertIn("query2", get.call_args_list[1].args[0])
        self.assertEqual(len(c["bars"]), 1)
        self.assertEqual(c["price"], 27500)

    def test_wrong_symbol_and_total_outage_raise(self):
        now = war(2026, 12, 30, 17)
        raw = json.dumps(self.chart(now, "QQQ")).encode()
        with mock.patch.object(u, "http_get", return_value=raw), mock.patch.object(u, "now_utc", return_value=now):
            with self.assertRaises(RuntimeError):
                u.fetch_chart("^NDX", "1m", "1d")
        with mock.patch.object(u, "_fetch_market_primary", side_effect=RuntimeError("primary")), \
             mock.patch.object(u, "_fetch_market_chart_fallback", side_effect=RuntimeError("fallback")),              mock.patch("futures_fallback.initial_fallback", return_value=None):
            with self.assertRaises(RuntimeError):
                u.fetch_market()

    def test_primary_market_failure_uses_chart_fallback(self):
        with mock.patch.object(u, "_fetch_market_primary", side_effect=RuntimeError("primary")), \
             mock.patch.object(u, "_fetch_market_chart_fallback", return_value={"price": 28000}):
            self.assertEqual(u.fetch_market()["price"], 28000)

    def test_future_quote_is_not_fresh(self):
        now = war(2026, 12, 30, 17)
        self.assertGreater(u.chart_age_sec({"time": now.timestamp() + 3600}, now), 100000)
        self.assertGreater(u.bar_age_sec({"last_bar_time": now.timestamp() + 3600}, now), 100000)

    def error(self, code, body):
        raise urllib.error.HTTPError("https://example.com", code, "error", {}, io.BytesIO(body.encode()))

    def test_gemini_invalid_key_stops_after_first_model(self):
        with mock.patch.dict(u._GEMINI_LIMITS, {}, clear=True), \
             mock.patch.object(u, "http_post_json", side_effect=lambda *a, **k: self.error(403, "forbidden")) as post:
            result, _ = u.gemini_generate("x", "bad")
        self.assertIsNone(result)
        self.assertEqual(post.call_count, 1)

    def test_gemini_quota_is_not_retried_immediately(self):
        with mock.patch.dict(u._GEMINI_LIMITS, {}, clear=True), \
             mock.patch.object(u, "http_post_json", side_effect=lambda *a, **k: self.error(429, "quota")) as post:
            self.assertIsNone(u.gemini_generate("x", "key")[0])
            count = post.call_count
            self.assertEqual(count, len(u.gemini_models()))
            self.assertIsNone(u.gemini_generate("x", "key")[0])
            self.assertEqual(post.call_count, count)

    def test_all_feeds_down(self):
        with mock.patch.object(u, "http_get", side_effect=RuntimeError("offline")):
            items, status = u.fetch_news()
        self.assertEqual(items, [])
        self.assertTrue(status)
        self.assertTrue(all("BLAD" in s for s in status))


class ContentTests(unittest.TestCase):
    def setUp(self):
        self.now = war(2026, 12, 30, 19, 40)
        change = round((27500 / 27700 - 1) * 100, 3)
        self.market = {
            "symbol": "^NDX", "label": "US100 (^NDX · na żywo · nie XTB)",
            "price": 27500.0, "price_pl": u.pl_number(27500, 1), "prev_close": 27700.0,
            "change_pct": change, "change_pl": f"{u.pl_pct(change)} · {u.NDX_CHANGE_REF}",
            "change_reference": u.NDX_CHANGE_REF, "market_open": True, "data_stale": False,
            "status": "NA ŻYWO", "data_ok": True, "last_trade_ts": int(self.now.timestamp()),
            "day_high": 27800.0, "day_low": 27450.0, "note": "Notowanie Yahoo Finance.",
        }
        self.trend = {"status": "BRAK PRZEWAGI", "source": "^NDX", "confirmed": False, "edge_strong": False,
                      "ema20": 27580, "ema50": 27650, "rsi14": 48, "close_15m": 27500}
        event = cf._event("Protokół z posiedzenia Fed (FOMC)", war(2026, 12, 30, 20), "wysoka", "Rezerwa Federalna")
        self.cal = {"updated_at": self.now.isoformat(), "events": [event], "sources": ["Fed: ok"]}
        bars = []
        for i in range(120):
            c = 27550 - i * 50 / 119
            bars.append({"t": int((self.now - timedelta(minutes=119 - i)).timestamp()), "o": c, "h": c + 1, "l": c - 1, "c": c})
        self.facts = ac.build_facts(dict(self.market), self.trend, [], self.now,
                                    price_bars_1m=bars, price_bars_15m=[], level_bars_15m=[],
                                    level_last_price=None, qqq_bars_1m=None, calendar=self.cal, prev_analysis=None)
        self.news = {
            "id": "a", "title_pl": "Protokoły Fed wskazują na podwyżki stóp",
            "title_original": "Fed December meeting minutes show strong lean to more rate hikes, heightened inflation concern",
            "summary_pl": "Jastrzębi komunikat banku centralnego wywiera silną presję spadkową na indeks.",
            "direction": "NEUTRALNY", "sentiment_pl": "NEUTRALNA", "impact": 3, "wplyw": 3,
            "source": "Investing.com Economy", "published_at": (self.now - timedelta(minutes=5)).isoformat(),
            "time_pl": "19:35", "category": "MAKRO", "url": "",
        }

    def radar(self):
        return {
            "updated_at": self.now.isoformat(), "market": copy.deepcopy(self.market), "trend": copy.deepcopy(self.trend),
            "news": [copy.deepcopy(self.news)], "meta": {"feeds": ["FinancialJuice: 10"], "ai": "gemini"},
            "analysis": {
                "text_pl": "(19:40) " + ac.fallback_concrete(self.facts), "source": "gemini",
                "generated_at": self.now.isoformat(), "concrete": True, "facts_sig": ac.facts_sig(self.facts),
            },
        }

    def check(self, r=None, **kw):
        r = r if r is not None else self.radar()
        return h.run(u, r, kw.pop("prev", {}), self.now, facts=copy.deepcopy(self.facts),
                     calendar=copy.deepcopy(self.cal), **kw)

    def test_correct_fallback_passes(self):
        r = self.radar()
        self.assertEqual(h.analysis_issues(r["analysis"], self.facts, self.market, self.trend, self.cal, self.now), [])
        out, _ = self.check(r)
        self.assertEqual(out["health"]["status"], "ok", out["health"])
        self.assertIn("20:00", out["analysis"]["text_pl"])
        self.assertTrue(out["news"][0]["server_verified"])

    def test_official_day_extremes(self):
        self.assertEqual(self.facts["day_high"], 27800)
        self.assertEqual(self.facts["day_low"], 27450)

    def test_bad_analysis_replaced_without_ai(self):
        bad_texts = [
            "(19:40) ^NDX wynosi 29 999,0 (nie XTB). Protokół Fed o 20:00.",
            "(19:40) ^NDX wynosi 27 500,0 (nie XTB). Tendencja 15m jest wzrostowa. Protokół Fed o 20:00.",
            "(19:40) ^NDX wynosi 27 500,0 (nie XTB). Kupujący mają przewagę. Protokół Fed o 20:00.",
            "(19:40) ^NDX wynosi 27 500,0 (nie XTB). Brak wyraźnej przewagi.",
            "(19:40) ^NDX wynosi 27 500,0 (nie XTB). O 20:30 odbędzie się konferencja prasowa Fed. Protokół o 20:00.",
            "(19:40) ^NDX wynosi 27 500,0. Protokół Fed o 20:00.",
            "(19:40) ^NDX wynosi 27 500,0 (nie XTB). Najbliższe wsparcie to 27 800,0. Protokół Fed o 20:00.",
        ]
        for text in bad_texts:
            with self.subTest(text=text), mock.patch.object(u, "gemini_generate", side_effect=AssertionError("AI")):
                r = self.radar()
                r["analysis"]["text_pl"] = text
                out, _ = self.check(r)
                self.assertEqual(out["analysis"]["source"], "fallback")
                self.assertTrue(out["analysis"]["text_pl"].startswith("(19:40)"))
                self.assertIn("20:00", out["analysis"]["text_pl"])
                self.assertIn("nie XTB", out["analysis"]["text_pl"])
                self.assertFalse([i for i in out["health"]["issues"] if i["code"] == "analysis"], out["health"])

    def test_grammar_normalization_preserves_quotes(self):
        s = h.normalize_text("Cena spadła o -42 pkt (-0,15%) do 27 394,6. Cena według 27 394,6 (^NDX na żywo, nie XTB). „Cena spadła o -5 pkt”")
        self.assertIn("spadła o 42 pkt (-0,15%)", s)
        self.assertIn("przy cenie 27 394,6", s)
        self.assertIn("„Cena spadła o -5 pkt”", s)

    def test_news_direction_and_cleanup(self):
        r = self.radar()
        countdown = {
            "id": "cal_rem_old", "ai": "calendar", "synthetic": True,
            "event_time": (self.now - timedelta(minutes=1)).isoformat(),
            "title_pl": "Za 5 min (19:39): Chicago PMI", "published_at": (self.now - timedelta(minutes=6)).isoformat(),
            "impact": 3, "direction": "NEUTRALNY",
        }
        english = "The stocks will fall after the Fed says rates are high"
        eng = dict(self.news, id="en", title_pl=english, title_original=english)
        promo = dict(self.news, id="p", title_original="Bank Of Montreal (BMO): Notes offer up to 62% return if S&P 500 rises through 2032",
                     title_pl="Bank oferuje obligacje z wysokim zwrotem", impact=5)
        newer = dict(self.news, id="b", title_pl="Rentowności obligacji nieco spadły",
                     title_original="Treasury yields inch lower as investors assess Fed minutes",
                     summary_pl="Inwestorzy oceniają protokół Fed.", direction="SPADKOWY",
                     published_at=(self.now - timedelta(minutes=1)).isoformat())
        r["news"] = [r["news"][0], countdown, eng, promo, dict(self.news, id="dup"), newer]
        out, _ = self.check(r)
        self.assertEqual([n["id"] for n in out["news"]], ["b", "a"])
        self.assertEqual(out["news"][0]["direction"], "NEUTRALNY")
        self.assertEqual(out["news"][1]["direction"], "SPADKOWY")
        self.assertEqual(out["news"][1]["sentiment_pl"], "NIEKORZYSTNA")
        self.assertTrue(all(nc.is_consistent(n) for n in out["news"]))

    def test_minutes_and_promotional_scoring(self):
        score = impact_scale.base_score(dict(self.news))
        self.assertIn("protokół", score[1].lower())
        promo = {"title_original": "Bank Of Montreal (BMO): Notes offer up to 62% return if S&P 500 rises through 2032"}
        self.assertEqual(impact_scale.base_score(promo)[0], 1)
        self.assertFalse(nf.classify(promo["title_original"])["keep"])

    def test_refreshed_article_keeps_first_time(self):
        first = self.now - timedelta(minutes=20)
        title = "Treasury yields inch lower as investors assess Fed minutes"
        raw = [{"id": "a", "title": title, "published": self.now, "age_h": 0}]
        u.preserve_first_news_times(raw, [{"id": "a", "title_original": title, "published_at": first.isoformat()}], self.now)
        self.assertEqual(raw[0]["published"], first)

    def test_price_label_and_change_corrected(self):
        r = self.radar()
        r["market"].update({"label": "US100", "change_pct": 2.0, "price_pl": "1"})
        out, _ = self.check(r)
        self.assertIn("nie XTB", out["market"]["label"])
        self.assertAlmostEqual(out["market"]["change_pct"], (27500 / 27700 - 1) * 100, places=2)
        self.assertEqual(out["market"]["price_pl"], "27 500,0")

    def test_stale_market_and_mismatch(self):
        r = self.radar()
        r["market"]["last_trade_ts"] = int((self.now - timedelta(minutes=20)).timestamp())
        r["trend"]["edge_strong"] = True
        out, _ = self.check(r)
        self.assertTrue(out["market"]["data_stale"])
        self.assertFalse(out["trend"]["edge_strong"])
        self.assertEqual(out["health"]["status"], "error")
        self.assertIn("Uwaga:", out["analysis"]["text_pl"])
        self.assertNotIn("Uwaga:", h.strip_warning(out["analysis"])["text_pl"])

        ts = int(self.now.timestamp())
        out, _ = self.check(live_info={"qqq": {"price": 690.0, "prev_close": 680.0, "last_bar_time": ts, "time": ts}})
        self.assertIn("price_mismatch", [i["code"] for i in out["health"]["issues"]])

    def test_independent_cnbc_and_pages(self):
        good = {"source": "CNBC", "symbol": "^NDX", "price": 27501.0,
                "time": self.now.isoformat(), "previous_close": 27700.0}
        pages = {"updated_at": (self.now - timedelta(minutes=2)).isoformat()}
        with ExitStack() as st:
            for name in ("from_fed", "from_bea", "from_census"):
                st.enter_context(mock.patch.object(cf, name, return_value=[]))
            cnbc = st.enter_context(mock.patch.object(h, "cnbc_quote", return_value=good))
            fetch = st.enter_context(mock.patch.object(h, "fetch_json", return_value=pages))
            out, _ = self.check(network=True)
            self.assertEqual(out["health"]["status"], "ok", out["health"])
            self.assertEqual(out["health"]["price_checks"][0]["source"], "CNBC")
            cnbc.return_value = dict(good, price=28000)
            fetch.side_effect = RuntimeError("offline")
            out, _ = self.check(network=True)
        codes = {i["code"] for i in out["health"]["issues"]}
        self.assertTrue({"price_mismatch", "pages", "publication"} <= codes, codes)

    def test_feed_outage_reported(self):
        r = self.radar()
        r["meta"]["feeds"] = ["A: BLAD URLError", "B: BLAD URLError"]
        out, _ = self.check(r)
        self.assertIn("feeds", [i["code"] for i in out["health"]["issues"]])

    def test_token_expiry_warning(self):
        out, _ = h.run(u, self.radar(), {}, war(2027, 12, 20, 12), facts=self.facts, calendar=self.cal)
        self.assertTrue(any(i["code"].startswith("token_") for i in out["health"]["issues"]))
        out, _ = self.check()
        self.assertFalse(any(i["code"].startswith("token_") for i in out["health"]["issues"]))

    def test_sudden_move_wording(self):
        bars = []
        for i in range(31):
            c = 27600 if i < 25 else 27450
            bars.append({"t": int((self.now - timedelta(minutes=30 - i)).timestamp()), "o": c, "h": c, "l": c, "c": c})
        item = u.detect_sudden_move(bars, "^NDX", self.now, [])
        self.assertIsNotNone(item)
        self.assertIn("spadł o 0,", item["title_pl"])
        self.assertNotIn("o -", item["title_pl"])


class AlertAndRetryTests(unittest.TestCase):
    def test_alert_threshold_dedup_and_retry(self):
        now = war(2026, 12, 30, 17)
        issue = [{"code": "feeds", "severity": "critical", "message": "Żadne źródło wiadomości nie odpowiada."}]
        sent = []

        def sender(m):
            sent.append(m)
            return True

        state = {}
        for i in range(2):
            state, _ = h.update_alerts(state, issue, now + timedelta(minutes=5 * i), sender)
        self.assertEqual(sent, [])
        state, _ = h.update_alerts(state, issue, now + timedelta(minutes=10), lambda m: False)
        self.assertIsNone(state["feeds"]["sent_at"])
        for i in range(3, 10):
            state, _ = h.update_alerts(state, issue, now + timedelta(minutes=5 * i), sender)
        self.assertEqual(len(sent), 1)
        state, _ = h.update_alerts(state, [], now + timedelta(minutes=50), sender)
        state, _ = h.update_alerts(state, issue, now + timedelta(minutes=55), sender)
        self.assertEqual(len(sent), 1)
        state, _ = h.update_alerts(state, issue, now + timedelta(hours=25), sender)
        self.assertEqual(len(sent), 2)

    def test_warning_never_alerts(self):
        sender = mock.Mock(return_value=True)
        state = {}
        for _ in range(5):
            state, _ = h.update_alerts(state, [{"code": "ai", "severity": "warning", "message": "AI"}], war(2026, 12, 30, 17), sender)
        sender.assert_not_called()

    def test_failed_news_push_can_retry_only_while_fresh(self):
        now = war(2026, 12, 30, 17).astimezone(timezone.utc)
        item = {"id": "retry1", "title_original": "Federal Reserve announces emergency rate cut",
                "title_pl": "Fed ogłasza nadzwyczajną obniżkę stóp", "impact": 5,
                "published_at": (now - timedelta(minutes=5)).isoformat(), "source": "FinancialJuice"}
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as st:
            docs = Path(tmp)
            for name, value in {"DOCS": docs, "RADAR_PATH": docs / "radar.json", "SEEN_PATH": docs / "seen_ids.json",
                                "HISTORY_PATH": docs / "history.json"}.items():
                st.enter_context(mock.patch.object(u, name, value))
            st.enter_context(mock.patch.object(u, "_PUSH_CONTEXT", {"state": {}, "previous": []}))
            compact = {"id": "retry1", "title": item["title_original"], "title_original": item["title_original"],
                       "published_at": item["published_at"]}
            retry = {"retry1": now.isoformat()}
            u.save_json(u.RADAR_PATH, {"news": [compact], "meta": {"push_retry": retry}})
            u.save_json(u.SEEN_PATH, {"seen": {}, "notified": {}, "seen_news": [compact], "push_retry": retry})
            self.assertEqual(u.push_block_reason(item, now + timedelta(minutes=5)), "")
            self.assertIn("stara wiadomość", u.push_block_reason(item, now + timedelta(minutes=16)))
            saved = u.load_json(u.SEEN_PATH, {})
            saved["notified"] = {"retry1": now.isoformat()}
            u.save_json(u.SEEN_PATH, saved)
            self.assertTrue(u.push_block_reason(item, now + timedelta(minutes=5)))
            u.save_json(u.RADAR_PATH, {"news": [compact], "meta": {}})
            u.save_json(u.SEEN_PATH, {"seen": {"retry1": now.isoformat()}, "notified": {}, "seen_news": [compact]})
            self.assertTrue(u.push_block_reason(item, now + timedelta(minutes=5)))

    def test_ntfy_exception_marks_retry(self):
        item = {"id": "n1", "category": "MAKRO", "impact": 4, "title_pl": "Fed obniża stopy",
                "title_original": "Federal Reserve cuts interest rates", "direction": "WZROSTOWY",
                "time_pl": "17:00", "source": "FinancialJuice"}
        u._NTFY_FAILED.clear()
        with mock.patch.object(u, "push_block_reason", return_value=""), \
             mock.patch.object(u, "_PUSH_CONTEXT", {}), \
             mock.patch.object(u.urllib.request, "urlopen", side_effect=urllib.error.URLError("offline")):
            self.assertFalse(u.send_ntfy("test-topic", item))
        self.assertIn("n1", u._NTFY_FAILED)
        u._NTFY_FAILED.clear()

    def test_watchdog(self):
        now = war(2026, 12, 30, 17).astimezone(timezone.utc)
        fail = {"id": 1, "conclusion": "failure", "created_at": now.isoformat()}
        self.assertFalse(watchdog.workflow_alert_due([fail], 3, now))
        self.assertTrue(watchdog.workflow_alert_due([fail, dict(fail, id=2)], 3, now))
        self.assertFalse(watchdog.workflow_alert_due([fail, dict(fail, id=2), dict(fail, id=4)], 3, now))
        self.assertIsNone(watchdog.assess({"updated_at": (now - timedelta(minutes=5)).isoformat()}, now))
        self.assertIsNotNone(watchdog.assess({"updated_at": (now - timedelta(hours=2)).isoformat()}, now))
        self.assertIsNone(watchdog.assess({"updated_at": (now - timedelta(hours=2)).isoformat()}, war(2027, 1, 2, 12)))


class PipelineTests(unittest.TestCase):
    def run_pipeline(self, now, mode):
        c = ContentTests()
        c.setUp()
        previous = c.radar()
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as st:
            docs = Path(tmp)
            for name, value in {"DOCS": docs, "RADAR_PATH": docs / "radar.json", "SEEN_PATH": docs / "seen_ids.json",
                                "HISTORY_PATH": docs / "history.json", "INDEX_PATH": docs / "index.html"}.items():
                st.enter_context(mock.patch.object(u, name, value))
            u.save_json(u.RADAR_PATH, previous)
            env = {"RADAR_DRY_RUN": "1", "GEMINI_API_KEY": "" if mode == "no_key" else "test",
                   "NTFY_TOPIC": "", "GITHUB_ACTIONS": "false"}
            st.enter_context(mock.patch.dict(os.environ, env))
            st.enter_context(mock.patch.object(u, "now_utc", return_value=now.astimezone(timezone.utc)))
            st.enter_context(mock.patch.object(u, "http_get", side_effect=RuntimeError("offline")))
            st.enter_context(mock.patch.object(cf, "_get", side_effect=RuntimeError("offline")))
            st.enter_context(mock.patch.object(u, "fetch_market", side_effect=RuntimeError("offline")))
            st.enter_context(mock.patch.object(u, "fetch_news", return_value=([], [f"F{i}: BLAD URLError" for i in range(4)])))
            st.enter_context(mock.patch.object(u, "gemini_generate", return_value=(None, "HTTP 429")))
            st.enter_context(mock.patch.object(u, "send_ntfy", side_effect=AssertionError("push")))
            st.enter_context(mock.patch.object(u, "translate_to_polish", side_effect=lambda x: x))
            st.enter_context(mock.patch("urllib.request.urlopen", side_effect=RuntimeError("offline test")))
            import timed_alerts
            st.enter_context(mock.patch.object(timed_alerts, "process", return_value=None))
            with redirect_stdout(io.StringIO()):
                self.assertEqual(u.main(), 0)
            return json.loads((docs / "radar.json").read_text()), u.load_json(docs / "calendar.json", {})

    def test_full_outage_preserves_symbol_and_marks_stale(self):
        for mode in ("no_key", "quota"):
            with self.subTest(mode=mode):
                r, _ = self.run_pipeline(war(2026, 12, 30, 19, 45), mode)
                self.assertNotIn("health_check", [i["code"] for i in r["health"]["issues"]])
                self.assertEqual(r["market"]["symbol"], "^NDX")
                self.assertTrue(r["market"]["data_stale"])
                self.assertIn("nie XTB", r["market"]["label"])
                self.assertEqual(r["health"]["status"], "error")
                self.assertRegex(r["analysis"]["text_pl"], r"^\(\d\d:\d\d\) ")
                self.assertNotIn("przewagę mają", r["analysis"]["text_pl"])

    def test_holiday_outage_calendar_falls_back(self):
        r, cal = self.run_pipeline(war(2027, 1, 1, 16), "no_key")
        self.assertFalse(r["market"]["market_open"])
        self.assertEqual(r["market"]["status"], "ZAMKNIĘTY")
        self.assertTrue(any("NFP" in e["title_pl"] and e["date"] == "2027-01-08" for e in cal["events"]))
        self.assertNotIn("health_check", [i["code"] for i in r["health"]["issues"]])


if __name__ == "__main__":
    unittest.main()
