#!/usr/bin/env python3
"""Import existing Spotify IDs from jazz-search by exact MusicBrainz recording MBID.

This avoids Spotify API calls entirely. Missing mappings remain not_checked: absence
from the reference dataset is not evidence that a recording is unavailable on Spotify.
"""
import gzip
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

REFERENCE_URL = "https://raw.githubusercontent.com/matthew-monaco/jazz-search/main/data/spotify.json.gz"
VERSION = 3


def load_reference():
    response = requests.get(REFERENCE_URL, timeout=60)
    response.raise_for_status()
    payload = gzip.decompress(response.content)
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data.get("m"), dict):
        raise RuntimeError("The jazz-search Spotify file did not contain the expected MBID mapping.")
    return data


def main():
    path = Path("src/data/archive.json")
    archive = json.loads(path.read_text(encoding="utf-8"))
    recordings = archive.get("recordings", [])
    if len(recordings) != 20:
        raise RuntimeError(f"Safety check: expected exactly 20 existing recordings, found {len(recordings)}")

    reference = load_reference()
    mapping = reference["m"]
    checked_at = datetime.now(timezone.utc).isoformat()
    counts = {"matched": 0, "not_found": 0, "not_checked": 0}
    for index, recording in enumerate(recordings, 1):
        mbid = (recording.get("identifiers") or {}).get("musicbrainz")
        if not mbid:
            result = {
                "status": "not_checked",
                "note": "No MusicBrainz recording ID is available to perform an exact lookup in jazz-search's saved Spotify results.",
            }
            counts["not_checked"] += 1
        elif mbid not in mapping:
            result = {
                "status": "not_checked",
                "note": "This exact MusicBrainz recording ID is absent from jazz-search's saved Spotify results. This is not evidence that the recording is unavailable on Spotify.",
            }
            counts["not_checked"] += 1
        else:
            value = mapping[mbid]
            if not value:
                result = {
                    "status": "not_found",
                    "note": "jazz-search previously checked this exact MusicBrainz recording ID and saved no Spotify match. This reflects that dataset's search result, not a guarantee of current unavailability.",
                    "source": "jazz-search saved Spotify matching results",
                    "checkedAt": checked_at,
                    "matcherVersion": VERSION,
                    "queryCount": 0,
                }
                counts["not_found"] += 1
            else:
                if not isinstance(value, list) or len(value) < 2:
                    raise RuntimeError(f"Unexpected Spotify mapping format for MusicBrainz ID {mbid}: {value!r}")
                track_id, confidence_code = value[0], value[1]
                if not isinstance(track_id, str) or not track_id:
                    raise RuntimeError(f"Invalid Spotify track ID for MusicBrainz ID {mbid}")
                confidence_code = str(confidence_code or "t").lower()
                method = {"i": "isrc", "a": "title_artist_album", "t": "title_artist"}.get(confidence_code, "jazz_search_match")
                confidence = "high" if confidence_code == "i" else "medium"
                result = {
                    "status": "matched",
                    "trackId": track_id,
                    "matchConfidence": confidence,
                    "matchMethod": method,
                    "candidateTrackIds": [track_id],
                    "candidateMatches": [{
                        "trackId": track_id,
                        "confidenceRank": 1,
                        "rankingSource": "jazz-search saved Spotify matching results",
                        "method": method,
                    }],
                    "suggestedTrackId": track_id,
                    "source": "jazz-search saved Spotify matching results",
                    "rankingMethod": "Exact MusicBrainz recording MBID lookup in jazz-search's previously saved Spotify mapping; original confidence code preserved as match method.",
                    "note": "Imported from jazz-search by exact MusicBrainz recording ID. No new Spotify API request was made.",
                    "checkedAt": checked_at,
                    "market": "US (source dataset)",
                    "matcherVersion": VERSION,
                    "queryCount": 0,
                }
                counts["matched"] += 1
        recording["spotify"] = result
        print(f"{index:02d}/20 {recording.get('title')}: {result['status']}", flush=True)

    archive["generatedAt"] = checked_at
    archive["sourceDataset"] = "musicbrainz-metadata+jazz-search-saved-spotify-matches"
    path.write_text(json.dumps(archive, ensure_ascii=False, indent=2), encoding="utf-8")
    print("SUMMARY: " + ", ".join(f"{key}={value}" for key, value in counts.items()), flush=True)
    print(f"Reference entries available: {len(mapping)}; source matcher version: {reference.get('matcher')}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)
