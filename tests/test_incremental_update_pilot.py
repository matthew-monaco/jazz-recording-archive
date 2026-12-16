import unittest
from scripts.incremental_update_pilot import build, make_assertions

class IncrementalUpdateTests(unittest.TestCase):
    def setUp(self):
        self.archive = {
            "recordings": [
                {"id":"stable-1","title":"Ko-Ko","identifiers":{"musicbrainz":"mbid-1"},
                 "credits":[{"role":"artist_credit","creditedAs":"Duke Ellington"}],
                 "recordingDate":{"status":"unknown"},"releases":[{"title":"Original"}],"sources":[{"source":"Existing"}]},
                {"id":"stable-2","title":"I Know You Know","identifiers":{"musicbrainz":"mbid-2"},
                 "credits":[],"recordingDate":{"status":"unknown"},"releases":[]},
                {"id":"untouched","title":"Other","identifiers":{"musicbrainz":"mbid-3"}}
            ]
        }
        self.jazz = {"names":["Duke Ellington","Esperanza Spalding","John McLean"],
                     "recs":[
                         {"i":"mbid-1","t":"Ko-Ko","al":"Ellington at Newport","a":[0],"p":[[0,"piano"]],"c":[0],"x":["USABC123"]},
                         {"i":"mbid-2","t":"I Know You Know","al":"Junjo","a":[1],"p":[[1,"bass"]],"l":[2],"y":"2006","yk":"release"},
                     ]}

    def test_only_exact_ids_and_preserve_existing(self):
        candidate, assertions, report = build(self.archive, self.jazz)
        self.assertEqual([x["id"] for x in candidate["recordings"]], ["stable-1","stable-2","untouched"])
        koko = candidate["recordings"][0]
        self.assertEqual(koko["credits"], self.archive["recordings"][0]["credits"])
        self.assertEqual(koko["recordingDate"], self.archive["recordings"][0]["recordingDate"])
        self.assertEqual(koko["releases"], self.archive["recordings"][0]["releases"])
        self.assertEqual(len(koko["externalEvidence"]["jazzSearch"]), 1)
        self.assertTrue(report["onlyExactMusicBrainzIdsUsed"])

    def test_idempotent_evidence_and_assertions(self):
        first, assertions, _ = build(self.archive, self.jazz)
        second, assertions2, _ = build(first, self.jazz)
        self.assertEqual(first, second)
        self.assertEqual(assertions, assertions2)
        ids = [a["assertionId"] for a in assertions]
        self.assertEqual(len(ids), len(set(ids)))

    def test_missing_exact_id_does_not_fuzzy_match(self):
        jazz = {"names":["Duke Ellington"],"recs":[{"i":"other-mbid","t":"Ko-Ko","a":[0]}]}
        candidate, assertions, report = build(self.archive, jazz)
        self.assertEqual(report["updated"], [])
        self.assertEqual(report["missingExactId"], ["Ko-Ko","I Know You Know"])
        self.assertEqual(assertions, [])

if __name__ == "__main__":
    unittest.main()
