import unittest
from scripts.inspect_blue_train_candidates import compare, duration_relation, simplify

class BlueTrainInspectionTests(unittest.TestCase):
    def rec(self, id, length, artists=None, isrcs=None, dates=None):
        return {"id":id,"lengthMs":length,"artistCredits":artists or ["John Coltrane"],
                "isrcs":isrcs or [],"relationDateClues":dates or [],"releases":[]}

    def test_duration_bands_are_fuzzy(self):
        self.assertEqual(duration_relation(self.rec("a", 100000), self.rec("b", 101000))["band"], "very_strong")
        self.assertEqual(duration_relation(self.rec("a", 100000), self.rec("b", 104000))["band"], "plausible")
        self.assertEqual(duration_relation(self.rec("a", 100000), self.rec("b", 112000))["band"], "different")

    def test_distinct_duration_is_not_auto_merged(self):
        result = compare(self.rec("a", 640000), self.rec("b", 590000))
        self.assertEqual(result["assessment"], "evidence_of_distinct_recording_candidates_review")
        self.assertFalse(result["automaticMergeAllowed"])

    def test_shared_isrc_is_review_not_auto_merge(self):
        result = compare(self.rec("a", 100000, isrcs=["USABC123"]), self.rec("b", 100500, isrcs=["USABC123"]))
        self.assertEqual(result["assessment"], "possible_same_audio_or_performance_review")
        self.assertFalse(result["automaticMergeAllowed"])

    def test_simplify_keeps_alternate_release_appearance(self):
        item = simplify({
            "id":"x","title":"Blue Train","length":598000,
            "artist-credit":[{"name":"John Coltrane"}],
            "isrcs":[{"id":"US123"}],
            "releases":[{"id":"r","title":"Blue Train","date":"1957","media":[{"tracks":[{"position":"1","title":"Blue Train","length":598000}]}]}],
            "relations":[{"type":"instrument","artist":{"name":"Lee Morgan"},"attributes":["trumpet"],"begin":"1957-09-15"}]
        })
        self.assertEqual(item["releases"][0]["id"], "r")
        self.assertEqual(item["performerAndArtistRelations"][0]["name"], "Lee Morgan")
        self.assertEqual(item["relationDateClues"], ["1957-09-15"])

if __name__ == "__main__": unittest.main()
