import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_radar as ur  # noqa: E402
import analysis_concrete as ac  # noqa: E402

W = ur.WARSAW


def bars_1m(start: datetime, closes: list, spread: float = 2.0) -> list:
    out = []
    for i, c in enumerate(closes):
        t = int((start + timedelta(minutes=i)).timestamp())
        out.append({"t": t, "o": c, "h": c + spread, "l": c - spread, "c": c})
    return out


class ConcreteAnalysisTests(unittest.TestCase):
    def setUp(self):
        # sesja USA 29.12: 15:30-21:30 PL, cena spada
        start = datetime(2026, 12, 29, 15, 30, tzinfo=W)
        closes = []
        for i in range(360):
            if i < 10:
                closes.append(27900 + i * 4)       # szczyt ok. 15:39
            elif i < 300:
                closes.append(27940 - (i - 10) * 0.8)
            else:
                closes.append(27708 + (i - 300) * 0.5)
        self.bars = bars_1m(start, closes)
        self.now = start + timedelta(minutes=360)
        self.market = {"symbol": "^NDX", "label": "US100 (^NDX · na żywo · nie XTB)", "price": self.bars[-1]["c"],
                       "change_pct": -0.65, "prev_close": 27924.63, "market_open": True,
                       "day_high": 27943.5, "day_low": 27697.8}
        self.trend = {"status": "SPADKOWY", "source": "^NDX", "ema20": 27778.0, "ema50": 27808.0, "rsi14": 41.0,
                      "close_15m": self.bars[-1]["c"], "move_now": {"status": "KONSOLIDACJA"}}
        self.b15 = []
        for i in range(0, len(self.bars), 15):
            chunk = self.bars[i:i + 15]
            self.b15.append({"t": chunk[0]["t"], "o": chunk[0]["o"], "h": max(b["h"] for b in chunk),
                             "l": min(b["l"] for b in chunk), "c": chunk[-1]["c"]})
        t_news = datetime(2026, 12, 29, 20, 57, tzinfo=W)
        self.news = [
            {"id": "a", "title_pl": "Trump podpisuje zakaz eksportu chipów do Chin", "impact": 4,
             "direction": "SPADKOWY", "sentiment_pl": "NIEKORZYSTNA", "_published": t_news},
            {"id": "b", "title_pl": "Drobna notka", "impact": 2, "_published": t_news + timedelta(minutes=20)},
        ]
        self.cal = {"events": [{"title_pl": "Protokół z posiedzenia Fed (FOMC)", "time_utc": "2026-12-30T19:00+00:00",
                                "importance": "wysoka"}]}

    def facts(self, prev=None, **kw):
        args = dict(price_bars_1m=self.bars, price_bars_15m=self.b15, level_bars_15m=self.b15,
                    level_last_price=None, qqq_bars_1m=None, calendar=self.cal, prev_analysis=prev)
        args.update(kw)
        return ac.build_facts(self.market, self.trend, self.news, self.now, **args)

    def test_facts_have_levels_moves_and_times(self):
        f = self.facts()
        self.assertEqual(f["price_source"], "^NDX na żywo")
        self.assertIn("day_high_time", f)
        self.assertIn("day_low_time", f)
        self.assertEqual(f["day_high_time"], "15:40")
        self.assertIsNotNone(f.get("move_30m_pts"))
        self.assertIsNotNone(f.get("move_60m_pts"))
        self.assertGreater(f["move_60m_pts"], 0)
        self.assertTrue(f["support"] or f["resistance"])
        for side in ("support", "resistance"):
            for lv in f[side]:
                if side == "support":
                    self.assertLess(lv["level"], f["price"])
                else:
                    self.assertGreater(lv["level"], f["price"])
        self.assertEqual(f["headlines"][0]["time_pl"], "20:57")
        self.assertEqual(f["headlines"][0]["id"], "a")

    def test_fallback_is_concrete_and_valid(self):
        f = self.facts()
        text = ac.fallback_concrete(f)
        ok, why = ac.validate_analysis(text, f)
        self.assertTrue(ok, why + " | " + text)
        self.assertIn("sprzedający", text)
        self.assertIn("20:57", text)
        self.assertIn("nie XTB", text)
        self.assertNotIn("potwierdzić na wykresie", text)
        self.assertIn(" ", text)  # separator tysięcy

    def test_validation_rejects_missing_levels_and_contradiction(self):
        f = self.facts()
        ok, why = ac.validate_analysis("Rynek jest słaby, a inwestorzy czekają na dalsze informacje o sytuacji.", f)
        self.assertFalse(ok)
        bad = ac.fallback_concrete(f).replace("Tendencja 15m jest spadkowa, przewagę mają sprzedający",
                                              "Tendencja 15m jest wzrostowa, przewagę mają kupujący")
        ok, why = ac.validate_analysis(bad, f)
        self.assertFalse(ok)
        self.assertIn("SPADKOWY", why)
        xtb = ac.fallback_concrete(f).replace("nie XTB", "z XTB")
        self.assertFalse(ac.validate_analysis(xtb, f)[0])

    def test_polish_number_normalization(self):
        self.assertEqual(ac.normalize_pl_numbers("Cena 27746.2 i 27,746.20 oraz 27808"), "Cena 27 746,2 i 27 746,20 oraz 27 808")
        nums = ac.numbers_in("poziom 27 746,2 oraz 27 808")
        self.assertIn(27746.2, nums)
        self.assertIn(27808.0, nums)

    def test_prompt_contains_facts_and_previous(self):
        f = self.facts()
        p = ac.build_analysis_prompt(f, "(21:00) Poprzedni tekst analizy.")
        self.assertIn("Poprzedni tekst analizy.", p)
        self.assertNotIn("(21:00) Poprzedni", p)
        self.assertIn("opory_powyzej", p)
        self.assertIn("20:57", p)
        self.assertIn("SPADKOWY", p)
        self.assertIn("nie XTB", p)

    def test_material_change(self):
        f = self.facts()
        self.assertTrue(ac.material_change({}, f, self.now)[0])
        prev = {"concrete": True, "analysis_version": ac.ANALYSIS_VERSION, "facts_sig": ac.facts_sig(f), "generated_at": self.now.isoformat()}
        self.assertFalse(ac.material_change(prev, f, self.now + timedelta(minutes=5))[0])
        f2 = dict(f, price=f["price"] * 1.002)
        self.assertTrue(ac.material_change(prev, f2, self.now + timedelta(minutes=5))[0])
        f3 = dict(f, trend="KONSOLIDACJA")
        self.assertTrue(ac.material_change(prev, f3, self.now + timedelta(minutes=5))[0])
        self.assertTrue(ac.material_change(prev, f, self.now + timedelta(minutes=31))[0])

    def test_qqq_levels_scaled_to_price(self):
        market = dict(self.market, symbol="NQ=F", label="US100 (NQ=F · opóźnienie ok. 10 min · nie XTB)", price=28000.0)
        trend = dict(self.trend, source="QQQ", ema20=610.0, ema50=612.0, close_15m=608.0)
        qqq15 = [dict(b, h=b["h"] / 45.8, l=b["l"] / 45.8, c=b["c"] / 45.8, o=b["o"] / 45.8) for b in self.b15]
        qqq1 = [dict(b, c=b["c"] / 45.8, h=b["h"] / 45.8, l=b["l"] / 45.8) for b in self.bars]
        f = ac.build_facts(market, trend, self.news, self.now, price_bars_1m=None, price_bars_15m=self.b15,
                           level_bars_15m=qqq15, level_last_price=qqq15[-1]["c"], qqq_bars_1m=qqq1,
                           calendar=self.cal, prev_analysis=None)
        self.assertEqual(f["levels_scaled_from"], "QQQ")
        self.assertGreater(f["ema20_level"], 20000)
        self.assertEqual(f["move_source"], "QQQ")
        self.assertIn("NQ=F", f["price_source"])
        text = ac.fallback_concrete(f)
        self.assertTrue(ac.validate_analysis(text, f)[0], text)

    def test_upcoming_event_within_hours(self):
        now = datetime(2026, 12, 30, 17, 0, tzinfo=W)
        f = ac.build_facts(self.market, self.trend, self.news, now, price_bars_1m=self.bars, price_bars_15m=self.b15,
                           level_bars_15m=self.b15, level_last_price=None, qqq_bars_1m=None,
                           calendar=self.cal, prev_analysis=None)
        self.assertEqual(f["next_event"]["time_pl"], "20:00")
        self.assertIn("20:00", ac.fallback_concrete(f))


if __name__ == "__main__":
    unittest.main()
