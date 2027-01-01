import copy
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as u
import analysis_concrete as ac
import news_events
import shared_news_score
import snapshot_consistency as sc

FIXTURE = Path(__file__).with_name("testdata_snapshot_20261231_0746.json")


class SnapshotConsistencyTest(unittest.TestCase):
    def setUp(self):
        self.radar = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.now = datetime.fromisoformat(self.radar["updated_at"])
        self.calendar = {"events": []}
        m = dict(self.radar["market"])
        m["last_trade_time"] = datetime.fromtimestamp(m["last_trade_ts"], tz=self.now.tzinfo)
        self.facts = ac.build_facts(
            m, self.radar["trend"], self.radar["news"], self.now,
            price_bars_1m=[], price_bars_15m=[], level_bars_15m=[],
            level_last_price=self.radar["trend"].get("close_15m"),
            qqq_bars_1m=[], calendar=self.calendar, prev_analysis=None)

    def finish(self, radar=None, facts=None):
        with mock.patch.object(u, "gemini_generate", side_effect=AssertionError("Gemini must not be called")):
            return sc.finalize(u, radar if radar is not None else self.radar, self.now,
                               facts=facts if facts is not None else self.facts,
                               calendar=self.calendar)

    def test_0746_stale_fallback_is_blocked_and_rebuilt(self):
        with self.assertRaises(sc.InconsistentSnapshot):
            sc.require(self.radar, u)
        # Before the US cash open, important news after the previous close remains relevant.
        self.assertEqual(ac.material_change(self.radar["analysis"], self.facts, self.now),
                         (True, "zmiana wybranej wiadomości"))
        self.assertFalse(ac.material_change(dict(self.radar["analysis"], facts_sig=ac.facts_sig(self.facts)),
                                           self.facts, self.now)[0])
        out = self.finish()
        self.assertTrue(out["analysis"]["text_pl"].startswith("(07:46) NQ=F: 27 751,0 (-0,16% od zamknięcia sesji USA)"))
        self.assertNotIn("27 733,2 (-0,22%", out["analysis"]["text_pl"])
        self.assertIn("nie XTB", out["analysis"]["text_pl"])
        self.assertEqual(sc.check(out, u), [])

    def test_cached_gemini_uses_current_data_without_new_request(self):
        self.radar["analysis"]["source"] = "gemini"
        out = self.finish()
        self.assertEqual(out["analysis"]["source"], "fallback")
        self.assertIn("NQ=F: 27 751,0 (-0,16% od zamknięcia sesji USA)", out["analysis"]["text_pl"])

    def test_current_gemini_is_retained_with_current_quote(self):
        a = self.radar["analysis"]
        text = ("Cena wynosi 27 751,0 (NQ=F (CNBC, notowanie z 07:45), nie XTB). "
                "Tendencja 15m jest umiarkowanie spadkowa, brak wyraźnej przewagi. "
                "Dalej liczy się utrzymanie 27 726,8 lub wybicie 27 884,0 w skali NQ=F.")
        a.update(source="gemini", text_pl="(07:46) " + text,
                 generated_at=self.now.isoformat(timespec="seconds"),
                 facts_sig=ac.facts_sig(self.facts))
        a.pop("verified_levels", None)
        out = self.finish()
        self.assertEqual(out["analysis"]["source"], "gemini", out["analysis"]["text_pl"])
        expected = text.replace(" (NQ=F (CNBC, notowanie z 07:45), nie XTB)", "")
        self.assertIn(expected, out["analysis"]["text_pl"])
        self.assertEqual(out["analysis"]["text_pl"].count("nie XTB"), 1)
        self.assertTrue(out["analysis"]["text_pl"].startswith("(07:46) NQ=F: 27 751,0 (-0,16% od zamknięcia sesji USA)"))
        self.assertEqual(self.finish(out), out)

    def test_percentage_change_and_qqq_reference(self):
        m = self.radar["market"]
        m["change_from"] = "QQQ"
        m["change_reference"] = u.QQQ_CHANGE_REF
        m["change_pct"] = -0.55
        m["change_basis"] = {"symbol": "QQQ", "price": 600, "reference": 603.3}
        out = self.finish()
        self.assertIn("27 751,0 (-0,55% wg QQQ)", out["analysis"]["text_pl"])
        self.assertEqual(out["market"]["change_pl"], "-0,55% · " + u.QQQ_CHANGE_REF)

    def test_restored_market_does_not_reuse_rejected_facts(self):
        self.radar["health"]["auto_fixes"].append("odrzucono nieprawdopodobny skok ceny")
        bad = dict(self.facts, price=35000, move_30m_pts=9999)
        out = sc.finalize(u, self.radar, self.now, facts=bad, calendar=self.calendar)
        self.assertIn("27 751,0", out["analysis"]["text_pl"])
        self.assertNotIn("35 000", out["analysis"]["text_pl"])
        self.assertEqual(sc.check(out, u), [])

    def test_index_closed_market_and_macro(self):
        m = self.radar["market"]
        m.update(symbol="^NDX", label="US100 (^NDX · zamknięcie · nie XTB)",
                 index_close_fallback=True, index_close_label="zamknięcie z 22:00",
                 change_reference="vs zamknięcie ^NDX", day_range_source="^NDX")
        m.pop("change_basis", None)
        self.radar["trend"]["source"] = "^NDX"
        self.calendar = {"events": [
            {"id": "cpi", "title_pl": "Inflacja CPI", "importance": "wysoka",
             "time_utc": (self.now + timedelta(minutes=20)).isoformat()},
            {"id": "old", "title_pl": "Inflacja PPI", "importance": "wysoka",
             "time_utc": (self.now - timedelta(minutes=1)).isoformat()},
        ]}
        out = sc.finalize(u, self.radar, self.now, facts=self.facts, calendar=self.calendar)
        text = out["analysis"]["text_pl"]
        self.assertIn("^NDX: 27 751,0 (-0,16% w ostatniej sesji)", text)
        self.assertIn("w ciągu 60 min makro: Inflacja CPI o 08:06", text)
        self.assertNotIn("Inflacja PPI", text)
        self.assertNotIn("przewagę mają", text)

    def test_day_range_times_are_preserved(self):
        out = sc.finalize(
            u, self.radar, self.now, facts=self.facts, calendar=self.calendar,
            inputs={"day_range_times": {"day_low": "07:30", "day_high": "03:45"}})
        self.assertIn("27 726,8 (07:30) do 27 884,0 (03:45)", out["analysis"]["text_pl"])

    def test_macro_release_and_health_warning_survive(self):
        a = self.radar["analysis"]
        release = "Protokół Fed (07:40), według FinancialJuice: „Fed opisuje niepewność”."
        warning = "Uwaga: dane rynkowe lub połączenie wymagają sprawdzenia."
        a.update(macro_release_pl=release, macro_release_event="fed", health_warning_pl=warning)
        a["text_pl"] += " " + release + " " + warning
        out = self.finish()
        self.assertEqual(out["analysis"]["text_pl"].count(release), 1)
        self.assertEqual(out["analysis"]["text_pl"].count(warning), 1)
        self.assertEqual(self.finish(out)["analysis"]["text_pl"], out["analysis"]["text_pl"])

    def test_gate_cli_rejects_tampering_after_finalization(self):
        good = self.finish()
        bad_price = copy.deepcopy(good)
        bad_price["analysis"]["text_pl"] = bad_price["analysis"]["text_pl"].replace(
            "NQ=F: 27 751,0 (-0,16% od zamknięcia sesji USA)", "NQ=F: 27 733,2 (-0,22% od zamknięcia sesji USA)")
        bad_order = copy.deepcopy(good)
        bad_order["news"].reverse()
        bad_label = copy.deepcopy(good)
        bad_label["market"]["label"] = "US100 NQ=F"
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "radar.json"
            for data, expected in [(good, 0), (bad_price, 1), (bad_order, 1), (bad_label, 1)]:
                p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                r = subprocess.run(
                    [sys.executable, str(Path(sc.__file__)), str(p)],
                    capture_output=True, text=True)
                self.assertEqual(r.returncode, expected, r.stdout + r.stderr)

    def test_news_are_corrected_in_published_snapshot(self):
        fed = {
            "id": "fed-uncertain",
            "title_original": "Fed Minutes: participants noted 'considerable uncertainty' about the extent to which lower energy prices, moderation in AI investment could help reduce inflation",
            "title_pl": "Protokoły Fed: uczestnicy zauważyli dużą niepewność co do wpływu cen energii i AI na inflację",
            "summary_pl": "Jastrzębi ton protokołów Fed podwyższa presję na wyceny technologiczne.",
            "direction": "SPADKOWY", "sentiment_pl": "NIEKORZYSTNA", "impact": 3,
            "published_at": "2026-12-30T20:01+01:00", "ai": "gemini",
        }
        copper = {
            "id": "copper",
            "title_original": "Trump imposes 15% tariff on refined copper imports from January 1",
            "title_pl": "Trump nakłada 15% cło na imporcie rafinowanej miedzi od 1 stycznia",
            "summary_pl": "Nowe cła zwiększają koszty.",
            "direction": "SPADKOWY", "sentiment_pl": "NIEKORZYSTNA", "impact": 2,
            "published_at": "2026-12-31T07:10+01:00", "ai": "gemini",
        }
        self.radar["news"] = [fed, copper]
        out = self.finish()
        by_id = {n["id"]: n for n in out["news"]}
        self.assertEqual([n["id"] for n in out["news"]], ["copper", "fed-uncertain"])
        self.assertEqual(by_id["copper"]["title_pl"], "Trump nakłada 15% cło na import rafinowanej miedzi od 1 stycznia")
        self.assertEqual(by_id["fed-uncertain"]["direction"], "NEUTRALNY")
        self.assertEqual(by_id["fed-uncertain"]["sentiment_pl"], "NEUTRALNA")
        self.assertNotIn("Jastrzębi", by_id["fed-uncertain"]["summary_pl"])
        self.assertEqual(shared_news_score.direction(fed["title_original"]), "NEUTRALNY")
        hawkish = "Fed December meeting minutes show strong lean to more rate hikes"
        self.assertEqual(shared_news_score.direction(hawkish), "SPADKOWY")
        self.assertFalse(news_events.is_uncertain_fed_minutes(
            "Fed Minutes: officials uncertain, most see more rate hikes"))
        self.assertEqual(news_events.fix_tariff_grammar("Firma zarabia na imporcie miedzi."),
                         "Firma zarabia na imporcie miedzi.")

    def test_missing_price_publishes_no_directional_analysis(self):
        self.radar["market"].update(price=0, price_pl="—", data_ok=False)
        out = sc.finalize(u, self.radar, self.now, calendar=self.calendar)
        self.assertIn("Brak aktualnych danych rynkowych", out["analysis"]["text_pl"])


if __name__ == "__main__":
    unittest.main()
