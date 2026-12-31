import copy
import unittest

import news_events
from test_news_events_20261231 import item


class FedCleanupTest(unittest.TestCase):
    def test_one_item_per_fed_minutes(self):
        data = [
            item("Fed Minutes: Most participants assessed progress toward the 2% inflation goal had stalled"),
            item("Fed Minutes: participants noted downside risks", "SPADKOWY"),
            item("Fed December meeting minutes show strong lean to more rate hikes", "SPADKOWY"),
            item("Investors await Fed minutes", published="2026-12-30T18:00+01:00"),
            item("Nvidia earnings beat estimates", "WZROSTOWY", 4),
            item("Fed December meeting minutes", published="2027-01-28T20:00+01:00"),
        ]
        out = news_events.cleanup(copy.deepcopy(data))
        titles = [n["title_original"] for n in out]
        self.assertEqual(len(out), 4, titles)
        self.assertIn("Fed December meeting minutes show strong lean to more rate hikes", titles)
        self.assertEqual(news_events.cleanup(copy.deepcopy(out)), out)

    def test_low_impact_question_is_removed(self):
        data = [
            item("US markets today: Anthropic, Nvidia, AMD shares under pressure? What's dragging AI stocks lower as Nasdaq slides", "SPADKOWY", 1),
            item("Trump launches strikes on Iran", "SPADKOWY", 5),
        ]
        out = news_events.cleanup(data)
        self.assertEqual([n["title_original"] for n in out], ["Trump launches strikes on Iran"])
