import unittest
from scripts.incremental_update_pilot import build, make_assertions, evidence_view, accumulate_assertions

class IncrementalUpdateTests(unittest.TestCase):
    def setUp(self):
        self.archive = {"recordings": [
            {"id":"stable-1","title":"Ko-Ko","identifiers":{"musicbrainz":"mbid-1"},
             "credits":[{"role":"artist_credit","creditedAs":"Duke Ellington"}],
             "recordingDate":{"status":"unknown"},"releases":[{"title":"Original"}],"sources":[{"source":"Existing"}]},
            {"id":"stable-2","title":"I Know You Know","identifiers":{"musicbrainz":"mbid-2"},
             "credits":[],"recordingDate":{"status":"unknown"},"releases":[]},
            {"id":"untouched","title":"Other","identifiers":{"musicbrainz":"mbid-3"}}
        ]}
        self.jazz = {"names":["Duke Ellington (1899–1974)","Esperanza Spalding (1984–)","John McLean (1952–)"],
                     "recs":[
                         {"i":"mbid-1","t":"Ko-Ko","al":"Ellington at Newport","a":[0],"p":[[0,"piano",0]],"c":[0],"x":["USABC123"],"y":"1956","yk":0},
                         {"i":"mbid-2","t":"I Know You Know","al":"Junjo","a":[1],"p":[[1,"bass",0]],"l":[2],"y":"2006","yk":1},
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
        self.assertTrue(all(a["entityId"] in {"stable-1", "stable-2"} for a in assertions))

    def test_idempotent_evidence_and_assertions(self):
        first, assertions, _ = build(self.archive, self.jazz)
        second, assertions2, _ = build(first, self.jazz)
        self.assertEqual(first, second)
        self.assertEqual(assertions, assertions2)
        ids = [a["assertionId"] for a in assertions]
        self.assertEqual(len(ids), len(set(ids)))

    def test_missing_exact_id_does_not_fuzzy_match(self):
        jazz = {"names":["Duke Ellington"],"recs":[{"i":"other-mbid","t":"Ko-Ko","a":[0]}]}
        _, assertions, report = build(self.archive, jazz)
        self.assertEqual(report["updated"], [])
        self.assertEqual(report["missingExactId"], ["Ko-Ko","I Know You Know"])
        self.assertEqual(assertions, [])

    def test_release_year_fallback_never_becomes_recording_date(self):
        ev = evidence_view(self.jazz["recs"][1], self.jazz["names"])
        self.assertEqual(ev["yearSemantics"], "release_year_fallback")
        fields = {a["field"]: a for a in make_assertions(ev)}
        self.assertIn("releaseYearFallback", fields)
        self.assertNotIn("recordingRelatedYearClue", fields)
        self.assertNotIn("recordingDate", fields)
        self.assertIn("candidateReleaseTitle", fields)
        self.assertNotIn("originalRelease", fields)

    def test_recording_related_year_is_only_a_clue_and_unreviewed(self):
        ev = evidence_view(self.jazz["recs"][0], self.jazz["names"])
        fields = {a["field"]: a for a in make_assertions(ev)}
        self.assertEqual(fields["recordingRelatedYearClue"]["value"], "1956")
        self.assertIn("clue only", fields["recordingRelatedYearClue"]["meaning"])
        self.assertEqual(fields["recordingRelatedYearClue"]["status"], "source_assertion_not_reviewed")

    def test_life_date_labels_are_not_structured_person_dates(self):
        ev = evidence_view(self.jazz["recs"][0], self.jazz["names"])
        self.assertEqual(ev["artistLabels"][0]["displayName"], "Duke Ellington")
        self.assertEqual(ev["artistLabels"][0]["lifeDateLabel"], "1899–1974")
        fields = {a["field"] for a in make_assertions(ev)}
        self.assertNotIn("birthDate", fields)
        self.assertNotIn("deathDate", fields)


    def test_conflicting_sources_are_both_retained_for_review(self):
        jazz_claim = {
            "assertionId":"jazz-assertion-1", "entityType":"recording",
            "entityId":"stable-1", "source":"Jazz Search", "field":"recordingRelatedYearClue",
            "value":"1956", "status":"source_assertion_not_reviewed"
        }
        historical_claim = {
            "assertionId":"history-assertion-1", "entityType":"recording",
            "entityId":"stable-1", "source":"Historical discography", "field":"recordingRelatedYearClue",
            "value":"1957", "status":"source_assertion_not_reviewed"
        }
        merged, conflicts = accumulate_assertions([jazz_claim], [historical_claim])
        self.assertEqual(len(merged), 2)
        self.assertEqual({x["value"] for x in merged}, {"1956", "1957"})
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["status"], "conflict_requires_review")
        self.assertEqual(conflicts[0]["entityId"], "stable-1")

    def test_reimport_is_idempotent_but_new_source_appends(self):
        first = [{"assertionId":"a1","entityType":"recording","entityId":"r1",
                  "field":"composer","value":"Person A","source":"Source A"}]
        second = [{"assertionId":"a2","entityType":"recording","entityId":"r1",
                   "field":"composer","value":"Person B","source":"Source B"}]
        once, conflicts_once = accumulate_assertions(first, second)
        twice, conflicts_twice = accumulate_assertions(once, first, second)
        self.assertEqual(len(once), 2)
        self.assertEqual(twice, once)
        self.assertEqual(conflicts_once, conflicts_twice)
        self.assertEqual(len(conflicts_twice), 1)


    def test_conflicting_duplicate_assertion_id_is_rejected(self):
        claim = {"assertionId":"same-id","entityType":"recording","entityId":"r1",
                 "field":"title","value":"Version A"}
        altered = dict(claim, value="Version B")
        with self.assertRaises(ValueError):
            accumulate_assertions([claim], [altered])

if __name__ == "__main__":
    unittest.main()
