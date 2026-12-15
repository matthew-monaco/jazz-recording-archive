#!/usr/bin/env python3
"""Five-recording smoke test using MetaBrainz's canonical MusicBrainz lookup index.

Discovery is one batch query against the canonical dataset hoster, rather than
one MusicBrainz search per recording. A small number of MBID-based lookups then
retrieve source relationships for the selected recordings.
"""
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

CANONICAL_URL = "https://datasets.listenbrainz.org/mbc-lookup/json"
SPOTIFY_URL = "https://labs.api.listenbrainz.org/spotify-id-from-mbid/json"
MB = "https://musicbrainz.org/ws/2"
UA = "JazzRecordingArchive/0.6 (canonical-dataset smoke test)"
TARGETS = [
    ("Black Bottom Stomp", "Jelly Roll Morton"),
    ("West End Blues", "Louis Armstrong"),
    ("Ko-Ko", "Duke Ellington"),
    ("Ornithology", "Charlie Parker"),
    ("'Round Midnight", "Thelonious Monk"),
]
_last_mb_request = 0.0


def now():
    return datetime.now(timezone.utc).isoformat()


def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def request_json(session, method, url, *, json_body=None, params=None, mb_rate_limit=False):
    global _last_mb_request
    for attempt in range(5):
        if mb_rate_limit:
            wait = 1.1 - (time.monotonic() - _last_mb_request)
            if wait > 0:
                time.sleep(wait)
        try:
            response = session.request(method, url, json=json_body, params=params, timeout=60)
            if mb_rate_limit:
                _last_mb_request = time.monotonic()
            if response.status_code == 429 or response.status_code in (500, 502, 503, 504):
                if attempt == 4:
                    response.raise_for_status()
                retry = response.headers.get("Retry-After")
                try:
                    delay = max(1.0, float(retry)) if retry else min(30.0, 2 ** (attempt + 1))
                except (TypeError, ValueError):
                    delay = min(30.0, 2 ** (attempt + 1))
                print(f"  HTTP {response.status_code}; retrying in {delay:.1f}s", flush=True)
                time.sleep(delay)
                continue
            if not response.ok:
                detail = (response.text or "")[:1200]
                raise requests.HTTPError(
                    f"{response.status_code} {response.reason} for {url}; response: {detail}",
                    response=response,
                )
            return response.json()
        except requests.RequestException:
            if attempt == 4:
                raise
            time.sleep(min(20.0, 2 ** (attempt + 1)))
    raise RuntimeError(f"Request failed: {url}")


def unpack_rows(payload):
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("results", "data", "result", "mbc-lookup"):
            value = payload.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]
        # Some dataset-hoster responses wrap the output in a single object.
        if any(k in payload for k in ("recording_mbid", "recording_name", "recording")):
            return [payload]
    raise ValueError(f"Unexpected canonical lookup response: {type(payload).__name__}")


def canonical_batch_lookup(session):
    # Dataset Hoster defines each input as a parallel list, not a list of
    # per-record dictionaries. Keep the two arrays position-aligned.
    payload = {
        "artist_credit_name": [artist for title, artist in TARGETS],
        "recording_name": [title for title, artist in TARGETS],
    }
    print(f"Submitting one canonical-index batch for {len(TARGETS)} recordings", flush=True)
    response = request_json(session, "POST", CANONICAL_URL, json_body=payload)
    rows = unpack_rows(response)
    print(f"Canonical index returned {len(rows)} candidate rows", flush=True)
    selected = []
    for title, artist in TARGETS:
        matches = []
        for row in rows:
            row_title = row.get("recording_name") or row.get("recording") or row.get("title") or row.get("recording_arg")
            row_artist = row.get("artist_credit_name") or row.get("artist_credit") or row.get("artist") or row.get("artist_credit_arg")
            if norm(row_title) == norm(title) and norm(row_artist) == norm(artist):
                mbid = row.get("recording_mbid") or row.get("recording_id")
                if mbid:
                    matches.append(row)
        by_id = {}
        for row in matches:
            rid = row.get("recording_mbid") or row.get("recording_id")
            score = row.get("score", 0)
            try:
                score = float(score)
            except (TypeError, ValueError):
                score = 0.0
            if rid not in by_id or score > by_id[rid][0]:
                by_id[rid] = (score, row)
        if not by_id:
            raise RuntimeError(f"Canonical index had no exact match for {title} / {artist}")
        ranked = sorted(by_id.values(), key=lambda item: item[0], reverse=True)
        chosen = ranked[0][1]
        chosen["_candidate_count"] = len(by_id)
        chosen["_lookup_score"] = ranked[0][0]
        chosen["_requested_title"] = title
        chosen["_requested_artist"] = artist
        if len(by_id) > 1:
            print(f"  REVIEW: {title} / {artist} has {len(by_id)} distinct canonical recording IDs; highest score retained as an unreviewed candidate", flush=True)
        selected.append(chosen)
    if len({x.get("recording_mbid") or x.get("recording_id") for x in selected}) != len(TARGETS):
        raise RuntimeError("Canonical lookup did not resolve five distinct recording MBIDs")
    return selected


def spotify_batch(session, recordings):
    payload = [{"recording_mbid": rec["id"]} for rec in recordings]
    try:
        rows = request_json(session, "POST", SPOTIFY_URL, json_body=payload)
        if not isinstance(rows, list):
            raise ValueError(f"Unexpected Spotify mapping response: {type(rows).__name__}")
        indexed = {str(x.get("recording_mbid")): x for x in rows if isinstance(x, dict) and x.get("recording_mbid")}
        output = {}
        for rec in recordings:
            row = indexed.get(rec["id"])
            if row is None:
                output[rec["id"]] = {"status": "lookup_error", "note": "MetaBrainz response omitted this recording MBID."}
                continue
            ids = list(dict.fromkeys(x for x in (row.get("spotify_track_ids") or []) if isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9]{22}", x)))
            if len(ids) == 1:
                output[rec["id"]] = {"status": "matched", "trackId": ids[0], "source": "MetaBrainz spotify-id-from-mbid"}
            elif len(ids) > 1:
                output[rec["id"]] = {"status": "ambiguous", "candidateTrackIds": ids, "note": f"MetaBrainz returned {len(ids)} Spotify IDs; none selected automatically."}
            else:
                output[rec["id"]] = {"status": "not_found", "note": "MetaBrainz returned no Spotify track ID for this recording MBID."}
        return output
    except (requests.RequestException, ValueError) as exc:
        note = f"MetaBrainz Spotify-ID lookup failed: {str(exc)[:240]}"
        return {rec["id"]: {"status": "lookup_error", "note": note} for rec in recordings}


def unknown_date(note):
    return {"display": None, "start": None, "end": None, "precision": "unknown", "status": "unknown", "confidence": "unknown", "sourceIds": [], "note": note}


def person_entry(persons, artist):
    pid = artist.get("id")
    name = artist.get("name")
    if not pid or not name:
        return None
    if pid not in persons:
        persons[pid] = {"id": pid, "name": name, "aliases": [], "identifiers": {"musicbrainz": pid}}
    return pid


def main():
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Accept": "application/json"})
    archive_path = Path("src/data/archive.json")
    archive = json.loads(archive_path.read_text(encoding="utf-8"))
    people = {p["id"]: p for p in archive.get("people", [])}
    recordings = {r["id"]: r for r in archive.get("recordings", [])}

    canonical_rows = canonical_batch_lookup(session)
    generated = []
    for row in canonical_rows:
        mbid = row.get("recording_mbid") or row.get("recording_id")
        title = row.get("_requested_title")
        artist_name = row.get("_requested_artist")
        print(f"Enriching {title} — {artist_name} ({mbid})", flush=True)
        detail = request_json(
            session, "GET", f"{MB}/recording/{mbid}",
            params={"fmt": "json", "inc": "artists+artist-credits+releases+work-rels+artist-rels"},
            mb_rate_limit=True,
        )
        credits, works, releases = [], [], []
        sources = [{
            "source": "MetaBrainz MusicBrainz Canonical Data",
            "sourceId": mbid,
            "url": f"https://musicbrainz.org/recording/{mbid}",
            "note": "Recording candidate discovered from the canonical MusicBrainz dataset index; canonical selection is a matching aid, not proof that alternate takes or live performances are equivalent.",
        }, {
            "source": "MusicBrainz JSON web service",
            "sourceId": mbid,
            "url": f"https://musicbrainz.org/recording/{mbid}",
            "note": "Recording-level credits, relationships and release references. Artist-credit is not assumed to be complete session personnel.",
        }]
        for ac in detail.get("artist-credit", []):
            if not isinstance(ac, dict):
                continue
            artist = ac.get("artist") or {}
            pid = person_entry(people, artist)
            if pid:
                credits.append({"personId": pid, "role": "artist_credit", "instruments": [], "creditedAs": ac.get("name") or artist.get("name"), "status": "source_credit", "source": "MusicBrainz artist credit"})
        for rel in detail.get("relations", []):
            if rel.get("target-type") == "artist":
                artist = rel.get("artist") or {}
                pid = person_entry(people, artist)
                if not pid:
                    continue
                rel_type = (rel.get("type") or "").lower()
                attrs = rel.get("attributes") or []
                if rel_type == "instrument":
                    credits.append({"personId": pid, "role": "instrument", "instruments": attrs, "status": "candidate", "source": "MusicBrainz recording relationship"})
                elif rel_type:
                    credits.append({"personId": pid, "role": rel_type.replace("-", "_"), "instruments": [], "status": "candidate", "source": "MusicBrainz recording relationship"})
            elif rel.get("target-type") == "work":
                work = rel.get("work") or {}
                if work.get("id") and not any(w["id"] == work["id"] for w in works):
                    works.append({"id": work["id"], "title": work.get("title") or "Untitled work"})
        for release in detail.get("releases", []):
            rg = release.get("release-group") or {}
            date = release.get("date")
            releases.append({
                "releaseId": release.get("id") or "", "title": release.get("title") or "Untitled release",
                "date": date, "datePrecision": "day" if len(date or "") == 10 else "month" if len(date or "") == 7 else "year" if len(date or "") == 4 else "unknown",
                "releaseGroupId": rg.get("id"), "releaseGroupFirstReleaseDate": rg.get("first-release-date"),
                "country": release.get("country"), "status": release.get("status"),
            })
        candidate_dates = []
        for release in releases:
            if release.get("releaseGroupFirstReleaseDate"):
                candidate_dates.append({"date": release["releaseGroupFirstReleaseDate"], "releaseGroupId": release.get("releaseGroupId"), "releaseGroupTitle": release["title"], "status": "candidate", "source": "MusicBrainz release-group first-release-date"})
        rec = {
            "id": mbid, "title": detail.get("title") or row.get("recording_name") or title,
            "disambiguation": detail.get("disambiguation"), "durationMs": detail.get("length"),
            "recordingDate": unknown_date("No verified recording/session date was established by this canonical-index smoke test."),
            "recordingDateCandidates": [],
            "earliestReleaseDate": unknown_date("Earliest historical issue is not established; MusicBrainz release-group dates are retained only as candidates."),
            "earliestReleaseCandidates": candidate_dates, "credits": credits, "works": works,
            "genres": [], "styles": [], "releases": releases, "identifiers": {"musicbrainz": mbid},
            "sources": sources, "reviewStatus": "needs_review" if row.get("_candidate_count", 1) > 1 else "unreviewed",
            "spotify": {"status": "lookup_pending"},
            "canonicalLookup": {"score": row.get("_lookup_score"), "candidateCount": row.get("_candidate_count", 1), "source": "MetaBrainz MusicBrainz Canonical Data"},
        }
        recordings[mbid] = rec
        generated.append(rec)
        print(f"  {len(credits)} credit rows; {len(works)} works; {len(releases)} release references", flush=True)

    if len(generated) != 5:
        raise RuntimeError(f"Expected exactly five recordings, got {len(generated)}")
    print("Resolving Spotify IDs in one batch request", flush=True)
    spotify = spotify_batch(session, generated)
    for rec in generated:
        rec["spotify"] = spotify[rec["id"]]
        print(f"  {rec['title']}: {rec['spotify']['status']}", flush=True)

    archive.update({
        "schemaVersion": max(archive.get("schemaVersion", 2), 3),
        "generatedAt": now(),
        "sourceDataset": "metabrainz-canonical-index-five-recording-test",
        "recordings": list(recordings.values()),
        "people": list(people.values()),
    })
    archive_path.write_text(json.dumps(archive, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Published dataset file prepared: exactly {len(generated)} test recordings; archive total {len(recordings)}; {len(people)} people.", flush=True)


if __name__ == "__main__":
    main()
