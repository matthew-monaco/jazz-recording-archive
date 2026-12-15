#!/usr/bin/env python3
"""Create a small, provenance-preserving MusicBrainz recording pilot."""
import json
import time
from datetime import datetime, timezone
from pathlib import Path
import requests

API = "https://musicbrainz.org/ws/2"
USER_AGENT = "JazzRecordingArchive/0.1 (non-commercial research; GitHub Actions)"
ARTISTS = [
    "Jelly Roll Morton", "Louis Armstrong", "Duke Ellington",
    "Billie Holiday", "Charlie Parker", "Thelonious Monk",
    "Miles Davis", "John Coltrane", "Charles Mingus",
    "Ornette Coleman", "Weather Report", "Esperanza Spalding",
]
PER_ARTIST = 5

def get_recordings(session, artist):
    response = session.get(
        f"{API}/recording/",
        params={"query": f'artist:"{artist}" AND tag:jazz', "fmt": "json", "limit": PER_ARTIST},
        timeout=45,
    )
    response.raise_for_status()
    return response.json().get("recordings", [])

def main():
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    records = {}
    search_log = []
    for index, artist in enumerate(ARTISTS):
        try:
            rows = get_recordings(session, artist)
            search_log.append({"artistQuery": artist, "returned": len(rows), "status": "ok"})
            for row in rows:
                mbid = row.get("id")
                if not mbid:
                    continue
                credits = []
                for credit in row.get("artist-credit", []):
                    if isinstance(credit, dict) and isinstance(credit.get("artist"), dict):
                        person = credit["artist"]
                        credits.append({
                            "musicbrainzArtistId": person.get("id"),
                            "name": person.get("name"),
                            "creditedAs": credit.get("name") or person.get("name"),
                            "creditJoinPhrase": credit.get("joinphrase", ""),
                        })
                releases = []
                for release in row.get("releases", []):
                    releases.append({
                        "musicbrainzReleaseId": release.get("id"),
                        "title": release.get("title"),
                        "date": release.get("date"),
                        "country": release.get("country"),
                        "status": release.get("status"),
                        "releaseGroupId": (release.get("release-group") or {}).get("id"),
                    })
                records[mbid] = {
                    "musicbrainzRecordingId": mbid,
                    "title": row.get("title"),
                    "disambiguation": row.get("disambiguation"),
                    "lengthMs": row.get("length"),
                    "artistCredits": credits,
                    "musicbrainzFirstReleaseDate": row.get("first-release-date"),
                    "recordingDate": {
                        "value": None,
                        "status": "unknown",
                        "note": "Search result does not establish a recording session date.",
                    },
                    "releases": releases,
                    "source": {
                        "name": "MusicBrainz",
                        "recordingUrl": f"https://musicbrainz.org/recording/{mbid}",
                        "retrievedAt": datetime.now(timezone.utc).isoformat(),
                        "searchArtist": artist,
                        "licenceNote": "Core MusicBrainz data is CC0; review separate terms for supplementary data.",
                    },
                    "reviewStatus": "unreviewed",
                    "limitations": [
                        "Artist credits are not a complete session-musician or instrument-credit list.",
                        "First release date is not the recording date.",
                        "Earliest historical release needs release-level verification.",
                    ],
                }
        except requests.RequestException as exc:
            search_log.append({"artistQuery": artist, "returned": 0, "status": "error", "message": str(exc)})
        if index < len(ARTISTS) - 1:
            time.sleep(1.1)

    payload = {
        "schemaVersion": 1,
        "dataset": "musicbrainz-recording-pilot",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "recordCount": len(records),
        "selection": {"method": "small jazz-tagged artist-query sample", "perArtistLimit": PER_ARTIST, "artists": ARTISTS},
        "searchLog": search_log,
        "records": list(records.values()),
    }
    output = Path("artifacts/musicbrainz-pilot.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(records)} unique recording records to {output}")
    if not records:
        raise SystemExit("No recordings returned; inspect the search log and API availability.")

if __name__ == "__main__":
    main()
