import copy
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as u
import health_check as hc
import test_futures_fallback_20261230 as base


class ChangeReferenceTests(unittest.TestCase):
    def setUp(self):
        self.case = base.FuturesFallbackTests("test_stale_yahoo_uses_current_cnbc")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def run_market(self, m=None):
        m = m or self.case.market()
        info = u.apply_realtime_sources(m, self.case.now)
        r, f = self.case.health(m, info)
        return m, info, r, f

    def check(self, market, info):
        fixes = []
        return hc.change_reference_issues(u, market, info, self.case.now, fixes), fixes

    def published(self):
        m, info, r, f = self.run_market()
        out = copy.deepcopy(r["market"])
        out["change_from"] = m.get("change_from")
        out["change_reference"] = m.get("change_reference")
        out["change_pl"] = f"{u.pl_pct(out['change_pct'])} · {out['change_reference']}"
        if m.get("change_basis"):
            out["change_basis"] = dict(m["change_basis"])
        return m, info, out, f

    def test_qqq_change_is_labeled_as_qqq(self):
        m, info, out, f = self.published()
        self.assertEqual(out["change_reference"], u.QQQ_CHANGE_REF)
        self.assertIn("QQQ", out["change_pl"])
        self.assertNotIn("^NDX", out["change_pl"])
        self.assertIn("QQQ", m["note"])
        self.assertIn("wg QQQ", __import__("analysis_concrete").fallback_concrete(f))
        self.assertEqual(self.check(out, info)[0], [])

    def test_futures_at_cash_close(self):
        with mock.patch.object(u, "qqq_live_change", return_value=None),              mock.patch.object(u, "nq_cash_close_ref", return_value=27900.0):
            m, info, out, _ = self.published()
        self.assertEqual(m["change_reference"], u.NQ_SESSION_CHANGE_REF)
        self.assertAlmostEqual(m["change_pct"], (m["price"] / 27900.0 - 1) * 100)
        self.assertEqual(self.check(out, info)[0], [])

    def test_futures_settlement_preserved_without_other_reference(self):
        with mock.patch.object(u, "qqq_live_change", return_value=None),              mock.patch.object(u, "nq_cash_close_ref", return_value=None):
            m, info, out, _ = self.published()
        self.assertEqual(m["change_reference"], u.NQ_CHANGE_REF)
        self.assertAlmostEqual(m["change_pct"], (m["price"] / 28020.75 - 1) * 100)
        self.assertEqual(self.check(out, info)[0], [])

    def test_old_index_label_is_corrected(self):
        _, info, out, _ = self.published()
        out["change_reference"] = u.NDX_CHANGE_REF
        out["change_pl"] = f"{u.pl_pct(out['change_pct'])} · {u.NDX_CHANGE_REF}"
        problems, fixes = self.check(out, info)
        self.assertEqual(out["change_reference"], u.QQQ_CHANGE_REF)
        self.assertTrue(fixes)
        self.assertEqual(problems, [])

    def test_index_reference_mismatch_detected(self):
        n = self.case.ndx
        market = {
            "symbol": "^NDX", "price": 27555.2, "prev_close": 27000.0,
            "change_pct": (27555.2 / 27000.0 - 1) * 100,
            "change_reference": u.NDX_CHANGE_REF,
        }
        market["change_pl"] = f"{u.pl_pct(market['change_pct'])} · {u.NDX_CHANGE_REF}"
        problems, _ = self.check(market, {"ndx": n})
        self.assertTrue(any("^NDX" in p for p in problems))

        market["prev_close"] = n["prev_close"]
        market["change_pct"] = (market["price"] / n["prev_close"] - 1) * 100
        market["change_pl"] = f"{u.pl_pct(market['change_pct'])} · {u.NDX_CHANGE_REF}"
        self.assertEqual(self.check(market, {"ndx": n})[0], [])

    def test_qqq_mismatch_is_reported_by_health(self):
        m = self.case.market()
        info = u.apply_realtime_sources(m, self.case.now)
        r, f = self.case.health(m, info)
        published = r["market"]
        published["change_from"] = "QQQ"
        published["change_reference"] = m["change_reference"]
        published["change_basis"] = m["change_basis"]
        published["prev_close"] = published["price"]
        published["change_pct"] = 0.0
        published["change_pl"] = f"{u.pl_pct(0.0)} · {published['change_reference']}"
        result, _ = hc.run(u, r, {}, self.case.now, facts=f, live_info=info, dry=True)
        self.assertIn("change_reference", [i["code"] for i in result["health"]["issues"]])


if __name__ == "__main__":
    unittest.main()
