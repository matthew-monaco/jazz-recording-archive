#!/usr/bin/env python3
"""Enrich the five canonical smoke-test recordings already in archive.json.

This is a small follow-up pass: it does not download the 2.2 GB canonical
snapshot, change the target recordings, or infer composition dates from
first-release dates.
"""
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

MB = "https://musicbrainz.org/ws/2"
UA = "JazzRecordingArchive/0.7 (work-credit enrichment)"
ARCHIVE_PATH = Path("src/data/archive.json")
_last_request = 0.0


def request_json(session, url, params=None):
    global _last_request
    for attempt in range(5):
        wait = 1.1 - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        try:
            response = session.get(url, params=params, timeout=40)
            _last_request = time.monotonic()
            if response.status_code in (429, 500, 502, 503, 504):
                if attempt == 4:
                    response.raise_for_status()
                retry = response.headers.get("Retry-After")
                try:
                    delay = max(1.0, float(retry)) if retry else min(20.0, 2 ** (attempt + 1))
                except (TypeError, ValueError):
                    delay = min(20.0, 2 ** (attempt + 1))
                print(f"MusicBrainz HTTP {response.status_code}; retrying in {delay:.1f}s", flush=True)
                time.sleep(delay)
                continue
            response.raise_for_status()
            return response.json()
        except requests.RequestException:
            if attempt == 4:
                raise
            time.sleep(min(20.0, 2 ** (attempt + 1)))
    raise RuntimeError(f"MusicBrainz request failed: {url}")


def unknown_date(note):
    return {
        "display": None, "start": None, "end": None, "precision": "unknown",
        "status": "unknown", "confidence": "unknown", "sourceIds": [], "note": note,
    }


def ensure_person(session, people, artist):
    pid = artist.get("id")
    if not pid:
        return None
    entry = people.setdefault(pid, {
        "id": pid, "name": artist.get("name") or "Unknown artist",
        "aliases": [], "identifiers": {"musicbrainz": pid},
    })
    if not entry.get("birthDate") and not entry.get("deathDate"):
        detail = request_json(session, f"{MB}/artist/{pid}", {"fmt": "json", "inc": "aliases"})
        life = detail.get("life-span") or {}
        entry["name"] = detail.get("name") or entry.get("name")
        entry["birthDate"] = life.get("begin")
        entry["deathDate"] = life.get("end")
        entry["disambiguation"] = detail.get("disambiguation") or entry.get("disambiguation")
        entry["aliases"] = list(dict.fromkeys(
            (entry.get("aliases") or []) +
            [a.get("name") for a in detail.get("aliases", []) if a.get("name")]
        ))
    return pid


def main():
    if not ARCHIVE_PATH.is_file():
        raise FileNotFoundError(ARCHIVE_PATH)
    archive = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    people = {p["id"]: p for p in archive.get("people", [])}
    targets = [r for r in archive.get("recordings", []) if r.get("canonicalLookup")]
    if len(targets) != 5:
        raise RuntimeError(f"Expected exactly five canonical test recordings in archive; found {len(targets)}")

    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Accept": "application/json"})
    for recording in targets:
        print(f"Enriching works for {recording.get('title')} ({recording['id']})", flush=True)
        updated_works = []
        for work_ref in recording.get("works", []):
            wid = work_ref.get("id")
            if not wid:
                updated_works.append(work_ref)
                continue
            detail = request_json(session, f"{MB}/work/{wid}", {"fmt": "json", "inc": "artist-rels"})
            composers, lyricists = [], []
            for rel in detail.get("relations", []):
                if rel.get("target-type") != "artist":
                    continue
                rel_type = (rel.get("type") or "").casefold().replace("-", " ")
                if rel_type not in ("composer", "lyricist"):
                    continue
                artist = rel.get("artist") or {}
                pid = ensure_person(session, people, artist)
                if not pid:
                    continue
                destination = composers if rel_type == "composer" else lyricists
                if pid not in destination:
                    destination.append(pid)
                credit = {
                    "personId": pid, "role": rel_type, "instruments": [],
                    "status": "candidate", "source": "MusicBrainz work relationship",
                    "workTitle": detail.get("title") or work_ref.get("title"),
                }
                if not any(c.get("personId") == pid and c.get("role") == rel_type and c.get("workTitle") == credit["workTitle"] for c in recording.setdefault("credits", [])):
                    recording["credits"].append(credit)

            updated = dict(work_ref)
            updated["title"] = detail.get("title") or work_ref.get("title")
            updated["composerIds"] = composers
            updated["lyricistIds"] = lyricists
            updated["firstReleaseDate"] = detail.get("first-release-date")
            updated["compositionDate"] = work_ref.get("compositionDate") or unknown_date(
                "MusicBrainz provides a work first-release date, not a verified date of composition."
            )
            updated_works.append(updated)
        recording["works"] = updated_works
        recording.setdefault("sources", []).append({
            "source": "MusicBrainz work relationships",
            "sourceId": ";".join(w.get("id", "") for w in updated_works),
            "note": "Composer and lyricist relationships are source-reported candidates. A work first-release date is not treated as its composition date.",
        })

        spotify = recording.get("spotify") or {}
        candidate_ids = spotify.get("candidateTrackIds") or []
        if spotify.get("status") == "ambiguous" and candidate_ids:
            spotify["candidateMatches"] = [
                {"trackId": track_id, "confidenceRank": rank, "rankingSource": "MetaBrainz matching score order"}
                for rank, track_id in enumerate(candidate_ids, start=1)
            ]
            spotify["rankingMethod"] = (
                "MetaBrainz returns candidates ordered by its matching score, highest first; "
                "the service does not expose the numeric score."
            )
            spotify["suggestedTrackId"] = candidate_ids[0]
            recording["spotify"] = spotify

    archive["people"] = list(people.values())
    archive["generatedAt"] = datetime.now(timezone.utc).isoformat()
    archive["sourceDataset"] = "metabrainz-canonical-five-with-work-credit-enrichment"
    ARCHIVE_PATH.write_text(json.dumps(archive, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Enrichment complete: exactly five canonical recordings processed.", flush=True)


if __name__ == "__main__":
    main()
