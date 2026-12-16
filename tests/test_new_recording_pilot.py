import unittest
from scripts.new_recording_pilot import build_new_recording

class NewRecordingPilotTests(unittest.TestCase):
    def setUp(self):
        self.archive = {"recordings":[
            {"id":"existing-id","title":"Existing","identifiers":{"musicbrainz":"already-there"}}
        ]}
        self.jazz = {"names":["John Coltrane (1926–1967)","Paul Chambers (1935–1969)"],
                     "recs":[{"i":"new-mbid","t":"Blue Train","al":"Blue Train",
                              "a":[0],"p":[[1,"double bass",0]],"c":[0],"y":"1957","yk":1}]}

    def test_adds_one_unreviewed_candidate_without_inventing_dates_or_release(self):
        candidate, assertions, report = build_new_recording(self.archive, self.jazz, "Blue Train", "John Coltrane")
        self.assertTrue(report["added"])
        self.assertEqual(len(candidate["recordings"]), 2)
        new = candidate["recordings"][-1]
        self.assertEqual(new["reviewStatus"], "needs_review")
        self.assertEqual(new["recordingDate"]["status"], "unknown")
        self.assertEqual(new["earliestReleaseDate"]["status"], "unknown")
        self.assertEqual(new["releases"], [])
        self.assertEqual(new["credits"], [])
        self.assertEqual(new["identifiers"]["musicbrainz"], "new-mbid")
        self.assertTrue(all(a["entityId"] == new["id"] for a in assertions))
        self.assertEqual(len(self.archive["recordings"]), 1)

    def test_deterministic_id_on_repeat(self):
        first, _, _ = build_new_recording(self.archive, self.jazz, "Blue Train", "John Coltrane")
        second, _, _ = build_new_recording(self.archive, self.jazz, "Blue Train", "John Coltrane")
        self.assertEqual(first["recordings"][-1]["id"], second["recordings"][-1]["id"])

    def test_ambiguous_distinct_recording_ids_are_not_added(self):
        jazz = dict(self.jazz)
        jazz["recs"] = self.jazz["recs"] + [{"i":"other-mbid","t":"Blue Train","a":[0]}]
        candidate, assertions, report = build_new_recording(self.archive, jazz, "Blue Train", "John Coltrane")
        self.assertFalse(report["added"])
        self.assertEqual(report["status"], "unresolved_multiple_recording_ids")
        self.assertEqual(len(candidate["recordings"]), 1)
        self.assertEqual(assertions, [])

    def test_existing_mbid_is_not_added_again(self):
        archive = {"recordings":[{"id":"stable","title":"Blue Train","identifiers":{"musicbrainz":"new-mbid"}}]}
        candidate, assertions, report = build_new_recording(archive, self.jazz, "Blue Train", "John Coltrane")
        self.assertFalse(report["added"])
        self.assertEqual(len(candidate["recordings"]), 1)
        self.assertEqual(assertions, [])

    def test_exact_artist_required(self):
        candidate, assertions, report = build_new_recording(self.archive, self.jazz, "Blue Train", "Miles Davis")
        self.assertFalse(report["added"])
        self.assertEqual(report["status"], "unresolved_no_candidate")

if __name__ == "__main__": unittest.main()
