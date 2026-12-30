import unittest
import update_radar as ur

class TranslationCacheTests(unittest.TestCase):
    def setUp(self):
        self.it = {"id": "1", "title": "Wall Street Futures Slip As Bond Yields Rise", "source": "CNBC"}
        self.good = {
            "id": "1", "title_original": self.it["title"],
            "title_pl": "Kontrakty terminowe spadają wraz ze wzrostem rentowności obligacji",
            "summary_pl": "Wyższe rentowności obciążają akcje.",
            "category": "RYNEK", "impact": 3, "direction": "SPADKOWY", "ai": "gemini",
        }

    def test_previous_gemini_translation_is_preserved(self):
        out = ur.cached_news_translation(self.it, {"1": self.good}, {})
        self.assertEqual(out["title_pl"], self.good["title_pl"])
        self.assertEqual(out["ai"], "gemini")

    def test_history_restores_gemini_over_fallback(self):
        fallback = dict(self.good, ai="fallback", translated_by="mt", title_pl="Inne tłumaczenie")
        out = ur.cached_news_translation(self.it, {"1": fallback}, {self.it["title"]: self.good})
        self.assertEqual(out["title_pl"], self.good["title_pl"])
        self.assertEqual(out["ai"], "gemini")
        out = ur.cached_news_translation(self.it, {"1": fallback}, {})
        self.assertEqual(out["title_pl"], "Inne tłumaczenie")
        self.assertEqual(out["ai"], "fallback")

    def test_changed_headline_is_not_reused(self):
        changed = dict(self.it, title="Wall Street Futures Rise As Bond Yields Fall")
        self.assertIsNone(ur.cached_news_translation(changed, {"1": self.good}, {}))
        self.assertIsNone(ur.cached_news_translation(self.it, {}, {}))

if __name__ == "__main__":
    unittest.main()
