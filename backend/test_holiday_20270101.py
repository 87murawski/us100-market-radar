import copy
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as u
import analysis_concrete as ac
import futures_fallback as ff
import news_events as ne
import news_group_periods as ng
import news_quality_evening as evening
import reference_close as rc
import shared_news_score as ss


def dt(s):
    return datetime.fromisoformat(s).astimezone(timezone.utc)


def news(title, when="2026-12-31T22:19+01:00", **kw):
    n = {
        "id": title,
        "title_original": title,
        "title_pl": kw.pop("title_pl", "Przetłumaczona wiadomość"),
        "published_at": when,
        "source": "FinancialJuice",
        "url": "https://www.financialjuice.com/" + str(abs(hash(title))),
        "impact": 3,
        "direction": "NEUTRALNY",
        "sentiment_pl": "NEUTRALNA",
        "summary_pl": "Wiadomość rynkowa.",
        "category": "RYNEK",
    }
    n.update(kw)
    return n


def stamp(s):
    return int(dt(s).timestamp())


class HolidayDataTests(unittest.TestCase):
    def setUp(self):
        self.now = dt("2027-01-01T09:26+01:00")
        self.daily = {
            "2026-12-29": {"close": 28020.75, "high": 28196, "low": 27800},
            "2026-12-30": {"close": 27819.25, "high": 28196, "low": 27700},
            "2026-12-31": {"close": 27493.25, "high": 27884, "low": 27267},
        }
        self.quote_prev = 27819.25
        self.minute = [
            self.bar("2026-12-31T03:55+01:00", 27884),
            self.bar("2026-12-31T18:43+01:00", 27267),
            self.bar("2026-12-31T21:59+01:00", 27500.25),
            self.bar("2026-12-31T22:00+01:00", 27489.50),
            self.bar("2026-12-31T22:01+01:00", 27492),
            self.bar("2026-12-31T22:59+01:00", 27471),
            self.bar("2027-01-01T00:01+01:00", 27471),
            self.bar("2027-01-01T03:18+01:00", 27471),
        ]
        self.patches = [
            mock.patch.object(u, "http_get", side_effect=self.http),
            mock.patch.object(u, "now_utc", side_effect=lambda: self.now),
            mock.patch.object(u, "log", lambda *a: None),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        rc.start(u, self.now, {})
        self.addCleanup(rc.stop)

    def bar(self, when, price):
        return {"tradeTimeinMills": stamp(when) * 1000, "open": price, "high": price,
                "low": price, "close": price, "volume": 10}

    def http(self, url, timeout=10):
        if "quote.cnbc.com" in url:
            q = {"symbol": "@ND.1", "last": "27,471.00", "last_time": "2026-12-31",
                 "previous_day_closing": str(self.quote_prev), "high": "27,884.00",
                 "low": "27,267.00", "settleDate": "2026-12-31", "settlePrice": "27493.25"}
            return json.dumps({"FormattedQuoteResult": {"FormattedQuote": [q]}})
        if "ts-api.cnbc.com" in url:
            if "/1M.json" in url:
                return json.dumps({"barData": {"priceBars": []}})
            return json.dumps({"barData": {"priceBars": self.minute}})
        if "yahoo.com" in url and "interval=1d" in url:
            keys = list(self.daily)
            ts = [stamp(k + "T00:00-05:00") for k in keys]
            return json.dumps({"chart": {"result": [{
                "meta": {"symbol": "NQ=F"}, "timestamp": ts,
                "indicators": {"quote": [{
                    "close": [self.daily[k]["close"] for k in keys],
                    "high": [self.daily[k]["high"] for k in keys],
                    "low": [self.daily[k]["low"] for k in keys],
                }]}}]}})
        raise RuntimeError("offline test")

    def frame(self):
        bars = []
        for b in self.minute:
            p = float(b["close"])
            bars.append({"t": b["tradeTimeinMills"] // 1000, "o": p, "h": p, "l": p, "c": p})
        return ff.frame_from_bars(bars)

    def market(self):
        m = {"symbol": "NQ=F", "price": 27471.0, "m15": self.frame(),
             "last_trade_time": dt("2027-01-01T03:18+01:00"),
             "prev_close": 27476.75, "change_pct": -0.021,
             "change_reference": u.NQ_SESSION_CHANGE_REF,
             "day_high": 27471.0, "day_low": 27471.0, "market_open": False}
        return m

    def apply(self):
        m = self.market()
        with mock.patch.object(u, "fetch_chart", side_effect=RuntimeError("offline")), \
             mock.patch.object(ff, "apply", side_effect=lambda u_, market, *a: market):
            u.apply_realtime_sources(m, self.now)
        return m

    def test_cnbc_closed_period_bars_are_ignored(self):
        bars = ff.cnbc_bars(u, "1D", self.now)
        self.assertEqual(bars[-1]["t"], stamp("2026-12-31T22:59+01:00"))
        c = ff._cnbc_chart(u, "1D", self.now)
        self.assertEqual((c["day_low"], c["day_high"]), (27267, 27884))

    def test_closed_market_reports_full_completed_session(self):
        m = self.apply()
        self.assertFalse(m["market_open"])
        self.assertEqual(m["last_trade_time"], dt("2026-12-31T22:45+01:00"))
        self.assertEqual(m["closed_session_change"], "2026-12-31")
        self.assertEqual(m["prev_close"], 27819.25)
        self.assertAlmostEqual(m["change_pct"], -1.2518, places=3)
        self.assertEqual((m["day_low"], m["day_high"]), (27267, 27884))
        problems, report = rc.validate(u, m, now=self.now)
        self.assertEqual(problems, [])
        self.assertEqual(report["value"], 27819.25)
        self.assertIn("CNBC notowanie", report["checks"][0]["sources"])
        f = ac.build_facts(m, {"status": u.TREND_NEUTRAL}, [], self.now,
                           price_bars_1m=[], price_bars_15m=ac.frame_bars(m["m15"]),
                           level_bars_15m=[], level_last_price=None, qqq_bars_1m=[],
                           calendar={}, prev_analysis=None)
        text = ac.fallback_concrete(f)
        self.assertIn("-1,25%, sesja 31.12", text)
        self.assertNotIn("% dziś", text)
        self.assertIn("zakres sesji 31.12:", text)
        self.assertNotIn("(00:00)", text)

    def test_independent_reference_mismatch_is_not_ok(self):
        m = self.apply()
        self.quote_prev = 27840.00
        rc.start(u, self.now, {})
        problems, report = rc.validate(u, m, now=self.now)
        self.assertTrue(problems)
        self.assertEqual(report["status"], "error")
        self.assertEqual(report["checks"][0]["cnbc"], 27840.00)

    def test_cash_close_uses_minute_before_close_and_reports_actual_reference(self):
        when = dt("2026-12-31T22:30+01:00")
        self.now = when
        rc.start(u, when, {})
        self.assertEqual(rc.nq_cash(u, self.frame(), when), 27500.25)
        def market(ref):
            return {"symbol": "NQ=F", "price": 27471.0, "prev_close": ref,
                    "change_pct": (27471 / ref - 1) * 100,
                    "change_reference": u.NQ_SESSION_CHANGE_REF,
                    "change_basis": {"symbol": "NQ=F", "price": 27471.0,
                                     "reference": ref, "reference_date": "2026-12-31"}}
        problems, report = rc.validate(u, market(27476.75), now=when)
        self.assertTrue(problems)
        self.assertEqual(report["status"], "error")
        problems, report = rc.validate(u, market(27500.25), now=when)
        self.assertEqual(problems, [])
        self.assertEqual(report["value"], 27500.25)

    def test_weekend_and_sunday_reopening_reference_dates(self):
        from datetime import date
        self.assertEqual(rc.closed_futures_day(u, {"last_trade_time": dt("2027-01-04T22:59+01:00")},
                                               dt("2027-01-04T23:30+01:00")), date(2026, 12, 31))
        self.assertEqual(rc.closed_futures_day(u, {"last_trade_time": dt("2027-01-08T22:59+01:00")},
                                               dt("2027-01-10T12:00+01:00")), date(2027, 1, 7))
        self.assertTrue(u.schedule_open(dt("2027-01-04T00:00+01:00")))

    def facts(self, items, now):
        m = self.market()
        m["last_trade_time"] = dt("2026-12-31T22:59+01:00")
        m["market_open"] = u.schedule_open(now)
        return ac.build_facts(m, {"status": u.TREND_NEUTRAL}, items, now,
                              price_bars_1m=[], price_bars_15m=[], level_bars_15m=[],
                              level_last_price=None, qqq_bars_1m=[], calendar={}, prev_analysis=None)

    def test_analysis_keeps_important_post_close_news_during_holiday(self):
        tariff = news("White House on Canada: Necessary and appropriate to increase to 35% ad valorem tariffs imposed on passenger vehicles that are products of Canada",
                      title_pl="Biały Dom: Podniesienie cła na kanadyjskie samochody osobowe do 35%")
        f = self.facts([tariff], dt("2027-01-03T12:00+01:00"))
        self.assertEqual(len(f["headlines"]), 1)
        self.assertEqual(f["headlines"][0]["time_pl"], "31.12 22:19")
        old = dict(tariff, published_at="2026-12-31T15:00+01:00")
        self.assertEqual(self.facts([old], self.now)["headlines"], [])
        during = dt("2027-01-04T17:00+01:00")
        self.assertEqual(self.facts([tariff], during)["headlines"], [])


class HolidayNewsTests(unittest.TestCase):
    def setUp(self):
        ne.SUPPRESSED.clear()
        self.addCleanup(ne.SUPPRESSED.clear)

    def items(self):
        return [
            news("Nvidia stock drops 42% from all-time high, leads US selloff", "2027-01-01T06:59+01:00",
                 title_pl="akcje Nvidii spadają o 42% z najwyższego poziomu w historii, co prowadzi do wyprzedaży w USA"),
            news("NVIDIA shares fall 28% in one year; Wall Street bets on a rebound", "2027-01-01T06:50+01:00"),
            news("Stock Market Today, Dec. 31: Nvidia Ends 2026 Down Amid AI Chip Probe Fallout", "2026-12-31T23:39+01:00"),
            news("Nasdaq, Dow Jones, S&P 500 Fall for Fourth Session as Wall Street Ends 2026 Lower; 3 Factors Behind the Sell-Off", "2027-01-01T06:17+01:00"),
            news("Stocks end tumultuous year on a low note, oil surges on Iran war fears", "2026-12-31T23:46+01:00"),
            news("Wall Street closes 2026 with weakest gains in four years as S&P 500 logs rare losing streak", "2026-12-31T23:34+01:00"),
            news("Stocks Slide as Oil Surges on Fresh War Worries", "2026-12-31T22:45+01:00"),
            news("Trump to impose 35% tariff on Canadian auto imports", "2027-01-01T00:08+01:00"),
            news("Canada's PM Carney: tariff measures are completely unjustified and breach U.S. commitments under Canada-US-Mexico pact", "2027-01-01T00:00+01:00"),
            news("White House: For Canadian passenger vehicles and core automobile parts that qualify for preferential treatment under USMCA, tariff will only apply to value of non-US content",
                 "2026-12-31T22:38+01:00", title_pl="Biały Dom: cło obejmie wyłącznie komponenty spoza USA"),
            news("White House posts revised proclamation removing reference to 35% tariffs on Canadian passenger vehicles and core auto parts",
                 "2026-12-31T22:25+01:00", title_pl="Biały Dom publikuje zmienioną proklamację"),
            news("White House on Canada: Necessary and appropriate to increase to 35% ad valorem tariffs imposed on passenger vehicles that are products of Canada",
                 "2026-12-31T22:19+01:00", title_pl="Biały Dom: Podniesienie cła na kanadyjskie samochody osobowe do 35%"),
            news("Trump: likely to strike a deal with Canada", "2027-01-01T02:55+01:00"),
        ]

    def test_duplicates_across_midnight_are_merged_and_details_remain(self):
        original = self.items()
        out = ne.cleanup(copy.deepcopy(original))
        titles = [n["title_original"] for n in out]
        self.assertEqual(len(out), 3, titles)
        tariff = next(n for n in out if "tariff" in n["title_original"].lower())
        self.assertEqual(tariff["published_at"], "2026-12-31T22:19+01:00")
        self.assertIn("komponenty spoza USA", tariff["summary_pl"])
        self.assertIn("zmienioną proklamację", tariff["summary_pl"])
        again = ne.cleanup(copy.deepcopy(out))
        self.assertEqual([n["summary_pl"] for n in again], [n["summary_pl"] for n in out])
        hidden = evening.phone_suppressions(original, out, dt("2027-01-01T06:55+01:00"))
        for n in original:
            if n["title_original"] not in titles:
                self.assertIn(n["title_original"], hidden)
        self.assertTrue(any(n["title_original"] == "Trump: likely to strike a deal with Canada" for n in out))

    def test_distinct_events_remain_separate(self):
        a = news("Trump to impose 35% tariff on Canadian auto imports")
        others = [
            news("Trump to impose 50% tariff on Canadian auto imports", "2027-01-01T01:00+01:00"),
            news("Trump suspends 35% tariff on Canadian auto imports", "2027-01-01T01:00+01:00"),
            news("Trump to impose 35% tariff on Mexican auto imports", "2027-01-01T01:00+01:00"),
            news("Trump to impose 35% tariff on Canadian steel imports", "2027-01-01T01:00+01:00"),
            news("Trump to impose 35% tariff on Canadian auto imports next week", "2027-01-04T12:00+01:00"),
        ]
        for b in others:
            self.assertFalse(ng.same(a, b), b["title_original"])
        recap = news("NVIDIA shares fall 28% in one year; Wall Street bets on a rebound")
        earnings = news("Nvidia shares fall after earnings miss", "2027-01-01T06:00+01:00")
        self.assertFalse(ng.same(recap, earnings))
        down = news("Wall Street ends 2026 lower")
        up = news("Wall Street starts 2027 higher as stocks rally", "2027-01-04T16:00+01:00")
        self.assertFalse(ng.same(down, up))

    def test_translation_corrections(self):
        n = news("Traders expect three Fed rate hikes by June as inflation risks rise",
                 title_pl="Tracerzy oczekują trzech podwyżek stóp przez Fed do czerwca")
        ne.correct_wording(n)
        self.assertEqual(n["title_pl"], "Traderzy oczekują trzech podwyżek stóp przez Fed do czerwca")
        for title in ("akcje Nvidii spadają", "„giełdy kończą rok na minusie", "żółte metale drożeją"):
            fixed = ng.polish("Nvidia shares fall", title, headline=True)
            first = fixed.lstrip("„")[0]
            self.assertEqual(first, first.upper())
        self.assertEqual(ng.polish("Nvidia", "iPhone is new", headline=True), "iPhone is new")

    def test_labels(self):
        cases = json.loads(Path(__file__).with_name("testdata_labels_20270101.json").read_text())
        labels = {"WZROSTOWY": "KORZYSTNA", "SPADKOWY": "NIEKORZYSTNA", "NEUTRALNY": "NEUTRALNA"}
        import snapshot_consistency
        for title, direction in cases:
            with self.subTest(title=title):
                self.assertEqual(ss.direction(title), direction)
                initial = ss.direction(title)
                n = news(title, direction=initial, sentiment_pl=labels[initial])
                ne.correct(n)
                evening.correct(n)
                self.assertEqual(n["direction"], direction)
                self.assertEqual(n["sentiment_pl"], snapshot_consistency.SENTIMENT[direction])
                self.assertEqual(n["sentiment_pl"], labels[direction])
