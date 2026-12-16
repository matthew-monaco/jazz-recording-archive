import unittest
from scripts.audit_jazz_search_crosswalk import audit, candidate_view, norm, score_candidate

class CrosswalkTests(unittest.TestCase):
    def test_title_normalization(self):
        self.assertEqual(norm("'Round Midnight"), "round midnight")
        self.assertEqual(norm("The Ko-Ko!"), "ko ko")
        self.assertEqual(norm("Charlie Parker 1920-1955"), "charlie parker")
        self.assertEqual(norm("Art Blakey 19191990"), "art blakey")
        self.assertEqual(norm("Benny Goodman b 1909"), "benny goodman")

    def test_exact_mbid_is_explicit_only(self):
        target = {"mbid":"abc","isrcs":set(),"title_norm":"lonely woman","people":set(),
                  "composers":set(),"album_norm":"","year":None}
        candidate = {"mbid":"abc","isrcs":set(),"title_norm":"different title","people":set(),
                     "composers":set(),"album_norm":"","year":None}
        score, evidence = score_candidate(target, candidate)
        self.assertEqual(score, 1000)
        self.assertIn("exact_musicbrainz_recording_id", evidence)

    def test_title_only_is_not_strong(self):
        target = {"mbid":None,"isrcs":set(),"title_norm":"misty","people":set(),
                  "composers":set(),"album_norm":"","year":None}
        candidate = {"mbid":"abc","isrcs":set(),"title_norm":"misty","people":set(),
                     "composers":set(),"album_norm":"","year":None}
        score, _ = score_candidate(target, candidate)
        self.assertEqual(score, 45)

    def test_year_fallback_not_used_and_no_write(self):
        archive = {"generatedAt":"x","people":[],"recordings":[{
            "id":"internal-id","title":"Misty","durationMs":123000,
            "recordingDate":{"start":"1959","status":"estimated","note":"release year fallback"},
            "credits":[{"role":"artist_credit","personId":"p1","creditedAs":"Erroll Garner"}],
            "releases":[{"title":"Misty"}],"identifiers":{}
        }]}
        jazz = {"meta":{"recordings":1},"names":["Erroll Garner"],"recs":[{
            "i":"mbid-1","t":"Misty","al":"Misty","y":1959,"yk":1,
            "a":[0],"p":[],"c":[],"l":[],"x":[]
        }]}
        report = audit(archive,jazz,{"m":{"other":["spotify-id","a"]}})
        self.assertEqual(report["recordingCount"],1)
        self.assertEqual(report["results"][0]["classification"],"ambiguous_review")
        self.assertIsNone(report["results"][0]["archiveMusicBrainzId"])
        self.assertFalse(report["safety"]["archiveModified"])
        self.assertEqual(report["safety"]["automaticMerges"],0)
        self.assertEqual(report["safety"]["externalApiCalls"],0)

    def test_exact_id_overrides_title_pool(self):
        archive = {"people":[],"recordings":[{
            "id":"r","title":"Wrong display title","identifiers":{"musicbrainz":"mbid-2"},
            "credits":[],"releases":[]
        }]}
        jazz = {"names":[],"recs":[{"i":"mbid-2","t":"Other title","al":"Album","a":[],"p":[],"c":[],"l":[],"x":[]} ]}
        report = audit(archive,jazz,{})
        self.assertEqual(report["results"][0]["classification"],"exact_id")
        self.assertEqual(report["results"][0]["topCandidates"][0]["score"],1000)

if __name__ == "__main__":
    unittest.main()
