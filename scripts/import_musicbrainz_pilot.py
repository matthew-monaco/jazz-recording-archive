#!/usr/bin/env python3
"""Build a small, provenance-preserving MusicBrainz recording pilot.

This is a discovery/research export, not a fully curated discography.
Dates found only in disambiguation text remain unverified candidates.
"""
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

API = "https://musicbrainz.org/ws/2"
USER_AGENT = "JazzRecordingArchive/0.2 (non-commercial research; GitHub Actions)"
ARTISTS = [
    "Jelly Roll Morton", "Louis Armstrong", "Duke Ellington",
    "Billie Holiday", "Charlie Parker", "Thelonious Monk",
    "Miles Davis", "John Coltrane", "Charles Mingus",
    "Ornette Coleman", "Weather Report", "Esperanza Spalding",
]
PER_ARTIST = 5
MIN_REQUEST_INTERVAL = 1.1
MAX_ATTEMPTS = 5
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
DATE_RE = re.compile(r"(?<!\d)(18\d{2}|19\d{2}|20\d{2})(?:[-/](0?[1-9]|1[0-2])(?:[-/](0?[1-9]|[12]\d|3[01]))?)?(?!\d)")
last_request_at = 0.0
artist_cache = {}
work_cache = {}


def request_json(session, url, params=None):
    """Rate-limit requests and retry transient API/server failures."""
    global last_request_at
    for attempt in range(MAX_ATTEMPTS):
        wait = MIN_REQUEST_INTERVAL - (time.monotonic() - last_request_at)
        if wait > 0:
            time.sleep(wait)
        try:
            response = session.get(url, params=params, timeout=45)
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


def get_recordings(session, artist):
    return request_json(
        session, f"{API}/recording/",
        {"query": f'artist:"{artist}" AND tag:jazz', "fmt": "json", "limit": PER_ARTIST},
    ).get("recordings", [])


def get_recording_detail(session, mbid):
    return request_json(
        session, f"{API}/recording/{mbid}",
        {"fmt": "json", "inc": "artists+artist-credits+releases+release-groups+work-rels+artist-rels"},
    )


def get_artist_detail(session, mbid):
    if mbid not in artist_cache:
        try:
            artist_cache[mbid] = request_json(
                session, f"{API}/artist/{mbid}",
                {"fmt": "json", "inc": "aliases"},
            )
        except requests.RequestException as exc:
            artist_cache[mbid] = {"_lookupError": str(exc)}
    return artist_cache[mbid]


def get_work_detail(session, mbid):
    if mbid not in work_cache:
        try:
            work_cache[mbid] = request_json(
                session, f"{API}/work/{mbid}",
                {"fmt": "json", "inc": "artist-rels"},
            )
        except requests.RequestException as exc:
            work_cache[mbid] = {"_lookupError": str(exc)}
    return work_cache[mbid]


def person_biography(session, mbid):
    """Return source-supplied identity and life dates for any linked artist."""
    if not mbid:
        return {}
    detail = get_artist_detail(session, mbid)
    life = detail.get("life-span") or {}
    return {
        "musicbrainzArtistId": mbid,
        "birthDate": life.get("begin"),
        "deathDate": life.get("end"),
        "lifeSpanEnded": life.get("ended"),
        "biographyDateStatus": "source_supplied" if life.get("begin") or life.get("end") else "unknown",
        "personDisambiguation": detail.get("disambiguation"),
        "personAliases": [
            alias.get("name") for alias in detail.get("aliases", [])
            if alias.get("name")
        ],
        "artistLookupError": detail.get("_lookupError"),
    }


def grouped_personnel_candidates(rows):
    """Group same-person credits while preserving raw relationship evidence."""
    grouped = {}
    for row in rows:
        mbid = row.get("musicbrainzArtistId")
        key = mbid or (row.get("personName") or "").casefold()
        if not key:
            continue
        if key not in grouped:
            grouped[key] = {
                "musicbrainzArtistId": mbid,
                "personName": row.get("personName"),
                "birthDate": row.get("birthDate"),
                "deathDate": row.get("deathDate"),
                "biographyDateStatus": row.get("biographyDateStatus", "unknown"),
                "personDisambiguation": row.get("personDisambiguation"),
                "personAliases": row.get("personAliases", []),
                "instrumentCandidates": [],
                "otherRelationshipTypes": [],
                "sourceRelationshipRows": [],
                "status": "grouped_candidate_requires_review",
            }
        item = grouped[key]
        item["sourceRelationshipRows"].append(row)
        relation_type = (row.get("relationshipType") or "").casefold()
        attributes = row.get("attributes") or []
        if relation_type == "instrument":
            for attribute in attributes:
                if attribute and attribute not in item["instrumentCandidates"]:
                    item["instrumentCandidates"].append(attribute)
        elif relation_type and relation_type not in item["otherRelationshipTypes"]:
            item["otherRelationshipTypes"].append(relation_type)
    return list(grouped.values())


def artist_credit_rows(row, session):
    credits = []
    for credit in row.get("artist-credit", []):
        if not isinstance(credit, dict) or not isinstance(credit.get("artist"), dict):
            continue
        person = credit["artist"]
        mbid = person.get("id")
        detail = get_artist_detail(session, mbid) if mbid else {}
        life = detail.get("life-span") or {}
        credits.append({
            "musicbrainzArtistId": mbid,
            "name": person.get("name"),
            "creditedAs": credit.get("name") or person.get("name"),
            "creditJoinPhrase": credit.get("joinphrase", ""),
            "disambiguation": detail.get("disambiguation") or person.get("disambiguation"),
            "birthDate": life.get("begin"),
            "deathDate": life.get("end"),
            "lifeSpanEnded": life.get("ended"),
            "biographyDateStatus": "source_supplied" if life.get("begin") or life.get("end") else "unknown",
            "personAliases": [
                alias.get("name") for alias in detail.get("aliases", [])
                if alias.get("name")
            ],
            "artistLookupError": detail.get("_lookupError"),
        })
    return credits


def date_candidates(disambiguation):
    """Extract year/month/day-looking strings without asserting they are session dates."""
    candidates = []
    for match in DATE_RE.finditer(disambiguation or ""):
        raw = match.group(0)
        precision = "day" if len(raw.split("-")) == 3 or len(raw.split("/")) == 3 else (
            "month" if len(raw.split("-")) == 2 or len(raw.split("/")) == 2 else "year"
        )
        candidates.append({
            "value": raw,
            "precision": precision,
            "status": "unverified_candidate",
            "sourceField": "MusicBrainz recording disambiguation",
            "note": "Date-like text only; not independently verified as the recording/session date.",
        })
    return candidates


def main():
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    records = {}
    search_log = []

    for artist in ARTISTS:
        try:
            rows = get_recordings(session, artist)
            search_log.append({"artistQuery": artist, "returned": len(rows), "status": "ok"})
        except requests.RequestException as exc:
            search_log.append({"artistQuery": artist, "returned": 0, "status": "error", "message": str(exc)})
            continue

        for row in rows:
            mbid = row.get("id")
            if not mbid or mbid in records:
                continue
            try:
                detail = get_recording_detail(session, mbid)
                # The lookup response is preferred, while retaining search-result fallbacks.
                merged = {**row, **detail}
                credits = artist_credit_rows(merged, session)
                # MusicBrainz can return both linked releases and release groups
                # from the recording lookup. Keep them distinct: a release is an
                # edition; a release group clusters editions of the same product.
                release_groups = []
                release_group_by_id = {}
                for group in merged.get("release-groups", []):
                    group_id = group.get("id")
                    group_row = {
                        "musicbrainzReleaseGroupId": group_id,
                        "title": group.get("title"),
                        "firstReleaseDate": group.get("first-release-date"),
                        "primaryType": group.get("primary-type"),
                        "secondaryTypes": group.get("secondary-types", []),
                        "disambiguation": group.get("disambiguation"),
                        "artistCredits": [
                            {
                                "name": (credit.get("artist") or {}).get("name"),
                                "musicbrainzArtistId": (credit.get("artist") or {}).get("id"),
                                "creditedAs": credit.get("name"),
                            }
                            for credit in group.get("artist-credit", [])
                            if isinstance(credit, dict) and credit.get("artist")
                        ],
                        "dateStatus": (
                            "musicbrainz_source_reported_candidate"
                            if group.get("first-release-date")
                            else "unknown"
                        ),
                        "source": "MusicBrainz recording lookup, release-groups include",
                    }
                    release_groups.append(group_row)
                    if group_id:
                        release_group_by_id[group_id] = group_row

                releases = []
                for release in merged.get("releases", []):
                    embedded_group = release.get("release-group") or {}
                    group_id = embedded_group.get("id")
                    group_row = release_group_by_id.get(group_id, {})
                    releases.append({
                        "musicbrainzReleaseId": release.get("id"),
                        "title": release.get("title"),
                        "date": release.get("date"),
                        "datePrecision": (
                            "day" if len(release.get("date", "").split("-")) == 3 else
                            "month" if len(release.get("date", "").split("-")) == 2 else
                            "year" if release.get("date") else "unknown"
                        ),
                        "country": release.get("country"),
                        "status": release.get("status"),
                        "musicbrainzReleaseGroupId": group_id,
                        "releaseGroupTitle": group_row.get("title") or embedded_group.get("title"),
                        "releaseGroupFirstReleaseDate": group_row.get("firstReleaseDate") or embedded_group.get("first-release-date"),
                    })

                work_relationships = []
                person_relationships = []
                work_credit_candidates = []
                for relation in merged.get("relations", []):
                    if relation.get("work"):
                        target = relation["work"]
                        work_relationships.append({
                            "type": relation.get("type"),
                            "targetId": target.get("id"),
                            "targetName": target.get("title"),
                            "attributes": relation.get("attributes", []),
                            "direction": relation.get("direction"),
                            "source": "MusicBrainz recording relationship",
                            "status": "candidate_work_link_not_curated",
                        })
                        work_id = target.get("id")
                        if work_id:
                            try:
                                work = get_work_detail(session, work_id)
                                for work_relation in work.get("relations", []):
                                    person = work_relation.get("artist") or {}
                                    if person.get("id"):
                                        work_credit_candidates.append({
                                            "workMusicBrainzId": work_id,
                                            "workTitle": work.get("title"),
                                            "musicbrainzArtistId": person.get("id"),
                                            "personName": person.get("name"),
                                            **person_biography(session, person.get("id")),
                                            "relationshipType": work_relation.get("type"),
                                            "attributes": work_relation.get("attributes", []),
                                            "source": "MusicBrainz work artist relationship",
                                            "status": "candidate_composer_lyricist_role_requires_review",
                                        })
                            except requests.RequestException as exc:
                                work_credit_candidates.append({
                                    "workMusicBrainzId": work_id,
                                    "lookupError": str(exc),
                                    "status": "work_lookup_error",
                                })
                    elif relation.get("artist"):
                        person = relation["artist"]
                        person_relationships.append({
                            "musicbrainzArtistId": person.get("id"),
                            "personName": person.get("name"),
                            **person_biography(session, person.get("id")),
                            "relationshipType": relation.get("type"),
                            "attributes": relation.get("attributes", []),
                            "direction": relation.get("direction"),
                            "source": "MusicBrainz recording artist relationship",
                            "status": "candidate_personnel_credit_requires_review",
                        })

                grouped_personnel = grouped_personnel_candidates(person_relationships)
                disambiguation = merged.get("disambiguation")
                records[mbid] = {
                    "musicbrainzRecordingId": mbid,
                    "title": merged.get("title"),
                    "disambiguation": disambiguation,
                    "titleReviewFlags": (
                        ["possible edition/remaster/take suffix; review canonical title"]
                        if re.search(r"\b(remaster(?:ed)?|alternate|alt\.|take\s+\d+|bonus track)\b", merged.get("title") or "", re.I)
                        else []
                    ),
                    "lengthMs": merged.get("length"),
                    "artistCredits": credits,
                    "workRelationshipCandidates": work_relationships,
                    "recordingPersonRelationshipCandidates": person_relationships,
                    "groupedPersonnelCandidates": grouped_personnel,
                    "workCreditCandidates": work_credit_candidates,
                    "musicbrainzFirstReleaseDate": merged.get("first-release-date"),
                    "recordingDate": {
                        "value": None,
                        "status": "unknown",
                        "note": "No verified recording/session date established by this import.",
                    },
                    "recordingDateCandidates": date_candidates(disambiguation),
                    "releases": releases,
                    "releaseGroups": release_groups,
                    "earliestReleaseEvidence": [
                        {
                            "date": group.get("firstReleaseDate"),
                            "precision": (
                                "day" if len((group.get("firstReleaseDate") or "").split("-")) == 3 else
                                "month" if len((group.get("firstReleaseDate") or "").split("-")) == 2 else
                                "year" if group.get("firstReleaseDate") else "unknown"
                            ),
                            "releaseGroupId": group.get("musicbrainzReleaseGroupId"),
                            "releaseGroupTitle": group.get("title"),
                            "status": group.get("dateStatus"),
                            "source": group.get("source"),
                            "note": "MusicBrainz reports this as the earliest release date within the release group; it is not independent proof of the earliest historical issue of this recording.",
                        }
                        for group in release_groups if group.get("firstReleaseDate")
                    ],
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
                        "Artist life-span dates are source-supplied biographical data, not independently verified here.",
                        "Recording artist relationships are candidates, not automatically complete session personnel or instrument credits.",
                        "Grouped personnel are convenience groupings; inspect sourceRelationshipRows and do not treat candidate instruments as verified without review.",
                        "Non-instrument relationships are retained separately and are not presented as instruments.",
                        "Work artist relationships are candidates; composer/lyricist roles must be checked before being treated as definitive.",
                        "First release date is not the recording date.",
                        "Release editions and reissues do not independently establish the earliest historical release.",
                        "Release-group first-release dates are MusicBrainz source assertions within that group, not independent proof of the earliest historical issue of the recording.",
                        "The recording lookup's linked release and release-group lists are limited by the MusicBrainz API; absence from these lists does not prove no other editions exist.",
                        "Search results are a small discovery sample, not a comprehensive jazz dataset.",
                    ],
                }
            except requests.RequestException as exc:
                search_log.append({
                    "artistQuery": artist, "recordingId": mbid,
                    "returned": 0, "status": "recording_detail_error", "message": str(exc),
                })

    payload = {
        "schemaVersion": 4,
        "dataset": "musicbrainz-recording-pilot",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "recordCount": len(records),
        "selection": {
            "method": "small jazz-tagged artist-query sample",
            "perArtistLimit": PER_ARTIST,
            "artists": ARTISTS,
        },
        "searchLog": search_log,
        "enrichmentSummary": {
            "uniqueArtistLookups": len(artist_cache),
            "artistLookupsWithErrors": sum(bool(v.get("_lookupError")) for v in artist_cache.values()),
            "uniqueWorkLookups": len(work_cache),
            "workLookupsWithErrors": sum(bool(v.get("_lookupError")) for v in work_cache.values()),
            "secondaryPeopleEnriched": "birth/death dates and disambiguation attached where MusicBrainz artist lookup succeeds",
            "personnelGroupingPolicy": "grouped by MusicBrainz artist ID; only relationshipType=instrument contributes to instrumentCandidates; all original relationship rows retained",
            "dateCandidatePolicy": "disambiguation text is retained only as unverified candidate evidence",
            "releaseEvidencePolicy": "retain individual release editions separately from release groups; group first-release dates are source-reported candidates, not independently verified earliest historical issues",
        },
        "records": list(records.values()),
    }
    output = Path("artifacts/musicbrainz-pilot.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(records)} unique recording records to {output}")
    print(f"Artist lookups: {len(artist_cache)}; errors: {payload['enrichmentSummary']['artistLookupsWithErrors']}")
    if not records:
        raise SystemExit("No recordings returned; inspect the search log and API availability.")


if __name__ == "__main__":
    main()
