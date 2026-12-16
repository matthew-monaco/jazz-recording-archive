import unittest
from scripts.add_blue_train_recordings import build_candidate, RECORDINGS

def fixture(mbid, date, place, length, names):
    relations=[]
    for name, artist_id, instrument in names:
        relations.append({"type":"instrument","artist":{"id":artist_id,"name":name},"attributes":[instrument]})
    relations.append({"type":"recorded at","place":{"name":place},"begin":date})
    return {"id":mbid,"title":"Blue Train","disambiguation":f"live, {date}: {place}" if "live" in place.lower() else f"studio, {date}: {place}",
            "length":length,"artist-credit":[{"name":"John Coltrane","artist":{"id":"artist-jc","name":"John Coltrane"}}],
            "isrcs":[],"releases":[{"id":"release-"+mbid,"title":"Example release","date":"2000","country":"US","status":"Official"}],
            "relations":relations}

class AddBlueTrainTests(unittest.TestCase):
    def setUp(self):
        self.archive={"schemaVersion":3,"recordings":[{"id":"existing","title":"Other","identifiers":{"musicbrainz":"old"}}],
                      "people":[]}
        personnel=[("John Coltrane","artist-jc","tenor saxophone"),("McCoy Tyner","artist-mt","piano")]
        self.records={RECORDINGS[0]:fixture(RECORDINGS[0],"1957-09-15","Van Gelder Studio",642813,personnel),
                      RECORDINGS[1]:fixture(RECORDINGS[1],"1961-11-23","Stockholms konserthus",541000,personnel),
                      RECORDINGS[2]:fixture(RECORDINGS[2],"1961-11-22","Kulttuuritalo",563000,personnel)}

    def test_adds_all_three_as_separate_recordings(self):
        candidate, assertions, report=build_candidate(self.archive,self.records)
        self.assertEqual(report["addedCount"],3)
        self.assertEqual(len(candidate["recordings"]),4)
        ids=[r["identifiers"]["musicbrainz"] for r in candidate["recordings"][1:]]
        self.assertEqual(ids,RECORDINGS)
        self.assertEqual(len(set(ids)),3)

    def test_original_recording_ids_and_order_are_preserved(self):
        candidate,_,report=build_candidate(self.archive,self.records)
        self.assertEqual(candidate["recordings"][0],self.archive["recordings"][0])
        self.assertTrue(report["existingRecordingIdsAndOrderPreserved"])

    def test_dates_and_first_issue_are_not_promoted(self):
        candidate,_,report=build_candidate(self.archive,self.records)
        for rec in candidate["recordings"][1:]:
            self.assertEqual(rec["recordingDate"]["status"],"unknown")
            self.assertEqual(rec["earliestReleaseDate"]["status"],"unknown")
            self.assertTrue(rec["recordingDateCandidates"])
        self.assertTrue(report["earliestReleaseDatesRemainUnknown"])

    def test_persons_are_stable_and_credits_linked(self):
        one,_,_=build_candidate(self.archive,self.records)
        two,_,_=build_candidate(self.archive,self.records)
        self.assertEqual(one["people"],two["people"])
        person_ids={p["id"] for p in one["people"]}
        for rec in one["recordings"][1:]:
            self.assertTrue(all(c["personId"] in person_ids for c in rec["credits"]))

    def test_missing_source_record_is_not_silently_added(self):
        partial=dict(self.records)
        partial.pop(RECORDINGS[2])
        candidate,_,report=build_candidate(self.archive,partial)
        self.assertEqual(report["addedCount"],2)
        self.assertEqual(len(report["skipped"]),1)

if __name__=="__main__":
    unittest.main()
