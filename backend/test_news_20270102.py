import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import news_durable as nd
import news_events as ne
import news_filter as nf
import shared_news_score as ss
import impact_scale
from test_durable_news_20270101 import item, NOW

class JanuarySecondNews(unittest.TestCase):
    def setUp(self):
        self.saved = dict(ne.SUPPRESSED)
        ne.SUPPRESSED.clear()

    def tearDown(self):
        ne.SUPPRESSED.clear()
        ne.SUPPRESSED.update(self.saved)

    def test_threatened_agreements_and_technology_restrictions(self):
        titles = [
            "US restricts China's access to AI chips after Nvidia row, puts trade truce at risk",
            "Gaza ceasefire comes under strain as at least 18 Palestinians die and Iran reports burning tankers near Hormuz",
            "US-China trade truce comes under pressure",
            "New tariffs put trade deal at risk",
            "Iran threatens to undermine ceasefire",
            "China threatens ceasefire with new missile launches",
            "China restricts exports of rare earths to the US",
            "Washington tightens export controls on advanced semiconductors",
            "Iran truce is in jeopardy",
        ]
        for i,t in enumerate(titles):
            with self.subTest(t=t):
                self.assertEqual(ss.direction(t), "SPADKOWY")
                for direction in ("WZROSTOWY","NEUTRALNY"):
                    n=item(i,t,direction=direction)
                    out=ne.cleanup([n])
                    self.assertEqual(len(out),1)
                    self.assertEqual(out[0]["direction"],"SPADKOWY")
                    self.assertEqual(out[0]["sentiment_pl"],"NIEKORZYSTNA")
                    again=ne.cleanup(copy.deepcopy(out))
                    self.assertEqual(again[0]["title_pl"],out[0]["title_pl"])
                    self.assertEqual(again[0]["direction"],"SPADKOWY")

    def test_positive_agreements_and_market_moves_remain_positive(self):
        for t in [
            "US and China sign new trade truce",
            "Israel and Hamas agree new ceasefire",
            "Nasdaq rallies as US restricts China's access to AI chips",
            "Trump calls off strikes on Iran",
            "Fed cuts interest rates by 50 basis points",
        ]:
            with self.subTest(t=t):
                self.assertEqual(ss.direction(t),"WZROSTOWY")

    def test_announced_military_attacks_have_high_impact(self):
        for t in [
            "Trump says the U.S. has launched airstrikes against Iran",
            "Trump says US struck Iran in missile, aerial and drone attack",
            "U.S. and Israel launch new strikes against Iran",
            "President Trump says US and Israel have launched joint campaign against Iran",
            "Pentagon confirms US military has started strikes on Iran",
            "Trump: US has launched strikes on Iran",
        ]:
            with self.subTest(t=t):
                self.assertEqual(impact_scale.base_score({"title_original":t}),(5,"poważny atak wojskowy"))
                self.assertEqual(ss.direction(t),"SPADKOWY")

    def test_speculation_and_denials_are_not_major_attacks(self):
        for t in [
            "Trump says US has not launched airstrikes against Iran",
            "Trump says US could launch attacks on Iran",
            "Trump says US will not attack Iran",
            "Trump calls off strikes on Iran",
            "Pentagon denies US has launched airstrikes against Iran",
            "Oil rises after Trump says the U.S. has launched airstrikes against Iran",
        ]:
            with self.subTest(t=t):
                self.assertNotEqual(impact_scale.base_score({"title_original":t})[1],"poważny atak wojskowy")

    def test_secondary_company_articles_hidden_from_phone_too(self):
        titles=[
            "NVIDIA Stock And California Tech Shares After The Tax Fight ముగ",
            "Apple shares after the tariff dispute",
            "Foxconn cooperating with probe after report of Nvidia chip theft",
            "Microsoft’s Hotmail and Flash Shares Would Be $10B or More",
            "Apple's early products would be worth $5 billion today",
        ]
        for i,t in enumerate(titles):
            with self.subTest(t=t):
                self.assertTrue(nd.reason(t))
                self.assertFalse(nf.classify(t)["keep"])
                dropped=[]
                self.assertEqual(nd.select([item(i,t)],NOW,remember=dropped.append,final=True),[])
                self.assertEqual(len(dropped),1)

    def test_major_company_events_remain(self):
        for t in [
            "Nvidia beats earnings estimates and raises guidance",
            "Microsoft shares fall 6% after major cloud outage",
            "Apple shares fall after disappointing earnings",
            "US launches antitrust investigation into Microsoft",
            "Nvidia announces $20 billion acquisition",
        ]:
            with self.subTest(t=t):
                self.assertEqual(nd.reason(t),"")

    def test_translation_keeps_risk_and_removes_publisher_prefix(self):
        n=item(1,"US restricts China's access to AI chips after Nvidia row, puts trade truce at risk",
               pl="USA ograniczają Chinom dostęp do chipów AI po aferze z Nvidia")
        out=ne.cleanup([n])[0]
        self.assertIn("rozejm handlowy jest zagrożony",out["title_pl"])
        once=out["title_pl"]
        self.assertEqual(ne.cleanup([out])[0]["title_pl"],once)
        n=item(2,"Shafaq News..Unidentified projectile falls near tanker off Oman coast",
               pl="Shafaq News. Niezidentyfikowany pocisk spada w pobliżu tankowca u wybrzeży Omanu")
        self.assertEqual(ne.cleanup([n])[0]["title_pl"],
                         "Niezidentyfikowany pocisk spada w pobliżu tankowca u wybrzeży Omanu")

    def test_analysis_keeps_major_attack_over_later_secondary_news(self):
        import analysis_concrete as ac
        market = {
            "symbol": "NQ=F", "price": 27471.0, "price_pl": "27 471,0",
            "change_pct": -1.25, "market_open": False, "data_ok": True,
            "price_provider": "Yahoo Finance",
        }
        trend = {"status": "BRAK PRZEWAGI", "rsi14": 51}
        news = [
            item(1, "Trump says the U.S. has launched airstrikes against Iran", hours=2,
                 impact=5, pl="Trump twierdzi, że USA przeprowadziły naloty na Iran"),
            item(2, "Iran says 7 oil tankers hit mines, caught fire in Strait of Hormuz", hours=1,
                 impact=3, pl="Tankowce uderzyły w miny morskie w Cieśninie Ormuz"),
        ]
        f = ac.build_facts(market, trend, news, NOW, price_bars_1m=[], price_bars_15m=[], level_bars_15m=[], level_last_price=None, qqq_bars_1m=[], calendar={}, prev_analysis=None)
        self.assertEqual(f["headlines"][0]["id"], "1")
