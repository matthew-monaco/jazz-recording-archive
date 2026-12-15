#!/usr/bin/env python3
"""Build a bounded, provenance-first cross-source jazz metadata validation sample.

This is deliberately a research generator, not an automatic fact-filler:
MusicBrainz supplies recording/person identities; Wikidata and the Library of
Congress supply review candidates. No external candidate is promoted to a
verified recording fact by this script.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import requests

MB_API = "https://musicbrainz.org/ws/2"
WDQS_API = "https://query.wikidata.org/sparql"
LOC_API = "https://www.loc.gov/search/"
USER_AGENT = "JazzRecordingArchive/0.4 (non-commercial research; contact via repository)"
ARTISTS = [
    "Jelly Roll Morton", "Louis Armstrong", "Duke Ellington",
    "Billie Holiday", "Charlie Parker", "Thelonious Monk",
    "Miles Davis", "John Coltrane", "Charles Mingus",
    "Ornette Coleman", "Weather Report", "Esperanza Spalding",
]
MB_INTERVAL = 1.1
last_mb_request = 0.0


def now():
    return datetime.now(timezone.utc).isoformat()


def get_json(session, url, params=None, *, mb=False, timeout=60, attempts=5):
    global last_mb_request
    for attempt in range(attempts):
        if mb:
            wait = MB_INTERVAL - (time.monotonic() - last_mb_request)
            if wait > 0:
                time.sleep(wait)
        try:
            response = session.get(url, params=params, timeout=timeout)
            if mb:
                last_mb_request = time.monotonic()
            if response.status_code in (429, 500, 502, 503, 504):
                if attempt == attempts - 1:
                    response.raise_for_status()
                retry = response.headers.get("Retry-After")
                try:
                    delay = float(retry) if retry else 2 ** attempt
                except ValueError:
                    delay = 2 ** attempt
                time.sleep(min(max(delay, 1), 30))
                continue
            response.raise_for_status()
            return response.json()
        except (requests.Timeout, requests.ConnectionError):
            if attempt == attempts - 1:
                raise
            time.sleep(min(2 ** attempt, 20))
    raise RuntimeError("Request retry loop ended unexpectedly")


def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", (value or "").casefold()).strip()

def spotify_search_title(title):
    base = re.sub(r"\s*[[(].*?[\)\]]\s*", " ", title or "")
    base = re.sub(r"\b(remaster(?:ed)?|mono|stereo|live|take\s*\d+|alternate take|edit|version)\b", " ", base, flags=re.I)
    return re.sub(r"\s+", " ", base).strip() or (title or "")


def spotify_search_items(session, token, recording):
    """Make one rate-limit-aware Spotify search per recording for both match modes."""
    title = recording.get("title") or ""
    credits = [c.get("name") for c in recording.get("artistCredits", []) if c.get("name")]
    if not title or not credits:
        return [], None, "missing_title_or_artist_credit"
    base = spotify_search_title(title)
    query = f'track:"{base}" artist:"{credits[0]}"'
    for attempt in range(6):
        response = session.get(
            "https://api.spotify.com/v1/search",
            params={"q": query, "type": "track", "limit": 20, "market": "US"},
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        )
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            try:
                delay = max(float(retry_after), 1.0) if retry_after else min(5 * (2 ** attempt), 120)
            except ValueError:
                delay = min(5 * (2 ** attempt), 120)
            print(f"  Spotify rate limited; waiting {delay:g}s (retry {attempt + 1}/6)", flush=True)
            if attempt == 5:
                return None, query, "rate_limited_after_retries"
            time.sleep(delay)
            continue
        if response.status_code in (500, 502, 503, 504) and attempt < 5:
            time.sleep(min(2 ** attempt, 30))
            continue
        response.raise_for_status()
        return response.json().get("tracks", {}).get("items", []), query, None
    return None, query, "spotify_search_retries_exhausted"


def spotify_access_token(session):
    client_id = os.environ.get("SPOTIFY_CLIENT_ID")
    client_secret = os.environ.get("SPOTIFY_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise RuntimeError(
            "Spotify lookup requires GitHub Actions secrets SPOTIFY_CLIENT_ID "
            "and SPOTIFY_CLIENT_SECRET. Add both before running this workflow."
        )
    response = session.post(
        "https://accounts.spotify.com/api/token",
        data={"grant_type": "client_credentials"},
        auth=(client_id, client_secret),
        timeout=20,
    )
    response.raise_for_status()
    token = response.json().get("access_token")
    if not token:
        raise RuntimeError("Spotify token response did not contain an access token.")
    return token


def spotify_track_candidate(recording, spotify_items):
    title = recording.get("title") or ""
    credits = [c.get("name") for c in recording.get("artistCredits", []) if c.get("name")]
    if not title or not credits:
        return {
            "spotifyTrackId": None, "spotifyStatus": "not_found_on_spotify",
            "spotifyReason": "missing_title_or_artist_credit",
            "spotifyCheckedAt": now(),
        }

    items = spotify_items or []
    wanted_title = norm(title)
    wanted_artists = {norm(x) for x in credits}
    matches = []
    for item in items:
        if norm(item.get("name")) != wanted_title:
            continue
        spotify_artists = {norm(a.get("name")) for a in item.get("artists", [])}
        if not (wanted_artists & spotify_artists):
            continue
        mb_duration = recording.get("lengthMs")
        sp_duration = item.get("duration_ms")
        difference = abs(mb_duration - sp_duration) if mb_duration and sp_duration else None
        if difference is not None and difference > 10000:
            continue
        matches.append((difference, item.get("id")))

    matches.sort(key=lambda x: (x[0] is None, x[0] if x[0] is not None else 0))
    chosen = None
    reason = "no_exact_title_artist_duration_match"
    if len(matches) == 1:
        chosen = matches[0]
    elif len(matches) > 1 and matches[0][0] is not None:
        best = matches[0][0]
        second = matches[1][0]
        if second - best > 1000:
            chosen = matches[0]
        else:
            reason = "multiple_equally_plausible_spotify_tracks"
    elif len(matches) > 1:
        reason = "multiple_exact_title_artist_matches_without_duration"

    if chosen and chosen[1]:
        return {
            "spotifyTrackId": chosen[1],
            "spotifyStatus": "found",
            "spotifyMatchMethod": "exact_normalized_title_and_artist; duration within 10 seconds when available",
            "spotifyDurationDifferenceMs": chosen[0],
            "spotifyCheckedAt": now(),
        }
    return {
        "spotifyTrackId": None,
        "spotifyStatus": "not_found_on_spotify",
        "spotifyReason": reason,
        "spotifyCheckedAt": now(),
    }


def spotify_fuzzy_candidates(recording, spotify_items, query=None):
    """Rank loose Spotify candidates; never confirm them automatically."""
    title = recording.get("title") or ""
    credits = [c.get("name") for c in recording.get("artistCredits", []) if c.get("name")]
    if not title or not credits:
        return {"status": "not_searchable", "candidates": []}
    base = spotify_search_title(title)
    artist = credits[0]
    items = spotify_items or []
    def sim(a, b):
        a, b = norm(a), norm(b)
        if not a or not b: return 0.0
        seq = difflib.SequenceMatcher(None, a, b).ratio()
        aa, bb = set(a.split()), set(b.split())
        tok = len(aa & bb) / len(aa | bb) if aa and bb else 0.0
        return max(seq, tok)
    ranked = []
    for item in items:
        ts = sim(base, item.get("name", ""))
        names = [x.get("name", "") for x in item.get("artists", [])]
        ars = max((sim(artist, x) for x in names), default=0.0)
        if ts < 0.72 or ars < 0.65: continue
        mbd, spd = recording.get("lengthMs"), item.get("duration_ms")
        diff = abs(mbd - spd) if mbd and spd else None
        ranked.append({"spotifyTrackId": item.get("id"), "titleSimilarity": round(ts, 4), "artistSimilarity": round(ars, 4), "combinedSimilarity": round(0.65 * ts + 0.35 * ars, 4), "durationDifferenceMs": diff, "durationWithin10Seconds": diff is None or diff <= 10000, "reviewStatus": "candidate_requires_human_review"})
    ranked.sort(key=lambda x: (x["combinedSimilarity"], x["durationWithin10Seconds"], -(x["durationDifferenceMs"] or 0)), reverse=True)
    return {"status": "candidates_found" if ranked else "no_fuzzy_candidate", "method": "loose title query plus normalized title/artist similarity", "query": query, "candidates": ranked[:5], "warning": "Candidates may be covers, reissues or alternate takes; human review required."}

def resolve_artist(session, name):
    data = get_json(session, f"{MB_API}/artist/", {
        "query": f'artist:"{name}"', "fmt": "json", "limit": 10,
    }, mb=True)
    candidates = data.get("artists", [])
    exact = [a for a in candidates if norm(a.get("name")) == norm(name)]
    if len(exact) != 1:
        return None, {
            "query": name, "status": "needs_identity_review",
            "candidates": [{
                "id": a.get("id"), "name": a.get("name"),
                "disambiguation": a.get("disambiguation"),
                "type": a.get("type"), "score": a.get("score"),
            } for a in candidates[:8]],
        }
    artist = exact[0]
    return artist, {
        "query": name, "status": "resolved",
        "musicbrainzArtistId": artist.get("id"),
        "resolvedName": artist.get("name"),
        "disambiguation": artist.get("disambiguation"),
    }


def stratified_sample(rows, count):
    """Select recordings spread across MusicBrainz-reported release years."""
    unique = {r.get("id"): r for r in rows if r.get("id")}
    ordered = sorted(
        unique.values(),
        key=lambda r: (r.get("first-release-date") or "9999", norm(r.get("title"))),
    )
    if len(ordered) <= count:
        return ordered
    indexes = []
    for i in range(count):
        idx = round(i * (len(ordered) - 1) / max(count - 1, 1))
        if idx not in indexes:
            indexes.append(idx)
    return [ordered[i] for i in indexes]


def recording_from_mb(row, artist_name):
    mbid = row["id"]
    credits = []
    for credit in row.get("artist-credit", []):
        if not isinstance(credit, dict):
            continue
        artist = credit.get("artist") or {}
        credits.append({
            "musicbrainzArtistId": artist.get("id"),
            "name": artist.get("name"),
            "creditedAs": credit.get("name") or artist.get("name"),
            "joinPhrase": credit.get("joinphrase", ""),
            "disambiguation": artist.get("disambiguation"),
        })
    date = row.get("first-release-date")
    assertions = [{
        "assertionId": f"mb:{mbid}:title",
        "entityType": "recording", "entityId": mbid, "field": "title",
        "value": row.get("title"), "source": "MusicBrainz",
        "sourceRecordId": mbid, "sourceUrl": f"https://musicbrainz.org/recording/{mbid}",
        "retrievedAt": now(), "evidenceType": "database_record",
        "confidence": "source_reported", "reviewStatus": "unreviewed",
        "note": "Recording title as returned by the MusicBrainz recording browse.",
    }]
    if date:
        assertions.append({
            "assertionId": f"mb:{mbid}:first-release-date",
            "entityType": "recording", "entityId": mbid,
            "field": "musicbrainz_first_release_date", "value": date,
            "source": "MusicBrainz", "sourceRecordId": mbid,
            "sourceUrl": f"https://musicbrainz.org/recording/{mbid}",
            "retrievedAt": now(), "evidenceType": "database_record",
            "confidence": "source_reported", "reviewStatus": "unreviewed",
            "note": "MusicBrainz first-release-date is not a recording/session date and does not by itself prove the earliest historical issue.",
        })
    for credit in credits:
        if credit.get("musicbrainzArtistId"):
            assertions.append({
                "assertionId": f"mb:{mbid}:artist:{credit['musicbrainzArtistId']}",
                "entityType": "recording", "entityId": mbid,
                "field": "artist_credit", "value": credit,
                "source": "MusicBrainz", "sourceRecordId": mbid,
                "sourceUrl": f"https://musicbrainz.org/recording/{mbid}",
                "retrievedAt": now(), "evidenceType": "database_relationship",
                "confidence": "source_reported", "reviewStatus": "unreviewed",
                "note": "Artist credit is not assumed to be a complete session personnel list.",
            })
    return {
        "musicbrainzRecordingId": mbid,
        "title": row.get("title"),
        "disambiguation": row.get("disambiguation"),
        "lengthMs": row.get("length"),
        "musicbrainzFirstReleaseDate": date,
        "discoveryArtist": artist_name,
        "artistCredits": credits,
        "recordingDate": {"value": None, "status": "unknown"},
        "earliestHistoricalRelease": {"value": None, "status": "unknown"},
        "assertions": assertions,
        "externalCandidates": [],
        "reviewStatus": "unreviewed",
    }


def wikidata_people(session, artist_ids):
    ids = sorted({x for x in artist_ids if x})
    if not ids:
        return {}
    values = " ".join(json.dumps(x) for x in ids)
    query = f"""
    SELECT ?mbid ?person ?personLabel ?birth ?death WHERE {{
      VALUES ?mbid {{ {values} }}
      ?person wdt:P434 ?mbid .
      OPTIONAL {{ ?person wdt:P569 ?birth . }}
      OPTIONAL {{ ?person wdt:P570 ?death . }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }}
    """
    data = get_json(session, WDQS_API, {"query": query, "format": "json"}, timeout=90)
    grouped = {}
    for item in data.get("results", {}).get("bindings", []):
        mbid = item.get("mbid", {}).get("value")
        if not mbid:
            continue
        person_uri = item.get("person", {}).get("value", "")
        qid = person_uri.rsplit("/", 1)[-1] if person_uri else None
        grouped.setdefault(mbid, []).append({
            "wikidataId": qid,
            "label": item.get("personLabel", {}).get("value"),
            "birthDate": item.get("birth", {}).get("value"),
            "deathDate": item.get("death", {}).get("value"),
            "sourceUrl": person_uri,
            "matchMethod": "exact MusicBrainz artist identifier (Wikidata property P434)",
            "reviewStatus": "candidate_requires_review",
        })
    return grouped


def loc_candidates(session, recording):
    query = " ".join(x for x in [recording.get("title"), *[
        c.get("name") for c in recording.get("artistCredits", [])[:2]
    ]] if x)
    data = get_json(session, LOC_API, {
        "fo": "json", "q": query, "c": 5,
        "at": "results,pagination",
    }, timeout=60)
    results = []
    for item in data.get("results", [])[:5]:
        title = item.get("title")
        results.append({
            "title": title,
            "date": item.get("date"),
            "contributors": item.get("contributor") or item.get("contributors"),
            "description": item.get("description"),
            "id": item.get("id"),
            "url": item.get("url"),
            "format": item.get("original_format"),
            "titleNormalizedMatch": bool(title and norm(title) == norm(recording.get("title"))),
            "matchMethod": "Library of Congress catalogue search; candidate only",
            "reviewStatus": "candidate_requires_review",
        })
    return {
        "source": "Library of Congress",
        "query": query,
        "retrievedAt": now(),
        "candidateCount": len(results),
        "candidates": results,
        "warning": "A search result is not proof that this is the same performance, take, or release.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-artist", type=int, default=5)
    parser.add_argument("--output", default="artifacts/jazz-evidence-validation.json")
    args = parser.parse_args()
    if not 1 <= args.per_artist <= 10:
        raise SystemExit("--per-artist must be between 1 and 10")

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
    records = {}
    artist_log = []
    artist_ids = []

    for name in ARTISTS:
        print(f"Resolving {name}", flush=True)
        try:
            artist, log = resolve_artist(session, name)
            artist_log.append(log)
            if not artist:
                continue
            artist_id = artist["id"]
            artist_ids.append(artist_id)
            data = get_json(session, f"{MB_API}/recording/", {
                "artist": artist_id, "fmt": "json", "limit": 100,
                "inc": "artist-credits",
            }, mb=True)
            selected = stratified_sample(data.get("recordings", []), args.per_artist)
            for row in selected:
                record = recording_from_mb(row, name)
                records.setdefault(record["musicbrainzRecordingId"], record)
            print(f"  selected {len(selected)} from {data.get('recording-count', 0)} recordings", flush=True)
        except requests.RequestException as exc:
            artist_log.append({"query": name, "status": "request_error", "message": str(exc)})

    # Resolve biographies in one batched Wikidata query, using exact MB artist IDs.
    print("Checking Wikidata person identifiers", flush=True)
    try:
        wd_people = wikidata_people(session, artist_ids)
    except requests.RequestException as exc:
        wd_people = {}
        wikidata_error = str(exc)
    else:
        wikidata_error = None

    person_candidates = []
    for mbid, candidates in wd_people.items():
        person_candidates.extend([{"musicbrainzArtistId": mbid, **x} for x in candidates])
        for record in records.values():
            for credit in record["artistCredits"]:
                if credit.get("musicbrainzArtistId") == mbid:
                    for candidate in candidates:
                        record["externalCandidates"].append({
                            "source": "Wikidata", "entityType": "person",
                            "candidate": candidate,
                        })

    # Spotify strict and fuzzy matching share one search response per recording.
    # Rate-limit/API failures are recorded as lookup errors, never mislabeled
    # as "not found"; a persistent 429 pauses further Spotify calls.
    print("Authenticating Spotify catalogue search", flush=True)
    spotify_token = spotify_access_token(session)
    print(f"Searching Spotify for {len(records)} recordings", flush=True)
    spotify_rate_limited = False
    for index, record in enumerate(records.values(), start=1):
        if spotify_rate_limited:
            spotify_items, spotify_query, spotify_error = None, None, "skipped_after_prior_rate_limit"
        else:
            spotify_items, spotify_query, spotify_error = spotify_search_items(session, spotify_token, record)
        if spotify_error:
            if spotify_error == "rate_limited_after_retries":
                spotify_rate_limited = True
            record.update({
                "spotifyTrackId": None,
                "spotifyStatus": "lookup_error",
                "spotifyReason": spotify_error,
                "spotifyCheckedAt": now(),
            })
            record["spotifyFuzzyExperiment"] = {
                "status": "lookup_error",
                "query": spotify_query,
                "candidates": [],
                "reason": spotify_error,
            }
        else:
            record.update(spotify_track_candidate(record, spotify_items))
            record["spotifyFuzzyExperiment"] = spotify_fuzzy_candidates(record, spotify_items, spotify_query)
        if index % 5 == 0 or index == len(records):
            print(f"  Spotify combined strict + fuzzy lookup {index}/{len(records)}", flush=True)

    # LOC search can be slow or rate-limited. Probe only eight evenly spread
    # recordings, with a 20-second timeout and one retry, so this validation
    # job remains bounded. All other records are explicitly marked unqueried.
    record_list = list(records.values())
    loc_indexes = set()
    if record_list:
        probe_count = min(8, len(record_list))
        loc_indexes = {
            round(i * (len(record_list) - 1) / max(probe_count - 1, 1))
            for i in range(probe_count)
        }
    for index, record in enumerate(record_list):
        if index not in loc_indexes:
            record["externalCandidates"].append({
                "source": "Library of Congress",
                "status": "not_queried_sample_limit",
                "reviewStatus": "not_available",
                "note": "LOC probing was limited to eight evenly spread records to keep the run bounded.",
            })
            continue
        print(f"  LOC probe {index + 1}/{len(record_list)}", flush=True)
        try:
            record["externalCandidates"].append(loc_candidates(session, record))
        except requests.RequestException as exc:
            record["externalCandidates"].append({
                "source": "Library of Congress", "status": "lookup_error",
                "message": str(exc), "reviewStatus": "not_available",
            })

    payload = {
        "schemaVersion": 1,
        "dataset": "jazz-evidence-validation",
        "generatedAt": now(),
        "purpose": "Bounded cross-source validation; not a production import and not a curated discography.",
        "selection": {
            "method": "12 named jazz artists; exact MusicBrainz artist-name resolution; recording browse; deterministic spread across MusicBrainz first-release-date ordering.",
            "artists": ARTISTS,
            "perArtistMaximum": args.per_artist,
            "genrePolicy": "Artist seed list is the discovery boundary; individual recording scope still requires review.",
        },
        "sourceRegistry": [
            {"name": "MusicBrainz", "role": "recording and artist identity backbone",
             "licence": "Core database CC0; supplementary datasets have separate terms",
             "status": "used", "policy": "Preserve MBIDs and source assertions; first-release-date is not a session date."},
            {"name": "Wikidata", "role": "person identity and life-date candidates",
             "licence": "CC0", "status": "used",
             "policy": "Exact MusicBrainz artist identifier (P434); all returned values remain review candidates."},
            {"name": "Library of Congress", "role": "historical catalogue search candidates",
             "licence": "Check item-level rights and reuse terms", "status": "used",
             "policy": "Search hits are candidate links only; no automatic recording/release match."},
            {"name": "Discography of American Historical Recordings (DAHR)", "role": "historical master/session evidence",
             "licence": "Reuse/bulk access terms require review", "status": "planned_not_queried",
             "policy": "Do not scrape or bulk-copy until permitted access and reuse are established."},
            {"name": "Discogs", "role": "release and edition corroboration",
             "licence": "API and dump terms differ; persistent API storage restrictions require review",
             "status": "deferred_pending_terms_review",
             "policy": "Not used as a bulk persistent ingestion source in this validation run."},
        ],
        "artistResolutionLog": artist_log,
        "wikidataLookup": {"method": "batched exact MB artist ID via Wikidata P434",
                           "candidatePeople": len(person_candidates), "error": wikidata_error},
        "summary": {
            "recordings": len(records),
            "uniqueMusicBrainzArtistIds": len(set(artist_ids)),
            "recordingsWithLocCandidates": sum(any(x.get("source") == "Library of Congress" and x.get("candidateCount", 0) for x in r["externalCandidates"]) for r in records.values()),
            "recordingDateVerifiedCount": 0,
            "earliestHistoricalReleaseVerifiedCount": 0,
            "spotifyTrackIdsFound": sum(r.get("spotifyStatus") == "found" for r in records.values()),
            "spotifyNotFound": sum(r.get("spotifyStatus") == "not_found_on_spotify" for r in records.values()),
            "spotifyLookupErrors": sum(r.get("spotifyStatus") == "lookup_error" for r in records.values()),
            "spotifyFuzzyRecordsWithCandidates": sum(r.get("spotifyFuzzyExperiment", {}).get("status") == "candidates_found" for r in records.values()),
            "spotifyFuzzyCandidateCount": sum(len(r.get("spotifyFuzzyExperiment", {}).get("candidates", [])) for r in records.values()),
            "automaticExternalFactPromotions": 0,
        },
        "records": list(records.values()),
        "personCandidates": person_candidates,
        "limitations": [
            "The sample is deliberately small and artist-seeded, not a census of jazz.",
            "MusicBrainz artist credits are not assumed to be complete session personnel.",
            "MusicBrainz first-release-date is not a recording date or independent proof of earliest historical issue.",
            "Wikidata and Library of Congress results are candidates, not verified facts.",
            "DAHR and Discogs are not ingested until access, licensing and matching procedures are validated.",
            "Strict Spotify matches use exact title/artist matching and a 10-second duration tolerance when available; ambiguous matches are marked not found.",
            "A separate fuzzy experiment stores up to five ranked candidate track IDs and similarity scores; candidates are never promoted to confirmed matches and require human review.",
            "Only Spotify track IDs and minimal match outcomes are retained from Spotify responses; Spotify catalogue metadata is not copied into the dataset.",
            "No external candidate is automatically merged into canonical recording fields.",
        ],
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(records)} recordings and {len(person_candidates)} person candidates to {output}")
    if not records:
        raise SystemExit("No recordings collected; inspect artist resolution logs.")


if __name__ == "__main__":
    main()
