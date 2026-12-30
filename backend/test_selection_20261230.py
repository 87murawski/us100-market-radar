import copy
import json
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as ur
import analysis_concrete as ac
import news_filter as nf
import calendar_feed as cf

T1 = "SpaceX covertly used Claude to train Grok. SpaceX and Tesla relied on Claude to help with work and coding - NYT. $SPCX $ANT $TSLA"
T2 = "Anthropic cut SpaceX, Tesla off from models last month - NYT $SPCX $ANT $TSLA"
OIL = "EIA Crude Oil Inventories Actual 4.96M (Forecast 0.5M, Previous 0.828M)"


def at(h, m=0, day=30):
    return datetime(2026, 12, 30 if day == 30 else day, h, m, tzinfo=ur.WARSAW)


def news(ident, title, when, pl=None, impact=None):
    c = nf.classify(title)
    n = {
        "id": ident, "title_original": title, "title_pl": pl or title,
        "impact": c["impact"] if impact is None else impact,
        "published_at": when.isoformat(), "_published": when,
        "source": "FinancialJuice", "url": "https://example.com/" + ident,
        "direction": c["direction"], "ai": "fallback",
    }
    if c.get("macro_actual"):
        n["macro_actual"] = c["macro_actual"]
    return n


def facts(items, now):
    market = {"symbol": "^NDX", "label": "^NDX na żywo", "price": 27636.8,
              "prev_close": 27755.77, "change_pct": -0.43, "market_open": True}
    trend = {"status": "BRAK PRZEWAGI", "source": "^NDX", "rsi14": 50}
    return ac.build_facts(market, trend, items, now, price_bars_1m=[], price_bars_15m=[],
                          level_bars_15m=[], level_last_price=None, qqq_bars_1m=None,
                          calendar={"events": []}, prev_analysis=None)


class MacroSelectionTests(unittest.TestCase):
    def setUp(self):
        ur._GEMINI_LIMITS.clear()

    def test_minor_releases_are_dropped(self):
        for title in [
            "EIA Crude Cushing Inventories Actual -0.039M (Forecast -, Previous 1.218M)",
            "EIA Gasoline Inventories Actual -0.463M (Forecast 2M, Previous 0.877M)",
            "EIA Distillate Inventories Actual 4.383M (Forecast 2M, Previous 1.661M)",
            "US EIA Natural Gas Storage Actual -100B (Forecast -90B, Previous -80B)",
            "US SOFR Actual 4.21% (Forecast -, Previous 4.22%)",
            "Effective Fed Funds Rate 4.14% Dec. 29 vs 4.14% Dec. 28",
            "Fed to purchase $40B in Treasury bills",
            "US API Cushing Stock Change Actual -0.4M (Forecast -, Previous 1.7M)",
        ]:
            with self.subTest(title=title):
                c = nf.classify("FinancialJuice: " + title)
                self.assertFalse(c["keep"])
                self.assertLessEqual(c["impact"], 2)
                ma = nf.parse_macro_actual(title)
                if ma:
                    self.assertLessEqual(ma["impact"], 2)

    def test_headline_crude_is_secondary_unless_oil_reacts(self):
        c = nf.classify(OIL)
        self.assertTrue(c["keep"])
        self.assertEqual(3, c["impact"])
        self.assertEqual("NEUTRALNY", c["direction"])
        t = at(16, 30)
        for end, expected in [(76.2, 3), (74.0, 4)]:
            n = news("oil", OIL, t)
            bars = [{"t": int(t.timestamp()) - 300, "c": 76.0},
                    {"t": int(t.timestamp()) + 300, "c": end}]
            with mock.patch.object(ur, "fetch_chart", return_value={"bars": bars}):
                ur.apply_oil_reaction([n], at(16, 40))
            self.assertEqual(expected, n["impact"])
        n = news("small", "EIA Crude Oil Inventories Actual 1.0M (Forecast 0.5M, Previous 0.8M)", t)
        with mock.patch.object(ur, "fetch_chart") as fetch:
            ur.apply_oil_reaction([n], at(16, 40))
            fetch.assert_not_called()
        self.assertEqual(3, n["impact"])

    def test_most_important_macro_in_last_two_hours(self):
        cpi = news("cpi", "US CPI m/m Actual 0.4% (Forecast 0.3%, Previous 0.2%)", at(16, 15))
        pmi = news("pmi", "US Chicago PMI Actual 53.9 (Forecast 56, Previous 57.4)", at(16, 25))
        oil = news("oil", OIL, at(16, 30))
        old = news("old", "EIA Crude Cushing Inventories Actual -0.039M (Forecast -, Previous 1.218M)", at(16, 31))
        # Zapis z poprzedniej wersji może nadal zawierać stary odczyt.
        old["macro_actual"] = {"label_pl": "Cushing", "actual": "-0.039M", "forecast": "", "impact": 3}
        old["impact"] = 3
        f = facts([cpi, pmi, oil, old], at(16, 45))
        self.assertEqual("cpi", f["latest_macro_actual"]["id"])
        f = facts([pmi, oil], at(16, 45))
        self.assertEqual("pmi", f["latest_macro_actual"]["id"])
        f = facts([cpi, oil, old], at(18, 16))
        self.assertNotIn("latest_macro_actual", f)
        self.assertNotIn("Cushing", ac.fallback_concrete(f))

    def test_missing_forecast_is_omitted_but_negative_forecast_remains(self):
        n = news("x", "US Retail Sales Actual 0.3% (Forecast -, Previous 0.2%)", at(16, 30))
        n["title_pl"] = "Sprzedaż detaliczna (prognoza -, poprzednio 0,2%)"
        f = facts([n], at(16, 40))
        text = ac.fallback_concrete(f) + json.dumps(ac.facts_for_prompt(f), ensure_ascii=False)
        self.assertNotIn("prognoza -", text)
        self.assertIn("poprzednio 0,2%", f["latest_macro_actual"]["title_pl"])
        self.assertEqual("X (prognoza -2,1 mln)", nf.remove_missing_forecast("X (prognoza -2,1 mln)"))
        self.assertEqual("X", nf.remove_missing_forecast("X (prognoza -)"))

    def test_recent_ai_news_beats_older_geopolitics(self):
        putin = news("p", "Trump: I just spoke to Putin concerning the war between Russia and Ukraine. I get a strong feeling Putin would like to end the war", at(14, 50))
        later_geo = news("g", "Trump: Russia and Ukraine war talks continue", at(17, 0), impact=4)
        one = news("a", T1, at(16, 32))
        two = news("b", T2, at(16, 34))
        self.assertEqual(4, one["impact"])
        self.assertEqual(4, two["impact"])
        f = facts([putin, later_geo, one, two], at(18, 16))
        self.assertEqual("b", f["headlines"][0]["id"])
        major = news("war", "US launches military strikes on Iranian military facilities", at(17, 30), impact=4)
        f = facts([one, two, major], at(18, 16))
        self.assertEqual("war", f["headlines"][0]["id"])

    def test_specific_event_beats_generic_opening_rally(self):
        two = news("b", T2, at(16, 34))
        rally = news("r", "AI stocks rally at US market open, led by cybersecurity firms", at(16, 35), impact=4)
        self.assertEqual("b", facts([two, rally], at(18, 16))["headlines"][0]["id"])

    def test_sync_conflict_preserves_fresh_data(self):
        import timed_alerts as ta
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "radar.json"
            p.write_text("<<<<<<< Updated upstream\n{}\n=======\n{}\n>>>>>>> Stashed changes\n")
            q = Path(tmp) / "history.json"
            q.write_text('{"remote": true}')
            restored = ta.restore_sync_conflicts({p: b'{"fresh": true}', q: b'{}'})
            self.assertEqual([p], restored)
            self.assertEqual({"fresh": True}, json.loads(p.read_text()))
            self.assertEqual({"remote": True}, json.loads(q.read_text()))

    def test_stale_headline_is_not_used(self):
        putin = news("p", "Trump: I just spoke to Putin concerning the war between Russia and Ukraine", at(14, 50))
        self.assertEqual([], facts([putin], at(18, 16))["headlines"])
        medium = news("m", "Investors focus on Nvidia earnings", at(17, 50), impact=3)
        self.assertEqual("m", facts([putin, medium], at(18, 16))["headlines"][0]["id"])


class SchedulingTests(unittest.TestCase):
    def setUp(self):
        ur._GEMINI_LIMITS.clear()

    def test_every_fifteen_minutes_throughout_us_session(self):
        for h, m in [(15, 0), (15, 30), (17, 0), (18, 16), (21, 55)]:
            now = at(h, m)
            with self.subTest(h=h, m=m):
                self.assertTrue(ur.should_refresh_analysis_ai(
                    {"analysis_ai_attempt_at": (now - timedelta(minutes=15)).isoformat()}, now))
                self.assertFalse(ur.should_refresh_analysis_ai(
                    {"analysis_ai_attempt_at": (now - timedelta(minutes=5)).isoformat()}, now))

    def test_outside_session_keeps_quota_saving(self):
        now = at(11, 0)
        state = {"analysis_ai_attempt_at": (now - timedelta(minutes=15)).isoformat()}
        self.assertFalse(ur.should_refresh_analysis_ai(state, now))
        self.assertTrue(ur.should_refresh_analysis_ai({}, at(15, 16)))


class PipelineTests(unittest.TestCase):
    def run_pipeline(self, now, disable_backfill=False, ai=False, analysis_calls=None):
        titles = [
            "Nasdaq futures rise after US tariff truce with China",
            "Nvidia shares fall 4% after export restrictions on China",
            "Apple shares rise after strong quarterly earnings results",
            "Microsoft shares fall after weaker cloud revenue guidance",
            "Amazon shares surge after record quarterly earnings",
            "Meta shares drop after antitrust lawsuit filed in US",
            "Broadcom shares rise after raising annual revenue forecast",
            "AMD shares fall after cutting quarterly guidance",
            "Micron shares rise after better memory demand report",
            "Tesla shares drop after disappointing European sales report",
            "Alphabet shares rise after favorable court ruling",
            "US companies report strong holiday retail results as stocks rally",
            "Fed officials signal patience on interest rates",
            "Powell says Federal Reserve will monitor inflation carefully",
            "Trump announces new tariffs on European cars",
            "Wall Street stocks fall as Treasury yields climb",
            "US stocks slip as investors weigh trade negotiations",
            "S&P 500 rises after positive manufacturing reports",
            "Chinese shares rally as Beijing announces stimulus",
            "US and China agree to resume trade deal negotiations",
            "Semiconductor stocks decline amid supply chain worries",
            "Oracle shares rise after cloud contract announcement",
            "Netflix shares fall after subscriber growth slowdown",
            "Palantir shares surge after government contract award",
            "Costco shares rise after monthly sales increase",
        ]
        raw = []
        for i, title in enumerate([T1, T2] + titles):
            pub = at(16, 32) + timedelta(seconds=i)
            it = {"source": "FinancialJuice" if i < 2 else "CNBC", "title": title,
                  "url": f"https://example.com/{i}", "desc": "", "published": pub}
            it["id"] = ur.item_id(it)
            it["relevance"] = ur.relevance(it)
            it["age_h"] = (now - pub).total_seconds() / 3600
            raw.append(it)
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as st:
            docs = Path(tmp)
            for name, value in {
                "DOCS": docs, "RADAR_PATH": docs / "radar.json", "SEEN_PATH": docs / "seen_ids.json",
                "HISTORY_PATH": docs / "history.json", "INDEX_PATH": docs / "index.html",
            }.items():
                st.enter_context(mock.patch.object(ur, name, value))
            st.enter_context(mock.patch.dict(os.environ, {
                "RADAR_DRY_RUN": "1", "GEMINI_API_KEY": "test" if ai else "", "NTFY_TOPIC": ""}))
            st.enter_context(mock.patch.object(ur, "now_utc", return_value=now))
            st.enter_context(mock.patch.object(ur, "fetch_news", side_effect=lambda: (copy.deepcopy(raw), ["FinancialJuice: 27"])))
            st.enter_context(mock.patch.object(ur, "fetch_market", side_effect=RuntimeError("offline test")))
            st.enter_context(mock.patch.object(ur, "http_get", side_effect=RuntimeError("offline test")))
            st.enter_context(mock.patch.object(ur, "translate_to_polish", side_effect=lambda x: "Wiadomość rynkowa nr " + __import__("hashlib").sha1(x.encode()).hexdigest()[:12] + " dla inwestorów"))
            st.enter_context(mock.patch.object(ur, "send_ntfy", side_effect=AssertionError("push")))
            st.enter_context(mock.patch.object(cf, "build_calendar", return_value={"events": []}))
            import timed_alerts
            st.enter_context(mock.patch.object(timed_alerts, "process", return_value=None))
            if disable_backfill:
                st.enter_context(mock.patch.object(ur, "apply_nyt_backfill", side_effect=lambda items, now, with_published=False: items))
            if ai:
                def gen(prompt, key):
                    if '"analysis_pl"' in prompt and "NAGŁÓWKI:" not in prompt and "DANE (czas polski)" in prompt:
                        if analysis_calls is not None:
                            analysis_calls.append(ur.now_utc())
                        return {"analysis_pl": "Wartość wynosi 27 636,8 (^NDX na żywo, nie XTB), a najbliższe wsparcie to 27 600,0. Brak wyraźnej przewagi. Najnowsza ważna wiadomość z 16:32 dotyczy spółek technologicznych."}, "test"
                    selected = [it for it in raw[2:17]]
                    return {"items": [{"id": it["id"], "title_pl": "Przetłumaczona ważna wiadomość rynkowa",
                                       "summary_pl": "Informacja dla rynku.", "category": "RYNEK",
                                       "impact": 3, "direction": "NEUTRALNY"} for it in selected]}, "test"
                st.enter_context(mock.patch.object(ur, "gemini_generate", side_effect=gen))
            self.assertEqual(0, ur.main())
            radar = json.loads((docs / "radar.json").read_text())
            history = json.loads((docs / "history.json").read_text())
            return radar, history

    def test_exact_financialjuice_items_published_without_backfill(self):
        for ai in (False, True):
            with self.subTest(ai=ai):
                radar, history = self.run_pipeline(at(16, 36), disable_backfill=True, ai=ai)
                titles = {n["title_original"] for n in radar["news"]}
                self.assertIn(T1, titles)
                self.assertIn(T2, titles)
                self.assertIn(T1, {n["title_original"] for n in history["items"]})

    def test_backfill_current_and_history(self):
        radar, history = self.run_pipeline(at(18, 16))
        for items in (radar["news"], history["items"]):
            found = [n for n in items if n.get("title_original") in (T1, T2)]
            self.assertEqual(2, len(found))
            for n in found:
                self.assertEqual(4, n["impact"])
                self.assertIn(n["sentiment_pl"], ("NIEKORZYSTNA", "NEUTRALNA"))
                self.assertTrue(n["title_pl"].startswith("NYT:"))

    def test_backfill_is_idempotent_and_expires_from_current_news(self):
        now = at(23, 0)
        hist = ur.apply_nyt_backfill([], now)
        self.assertEqual(2, len(hist))
        self.assertEqual(hist, ur.apply_nyt_backfill(hist, now))
        self.assertEqual([], ur.apply_nyt_backfill([], now, with_published=True))


if __name__ == "__main__":
    unittest.main()
