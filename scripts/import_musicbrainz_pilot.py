#!/usr/bin/env python3
"""Build an artist-first MusicBrainz recording dataset using paginated browse requests.

This is a discovery/research export, not a curated discography. It deliberately
avoids one-detail-request-per-recording and defers person/work biography lookups.
"""
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

API = "https://musicbrainz.org/ws/2"
USER_AGENT = "JazzRecordingArchive/0.3 (non-commercial research; GitHub Actions)"
ARTISTS = [
    "Jelly Roll Morton", "Louis Armstrong", "Duke Ellington",
    "Billie Holiday", "Charlie Parker", "Thelonious Monk",
    "Miles Davis", "John Coltrane", "Charles Mingus",
    "Ornette Coleman", "Weather Report", "Esperanza Spalding",
]
PAGE_SIZE = 100
MIN_REQUEST_INTERVAL = 1.1
MAX_ATTEMPTS = 5
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
DATE_RE = re.compile(r"(?<!\d)(18\d{2}|19\d{2}|20\d{2})(?:[-/](0?[1-9]|1[0-2])(?:[-/](0?[1-9]|[12]\d|3[01]))?)?(?!\d)")
last_request_at = 0.0


def request_json(session, url, params=None):
    global last_request_at
    for attempt in range(MAX_ATTEMPTS):
        wait = MIN_REQUEST_INTERVAL - (time.monotonic() - last_request_at)
        if wait > 0:
            time.sleep(wait)
        try:
            response = session.get(url, params=params, timeout=90)
            last_request_at = time.monotonic()
            if response.status_code in RETRYABLE_STATUS:
                if attempt == MAX_ATTEMPTS - 1:
                    response.raise_for_status()
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = float(retry_after) if retry_after else 2 ** attempt
                except ValueError:
                    delay = 2 ** attempt
                time.sleep(min(max(delay, 1.0), 30.0))
                continue
            response.raise_for_status()
            return response.json()
        except (requests.Timeout, requests.ConnectionError):
            last_request_at = time.monotonic()
            if attempt == MAX_ATTEMPTS - 1:
                raise
            time.sleep(min(2 ** attempt, 30))
    raise RuntimeError("Request retry loop ended unexpectedly")


def resolve_artist(session, name):
    data = request_json(session, f"{API}/artist/", {
        "query": f'artist:"{name}"', "fmt": "json", "limit": 10,
    })
    candidates = data.get("artists", [])
    exact = [a for a in candidates if (a.get("name") or "").casefold() == name.casefold()]
    if len(exact) != 1:
        return None, {
            "artistQuery": name, "status": "needs_identity_review",
            "candidateCount": len(candidates),
            "exactNameMatches": [{
                "id": a.get("id"), "name": a.get("name"),
                "disambiguation": a.get("disambiguation"),
                "type": a.get("type"), "score": a.get("score"),
            } for a in exact],
            "topCandidates": [{
                "id": a.get("id"), "name": a.get("name"),
                "disambiguation": a.get("disambiguation"),
                "type": a.get("type"), "score": a.get("score"),
            } for a in candidates[:5]],
        }
    artist = exact[0]
    return artist, {
        "artistQuery": name, "artistId": artist.get("id"),
        "resolvedName": artist.get("name"),
        "disambiguation": artist.get("disambiguation"),
        "type": artist.get("type"), "status": "resolved",
    }


def recording_shell(row):
    mbid = row.get("id")
    if not mbid:
        return None
    credits = []
    for credit in row.get("artist-credit", []):
        if not isinstance(credit, dict):
            continue
        artist = credit.get("artist") or {}
        credits.append({
            "musicbrainzArtistId": artist.get("id"),
            "name": artist.get("name"),
            "creditedAs": credit.get("name") or artist.get("name"),
            "creditJoinPhrase": credit.get("joinphrase", ""),
            "disambiguation": artist.get("disambiguation"),
        })
    return {
        "musicbrainzRecordingId": mbid,
        "title": row.get("title"),
        "disambiguation": row.get("disambiguation"),
        "lengthMs": row.get("length"),
        "artistCredits": credits,
        "musicbrainzFirstReleaseDate": row.get("first-release-date"),
        "recordingDate": {
            "value": None, "status": "unknown",
            "note": "No verified recording/session date established by this artist-browse import.",
        },
        "recordingDateCandidates": [
            {
                "value": m.group(0),
                "precision": "day" if len(re.split(r"[-/]", m.group(0))) == 3 else
                             "month" if len(re.split(r"[-/]", m.group(0))) == 2 else "year",
                "status": "unverified_candidate",
                "sourceField": "MusicBrainz recording disambiguation",
                "note": "Date-like text only; not independently verified as the recording/session date.",
            } for m in DATE_RE.finditer(row.get("disambiguation") or "")
        ],
        "recordingPersonRelationshipCandidates": [],
        "workRelationshipCandidates": [],
        "workCreditCandidates": [],
        "releases": [],
        "trackAppearances": [],
        "releaseGroups": [],
        "earliestReleaseEvidence": [],
        "source": {
            "name": "MusicBrainz",
            "recordingUrl": f"https://musicbrainz.org/recording/{mbid}",
            "retrievedAt": datetime.now(timezone.utc).isoformat(),
            "collectionMethod": "artist browse",
            "artistIds": [],
            "licenceNote": "Core MusicBrainz data is CC0; review separate terms for supplementary data.",
        },
        "reviewStatus": "unreviewed",
        "enrichmentStatus": {
            "personBiographies": "deferred_to_later_enrichment",
            "workCredits": "deferred_to_later_enrichment",
            "recordingAndWorkRelationships": "included_when_returned_by_browse",
            "releaseAppearances": "being_collected_from_artist_and_track_artist_release_browse",
        },
        "limitations": [
            "Artist browse is based on MusicBrainz links; it is not guaranteed to represent every historical performance or session credit.",
            "Artist credits are not a complete session-musician or instrument-credit list.",
            "Person birth/death dates and detailed work-credit roles are deferred to a separate cached enrichment pass.",
            "First release date is not the recording date.",
            "Release-group first-release dates are source assertions, not independent proof of the earliest historical issue of a recording.",
            "Artist-centric collection is not a strict jazz-tag filter; genre classification and scope review remain separate.",
        ],
    }


def add_relationships(record, row):
    for relation in row.get("relations", []):
        artist = relation.get("artist") or {}
        work = relation.get("work") or {}
        if artist.get("id"):
            candidate = {
                "musicbrainzArtistId": artist.get("id"),
                "personName": artist.get("name"),
                "relationshipType": relation.get("type"),
                "attributes": relation.get("attributes", []),
                "direction": relation.get("direction"),
                "source": "MusicBrainz artist relationship returned by artist browse",
                "status": "candidate_personnel_credit_requires_review",
            }
            key = json.dumps(candidate, sort_keys=True, ensure_ascii=False)
            existing = {json.dumps(x, sort_keys=True, ensure_ascii=False)
                        for x in record["recordingPersonRelationshipCandidates"]}
            if key not in existing:
                record["recordingPersonRelationshipCandidates"].append(candidate)
        if work.get("id"):
            candidate = {
                "type": relation.get("type"),
                "targetId": work.get("id"),
                "targetName": work.get("title"),
                "attributes": relation.get("attributes", []),
                "direction": relation.get("direction"),
                "source": "MusicBrainz work relationship returned by artist browse",
                "status": "candidate_work_link_not_curated",
            }
            key = json.dumps(candidate, sort_keys=True, ensure_ascii=False)
            existing = {json.dumps(x, sort_keys=True, ensure_ascii=False)
                        for x in record["workRelationshipCandidates"]}
            if key not in existing:
                record["workRelationshipCandidates"].append(candidate)


def add_release(record, release, medium=None, track=None):
    group = release.get("release-group") or {}
    group_id = group.get("id")
    release_date = release.get("date") or None
    release_row = {
        "musicbrainzReleaseId": release.get("id"),
        "title": release.get("title"),
        "date": release_date,
        "datePrecision": (
            "day" if release_date and len(release_date.split("-")) == 3 else
            "month" if release_date and len(release_date.split("-")) == 2 else
            "year" if release_date else "unknown"
        ),
        "country": release.get("country"),
        "status": release.get("status"),
        "musicbrainzReleaseGroupId": group_id,
        "releaseGroupTitle": group.get("title"),
        "releaseGroupFirstReleaseDate": group.get("first-release-date"),
        "source": "MusicBrainz artist/track-artist release browse",
    }
    release_id = release_row.get("musicbrainzReleaseId")
    if release_id and not any(x.get("musicbrainzReleaseId") == release_id for x in record["releases"]):
        record["releases"].append(release_row)
    if track is not None:
        appearance = {
            "musicbrainzReleaseId": release.get("id"),
            "releaseTitle": release.get("title"),
            "mediumPosition": (medium or {}).get("position"),
            "mediumFormat": (medium or {}).get("format"),
            "trackId": track.get("id"),
            "trackNumber": track.get("number"),
            "trackPosition": track.get("position"),
            "trackTitle": track.get("title"),
        }
        appearance_key = (appearance.get("musicbrainzReleaseId"), appearance.get("trackId"),
                          appearance.get("mediumPosition"), appearance.get("trackPosition"))
        existing_keys = {
            (x.get("musicbrainzReleaseId"), x.get("trackId"), x.get("mediumPosition"), x.get("trackPosition"))
            for x in record["trackAppearances"]
        }
        if appearance_key not in existing_keys:
            record["trackAppearances"].append(appearance)
    if group_id and not any(x.get("musicbrainzReleaseGroupId") == group_id for x in record["releaseGroups"]):
        first_date = group.get("first-release-date")
        record["releaseGroups"].append({
            "musicbrainzReleaseGroupId": group_id,
            "title": group.get("title"),
            "firstReleaseDate": first_date,
            "primaryType": group.get("primary-type"),
            "secondaryTypes": group.get("secondary-types", []),
            "disambiguation": group.get("disambiguation"),
            "dateStatus": "musicbrainz_source_reported_candidate" if first_date else "unknown",
            "source": "MusicBrainz release-group object embedded in artist release browse",
        })
        if first_date:
            precision = "day" if len(first_date.split("-")) == 3 else (
                "month" if len(first_date.split("-")) == 2 else "year"
            )
            record["earliestReleaseEvidence"].append({
                "date": first_date, "precision": precision,
                "releaseGroupId": group_id, "releaseGroupTitle": group.get("title"),
                "status": "musicbrainz_source_reported_candidate",
                "source": "MusicBrainz release-group object embedded in artist release browse",
                "note": "Source-reported first date for this release group; not independent proof of the earliest historical issue of this recording.",
            })


def extract_release_recordings(release):
    found = []
    for medium in release.get("media", []):
        for track in medium.get("tracks", []):
            recording = track.get("recording") or {}
            if recording.get("id"):
                found.append((recording, medium, track))
    return found


def browse_recordings(session, artist_id):
    offset = 0
    count = None
    all_rows = []
    while count is None or offset < count:
        data = request_json(session, f"{API}/recording/", {
            "artist": artist_id, "fmt": "json", "limit": PAGE_SIZE,
            "offset": offset,
            "inc": "artist-credits+artist-rels+work-rels",
        })
        rows = data.get("recordings", [])
        count = data.get("recording-count", len(rows))
        if not rows:
            break
        all_rows.extend(rows)
        offset += len(rows)
        print(f"  recording browse: {min(offset, count)}/{count}", flush=True)
    return all_rows


def browse_releases(session, artist_id, browse_key):
    offset = 0
    count = None
    all_rows = []
    while count is None or offset < count:
        data = request_json(session, f"{API}/release/", {
            browse_key: artist_id, "fmt": "json", "limit": PAGE_SIZE,
            "offset": offset,
            "inc": "artist-credits+recordings+release-groups+media+artist-rels+work-rels+recording-level-rels+work-level-rels",
        })
        rows = data.get("releases", [])
        count = data.get("release-count", len(rows))
        if not rows:
            break
        all_rows.extend(rows)
        offset += len(rows)
        print(f"  {browse_key} release browse: {min(offset, count)}/{count}", flush=True)
    return all_rows


def save_checkpoint(records, artist_log, release_log):
    payload = build_payload(records, artist_log, release_log, partial=True)
    output = Path("artifacts/musicbrainz-artist-browse.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_payload(records, artist_log, release_log, partial=False):
    for record in records.values():
        record["source"]["retrievedAt"] = datetime.now(timezone.utc).isoformat()
    return {
        "schemaVersion": 5,
        "dataset": "musicbrainz-artist-browse",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "partialCheckpoint": partial,
        "recordCount": len(records),
        "selection": {
            "method": "artist MBID browse with paginated recording browse plus artist and track_artist release browse",
            "pageSize": PAGE_SIZE,
            "artists": ARTISTS,
            "genrePolicy": "No strict jazz-tag filter at import time; artist association is the discovery boundary and genre review is separate.",
        },
        "artistResolutionLog": artist_log,
        "releaseBrowseLog": release_log,
        "enrichmentSummary": {
            "perRecordingDetailLookups": 0,
            "personBiographyLookups": 0,
            "workDetailLookups": 0,
            "personBiographies": "deferred",
            "workCreditRoleEnrichment": "deferred",
            "recordingRelationships": "included when returned by browse request",
            "releaseCollection": "artist and track_artist release browse; release editions deduplicated by release MBID",
            "deduplication": "recording MBID; release MBID; release-group MBID",
        },
        "records": list(records.values()),
    }


def main():
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    records = {}
    artist_log = []
    release_log = []

    for artist_name in ARTISTS:
        print(f"Resolving artist: {artist_name}", flush=True)
        try:
            artist, log = resolve_artist(session, artist_name)
        except requests.RequestException as exc:
            artist_log.append({"artistQuery": artist_name, "status": "resolution_error", "message": str(exc)})
            save_checkpoint(records, artist_log, release_log)
            continue
        artist_log.append(log)
        if not artist:
            save_checkpoint(records, artist_log, release_log)
            continue
        artist_id = artist["id"]
        artist_source = {
            "artistId": artist_id, "name": artist.get("name"),
            "disambiguation": artist.get("disambiguation"),
        }
        try:
            rows = browse_recordings(session, artist_id)
            for row in rows:
                record = recording_shell(row)
                if not record:
                    continue
                mbid = record["musicbrainzRecordingId"]
                if mbid not in records:
                    records[mbid] = record
                existing = records[mbid]
                if artist_id not in existing["source"]["artistIds"]:
                    existing["source"]["artistIds"].append(artist_id)
                add_relationships(existing, row)
        except requests.RequestException as exc:
            artist_log[-1]["recordingBrowseError"] = str(exc)

        for browse_key in ("artist", "track_artist"):
            try:
                releases = browse_releases(session, artist_id, browse_key)
                release_log.append({
                    "artist": artist_name, "artistId": artist_id,
                    "browseKey": browse_key, "releaseCountReturned": len(releases),
                    "status": "ok",
                })
                for release in releases:
                    for recording_row, medium, track in extract_release_recordings(release):
                        shell = recording_shell(recording_row)
                        if not shell:
                            continue
                        mbid = shell["musicbrainzRecordingId"]
                        if mbid not in records:
                            records[mbid] = shell
                        record = records[mbid]
                        if artist_id not in record["source"]["artistIds"]:
                            record["source"]["artistIds"].append(artist_id)
                        add_release(record, release, medium, track)
                        add_relationships(record, recording_row)
            except requests.RequestException as exc:
                release_log.append({
                    "artist": artist_name, "artistId": artist_id,
                    "browseKey": browse_key, "status": "error", "message": str(exc),
                })
        save_checkpoint(records, artist_log, release_log)
        print(f"Completed {artist_name}; unique recordings so far: {len(records)}", flush=True)

    payload = build_payload(records, artist_log, release_log, partial=False)
    output = Path("artifacts/musicbrainz-artist-browse.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(records)} unique recordings to {output}")
    if not records:
        raise SystemExit("No recordings returned; inspect artist resolution and browse logs.")


if __name__ == "__main__":
    main()
