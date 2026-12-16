import json
import unittest
from pathlib import Path

from scripts.recording_identity import (
    compare_duration,
    compare_recording_candidates,
    duration_ms,
)


def candidate(*, mbid=None, title="Lonely Woman", duration=302000,
              date="1959-05-22", people=("coleman", "cherry", "haden", "higgins"),
              isrcs=()):
    return {
        "title": title,
        "durationMs": duration,
        "recordingDate": {"display": date} if date else {"display": None},
        "identifiers": {"musicbrainz": mbid, "isrcs": list(isrcs)},
        "credits": [
            {"personId": person, "role": "performer"} for person in people
        ],
    }


class DurationTests(unittest.TestCase):
    def test_parse_musicbrainz_milliseconds(self):
        self.assertEqual(duration_ms(362000), 362000)

    def test_parse_clock_values(self):
        self.assertEqual(duration_ms("6:03"), 363000)
        self.assertEqual(duration_ms("1:02:03"), 3723000)

    def test_catalogue_variants_of_lonely_woman_are_plausibly_similar(self):
        comparison = compare_duration("4:59", "5:02")
        self.assertEqual(comparison.difference_ms, 3000)
        self.assertEqual(comparison.band, "plausible")

    def test_one_second_is_very_strong(self):
        self.assertEqual(compare_duration("6:03", "6:02").band, "very_strong")

    def test_five_seconds_is_plausible(self):
        self.assertEqual(compare_duration("6:03", "5:58").band, "plausible")

    def test_six_to_ten_seconds_is_weak(self):
        self.assertEqual(compare_duration("6:03", "5:55").band, "weak")

    def test_missing_duration_is_unknown(self):
        self.assertEqual(compare_duration(None, "6:03").band, "unknown")


class RecordingIdentityTests(unittest.TestCase):
    def test_same_mb_recording_is_identified(self):
        left = candidate(mbid="same-recording")
        right = candidate(mbid="same-recording", duration=299000)
        result = compare_recording_candidates(left, right)
        self.assertEqual(result["verdict"], "same_musicbrainz_recording")
        self.assertFalse(result["automaticMergeAllowed"])

    def test_duration_variation_supports_review_not_automatic_merge(self):
        left = candidate(duration=299000)
        right = candidate(duration=302000)
        result = compare_recording_candidates(left, right)
        self.assertEqual(result["duration"]["band"], "plausible")
        self.assertEqual(result["verdict"], "review_candidate")
        self.assertFalse(result["automaticMergeAllowed"])

    def test_conflicting_session_dates_are_evidence_against_merge(self):
        left = candidate(date="1959-05-22")
        right = candidate(date="1960-01-01", duration=299000)
        result = compare_recording_candidates(left, right)
        self.assertEqual(result["verdict"], "likely_distinct")

    def test_duration_alone_does_not_establish_identity(self):
        left = candidate(title="Lonely Woman", people=(), date=None)
        right = candidate(title="Different tune", people=(), date=None)
        result = compare_recording_candidates(left, right)
        self.assertEqual(result["verdict"], "insufficient_evidence")
        self.assertFalse(result["automaticMergeAllowed"])

    def test_missing_duration_does_not_prevent_other_evidence_review(self):
        left = candidate(duration=None)
        right = candidate(duration=None)
        result = compare_recording_candidates(left, right)
        self.assertEqual(result["verdict"], "review_candidate")


class HistoricalAnchorTests(unittest.TestCase):
    def test_lonely_woman_anchor_preserves_source_specific_durations(self):
        path = Path(__file__).resolve().parents[1] / 'data' / 'historical_recording_anchors.json'
        payload = json.loads(path.read_text(encoding='utf-8'))
        anchor = next(row for row in payload['anchors'] if row['anchorId'] == 'ornette-coleman-lonely-woman-1959-studio')
        durations = {row['value'] for row in anchor['durationObservations']}
        self.assertEqual(durations, {'4:59', '5:01', '5:02'})
        self.assertEqual(anchor['recordingIdentity']['sessionDate']['value'], '1959-05-22')
        self.assertEqual(anchor['recordingIdentity']['originalRelease']['catalogNumber'], 'SD 1317')
        self.assertIsNone(anchor['recordingIdentity']['originalRelease']['firstIssueDate'])
        self.assertFalse(anchor['identityDecision']['automaticMergeAllowed'])

    def test_anchor_duration_observations_are_within_review_band(self):
        path = Path(__file__).resolve().parents[1] / 'data' / 'historical_recording_anchors.json'
        payload = json.loads(path.read_text(encoding='utf-8'))
        durations = [row['milliseconds'] for row in payload['anchors'][0]['durationObservations']]
        self.assertLessEqual(max(durations) - min(durations), 3000)

if __name__ == "__main__":
    unittest.main()
