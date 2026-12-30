import json
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as ur


class StaleNqTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 30, 13, 41, tzinfo=ur.WARSAW)
        self.stale = self.meta(37, 28147.5, 28184.75)
        self.fresh = dict(self.meta(11, 28165.25, 28020.75),
                          regularMarketDayHigh=28173.0, regularMarketDayLow=27973.5)

    def meta(self, age, price, prev):
        return {"regularMarketTime": int((self.now - timedelta(minutes=age)).timestamp()),
                "regularMarketPrice": price, "previousClose": prev}

    def frame(self, age=26, count=70):
        end = self.now - timedelta(minutes=age)
        idx = pd.date_range(end=end, periods=count, freq="15min")
        return pd.DataFrame({"Open": 28150.0, "High": 28170.0, "Low": 28140.0,
                             "Close": 28160.0}, index=idx)

    def response(self, meta):
        return json.dumps({"chart": {"result": [{"meta": meta}]}}).encode()

    def test_fresh_quote_does_not_make_extra_requests(self):
        with mock.patch.object(ur, "http_get") as get:
            self.assertEqual(ur.recover_stale_nq_meta(self.fresh, self.frame(), self.now), self.fresh)
            get.assert_not_called()

    def test_recovers_complete_newer_quote(self):
        with mock.patch.object(ur, "http_get", side_effect=[
            self.response(self.stale), OSError("timeout"), self.response(self.fresh)
        ]):
            got = ur.recover_stale_nq_meta(self.stale, self.frame(), self.now)
        self.assertEqual(got, self.fresh)

    def test_all_failures_preserve_stale_warning(self):
        with mock.patch.object(ur, "http_get", return_value=self.response(self.stale)) as get:
            got = ur.recover_stale_nq_meta(self.stale, self.frame(), self.now)
        self.assertEqual(got, self.stale)
        self.assertEqual(get.call_count, 4)

    def test_earlier_difference_against_existing_bars(self):
        behind = self.meta(22, 28147.5, 28184.75)
        with mock.patch.object(ur, "http_get", return_value=self.response(self.fresh)) as get:
            got = ur.recover_stale_nq_meta(behind, self.frame(age=16), self.now)
        self.assertEqual(got, self.fresh)
        self.assertEqual(get.call_count, 1)

    def test_closed_market_unchanged(self):
        weekend = datetime(2027, 1, 2, 12, 0, tzinfo=ur.WARSAW)
        with mock.patch.object(ur, "http_get") as get:
            self.assertEqual(ur.recover_stale_nq_meta(self.stale, self.frame(), weekend), self.stale)
            get.assert_not_called()

    def test_fetch_market_uses_recovered_price_and_daily_change(self):
        ticker = mock.Mock()
        ticker.history.return_value = self.frame()
        yf = mock.Mock()
        yf.Ticker.return_value = ticker

        def get(url, timeout=20):
            return self.response(self.stale if "query1" in url else self.fresh)

        with mock.patch.dict(sys.modules, {"yfinance": yf}), \
             mock.patch.object(ur, "http_get", side_effect=get), \
             mock.patch.object(ur, "now_utc", return_value=self.now):
            got = ur.fetch_market()
        self.assertFalse(got["data_stale"])
        self.assertEqual(got["price"], 28165.25)
        self.assertEqual(got["prev_close"], 28020.75)
        self.assertGreater(got["change_pct"], 0)
        self.assertEqual(got["day_high"], 28173.0)

    def test_missing_primary_metadata_recovers(self):
        with mock.patch.object(ur, "http_get", return_value=self.response(self.fresh)):
            self.assertEqual(ur.recover_stale_nq_meta({}, self.frame(), self.now), self.fresh)


if __name__ == "__main__":
    unittest.main()
