import unittest
from scripts.recording_identity import compare_duration, compare_recording_candidates, duration_ms

class DurationTests(unittest.TestCase):
    def test_parse_ms(self):
        self.assertEqual(duration_ms(362000), 362000)
    def test_parse_clock(self):
        self.assertEqual(duration_ms("6:03"), 363000)
        self.assertEqual(duration_ms("1:02:03"), 3723000)
    def test_one_second_is_strong(self):
        self.assertEqual(compare_duration("6:03", "6:02").band, "very_strong")
    def test_five_seconds_plausible(self):
        self.assertEqual(compare_duration("6:03", "5:58").band, "plausible")
    def test_missing_is_unknown(self):
        self.assertEqual(compare_duration(None, "6:03").band, "unknown")
    def test_never_auto_merge(self):
        row = {"title":"Lonely Woman", "durationMs":301000, "credits":[]}
        result = compare_recording_candidates(row, dict(row, durationMs=302000))
        self.assertEqual(result["verdict"], "review_candidate")
        self.assertFalse(result["automaticMergeAllowed"])

if __name__ == "__main__":
    unittest.main()
