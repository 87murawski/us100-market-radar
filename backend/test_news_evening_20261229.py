import unittest
import news_filter as nf

class EveningNewsTests(unittest.TestCase):
    def test_minor_news_removed(self):
        for title in (
            "Cathie Wood Bets $9 Million on Tech Stock as Nvidia Slumps",
            "Jensen Huang Transfers 933,000 Nvidia Shares for No Consideration at Year-End; Family Trust Holdings Rise by 32.96 Million Shares",
            "CNA938 Rewind - Stock take today: Trump tariffs loom, markets resilience hangs in the air",
            "Apple (AAPL) Surged Following Record June Quarter Revenue and iPhone Growth",
            "Tusk: Poland prepared to host US military base at any time",
            "Tusk: Drone that crashed in Poland was Russian",
            "US regulator expands Tesla door handle probe to 3.7 million vehicles",
        ):
            with self.subTest(title=title):
                self.assertFalse(nf.is_relevant(title))

    def test_important_news_preserved(self):
        for title in (
            "US launches airstrikes on Iran",
            "Cuba's foreign minister Rodriguez: Cuba severs diplomatic ties with US.",
            "Wall Street falls as Google AI code theft, Cuba tensions weigh on stocks",
            "Apple reports record quarterly revenue as iPhone sales surge",
            "Nvidia shares slide sharply as Jensen Huang scandal and federal probes rattle investors",
        ):
            with self.subTest(title=title):
                self.assertTrue(nf.is_relevant(title))

    def test_repeated_stories(self):
        groups = [
            [
                "Apple Wants CXMT Chips, and The Pentagon Just Took It Off the China Military List",
                "Plot Twist: Trump’s Pentagon Drops China’s CXMT From Its Blacklist. Micron Falls, but CXMT’s HBM Trails by a Generation",
                "Dropping CXMT From the Blacklist Makes It Easier for Apple to Buy Chinese Memory. Micron’s Phone Pullback Looks Timely",
            ],
            [
                "Wall Street Futures Lean Lower Amid Higher Bond Yields",
                "U.S. Futures Fall as Treasury Yields Hit Four-Week High",
                "Wall Street Futures Slip As Bond Yields Rise",
            ],
        ]
        for group in groups:
            self.assertEqual(len({nf.story_key(t) for t in group}), 1)
            self.assertTrue(nf.story_key(group[0]))
            self.assertEqual(len(nf.collapse_stories(group, lambda x: x, lambda x: 3)), 1)
        self.assertNotEqual(nf.story_key("US Futures Rise as Bond Yields Fall"), nf.story_key(groups[1][0]))
        self.assertNotEqual(nf.story_key("China retaliates after US drops CXMT from blacklist"), "us-military-list-removal")

    def test_translations(self):
        cases = [
            ("S&P 500 slips at the open as China chip curbs and Treasury yields weigh on Wall Street",
             "S&P 500 traci na otwarciu, gdy na Wall Street odbijają się spadki cen chipów w Chinach i rentowności obligacji skarbowych",
             "S&P 500 traci na otwarciu pod presją ograniczeń dotyczących chipów dla Chin i rentowności amerykańskich obligacji"),
            ("Stocks Churn, Bonds Fall in Run-Up to Fed Minutes: Markets Wrap",
             "Akcje wahają się, obligacje spadają w oczekiwaniu na minutes Fed",
             "Akcje wahają się, obligacje spadają w oczekiwaniu na protokół z posiedzenia Fed"),
            ("Stock Futures Fall as Investors Assess Renewed Geopolitical Tensions",
             "Kontrakty terminowe spadają, gdy inwestorursi oceniają odnowione napięcia geopolityczne",
             "Kontrakty terminowe spadają, gdy inwestorzy oceniają odnowione napięcia geopolityczne"),
            ("S&P 500 Futures Fall in Premarket Trading; Lincoln National, IonQ Lead",
             "Spadek kontraktów terminowych na S&P 500; Lincoln National, kierownik IonQ",
             "Spadek kontraktów terminowych na S&P 500; największe spadki notują Lincoln National i IonQ"),
            ("Tougher US chip curbs test trade truce",
             "Ostrożniejsze ograniczenia dotyczące chipów",
             "zaostrzone ograniczenia dotyczące chipów"),
        ]
        for original, before, expected in cases:
            with self.subTest(original=original):
                out = nf.fix_market_translation(original, before)
                self.assertEqual(out.lower(), expected.lower())
                self.assertEqual(nf.fix_market_translation(original, out), out)
        summary = "Wyższe rentowności obligacji obciążają wyceny spółek."
        self.assertEqual(nf.fix_market_translation(cases[0][0], summary), summary)

class GoogleTheftTranslationTests(unittest.TestCase):
    def test_google_is_victim(self):
        original = "Wall Street falls as Google AI code theft, Cuba tensions weigh on stocks"
        wrong = "Wall Street spada z powodu kradzieży kodu AI przez Google i napięć wokół Kuby"
        self.assertEqual(nf.fix_market_translation(original, wrong),
                         "Wall Street spada z powodu kradzieży kodu AI w Google i napięć wokół Kuby")
        correct = "Kradzież kodu przez Google jest tematem pozwu"
        self.assertEqual(nf.fix_market_translation("Lawsuit over code theft by Google", correct), correct)


if __name__ == "__main__":
    unittest.main()
