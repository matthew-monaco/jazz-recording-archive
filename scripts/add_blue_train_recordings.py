#!/usr/bin/env python3
"""Build a non-destructive three-recording Blue Train addition candidate.

All three identities were individually inspected in the preceding workflow.
This script re-fetches those exact MBIDs, adds each as a separate recording,
retains MusicBrainz claims as source evidence, and never deploys or writes main.
"""
import argparse, hashlib, json, time, uuid
from pathlib import Path
import requests

RECORDINGS = [
    "1f1fd94d-35f2-4ca4-8b29-01100caa2a19",  # studio, 1957-09-15
    "5fd651f1-db8a-4df2-af8e-df19ad378dd0",  # Stockholm, 1961-11-23
    "b71ad0d1-b475-4f7c-be5e-c7b4e58a6591",  # Helsinki, 1961-11-22
]
BASE = "https://musicbrainz.org/ws/2"
INC = "artist-credits+isrcs+releases+work-rels+artist-rels+place-rels+event-rels+area-rels"
NAMESPACE = uuid.UUID("0a5ec1d2-bf4a-4a63-8db9-95c6b5b4a2d1")
SOURCE = "MusicBrainz recording API"
POLICY = "MusicBrainz evidence retained as unreviewed source assertions; release list is limited and not proof of earliest/original issue."

def uid(kind, value):
    return str(uuid.uuid5(NAMESPACE, kind + ":" + value))

def unknown_date(note):
    return {"display": None, "start": None, "end": None, "precision": "unknown",
            "status": "unknown", "confidence": "unknown", "sourceIds": [], "note": note}

def api_get(session, path, params):
    last = None
    for attempt, delay in enumerate((0, 3, 8), 1):
        if delay:
            time.sleep(delay)
        response = session.get(f"{BASE}/{path}", params=params, timeout=30)
        if response.status_code == 200:
            return response.json()
        last = f"HTTP {response.status_code}: {response.text[:400]}"
        if response.status_code not in (429, 500, 502, 503, 504):
            break
    raise RuntimeError(last or "MusicBrainz request failed")

def credits_from_recording(data):
    people = {}
    credits = []
    for item in data.get("relations") or []:
        if not isinstance(item, dict):
            continue
        artist = item.get("artist")
        if not isinstance(artist, dict) or not artist.get("id") or not artist.get("name"):
            continue
        typ = (item.get("type") or "").lower()
        if typ not in ("instrument", "vocal", "performer", "conductor", "performing orchestra"):
            continue
        mbid, name = artist["id"], artist["name"]
        person_id = uid("person-mbid", mbid)
        people[mbid] = {"id": person_id, "name": name, "aliases": [],
                        "identifiers": {"musicbrainz": mbid},
                        "birthDate": None, "deathDate": None,
                        "disambiguation": None}
        instruments = list(item.get("attributes") or [])
        credits.append({
            "personId": person_id, "role": "performer",
            "instruments": instruments, "creditedAs": name,
            "status": "source_credit", "source": SOURCE,
            "sourceId": mbid, "sourceUrl": f"https://musicbrainz.org/artist/{mbid}",
            "reviewStatus": "not_reviewed"
        })
    # Recording artist-credit is retained separately; it is not assumed to be complete personnel.
    for item in data.get("artist-credit") or []:
        if not isinstance(item, dict):
            continue
        artist = item.get("artist")
        if not isinstance(artist, dict) or not artist.get("id") or not artist.get("name"):
            continue
        mbid, name = artist["id"], artist["name"]
        person_id = uid("person-mbid", mbid)
        people.setdefault(mbid, {"id": person_id, "name": name, "aliases": [],
                                 "identifiers": {"musicbrainz": mbid},
                                 "birthDate": None, "deathDate": None,
                                 "disambiguation": None})
        credits.append({
            "personId": person_id, "role": "artist_credit", "instruments": [],
            "creditedAs": item.get("name") or name, "status": "source_credit",
            "source": SOURCE, "sourceId": mbid,
            "sourceUrl": f"https://musicbrainz.org/artist/{mbid}",
            "reviewStatus": "not_reviewed"
        })
    # Stable de-duplication of identical role/person/instrument assertions.
    unique = {}
    for credit in credits:
        key = (credit["personId"], credit["role"], tuple(credit["instruments"]))
        unique[key] = credit
    return list(unique.values()), people

def simplify_releases(data, recording_id):
    rows = []
    for rel in data.get("releases") or []:
        if not isinstance(rel, dict) or not rel.get("id"):
            continue
        rows.append({
            "releaseId": rel["id"], "title": rel.get("title") or "",
            "date": rel.get("date") or "", "datePrecision": (
                "day" if len(rel.get("date") or "") == 10 else
                "month" if len(rel.get("date") or "") == 7 else
                "year" if len(rel.get("date") or "") == 4 else "unknown"),
            "releaseGroupId": (rel.get("release-group") or {}).get("id"),
            "releaseGroupFirstReleaseDate": None,
            "country": rel.get("country"), "status": rel.get("status"),
            "source": SOURCE, "sourceRecordId": rel["id"],
            "sourceUrl": f"https://musicbrainz.org/release/{rel['id']}",
            "reviewStatus": "candidate_not_reviewed"
        })
    return rows

def build_candidate(archive, source_records):
    existing_mbids = {((r.get("identifiers") or {}).get("musicbrainz")) for r in archive.get("recordings", [])}
    people = json.loads(json.dumps(archive.get("people", [])))
    people_by_mbid = {((p.get("identifiers") or {}).get("musicbrainz")): p for p in people}
    candidate = json.loads(json.dumps(archive))
    added, assertions, skipped = [], [], []
    for mbid in RECORDINGS:
        data = source_records.get(mbid)
        if data is None:
            skipped.append({"mbid": mbid, "reason": "source record missing"})
            continue
        if mbid in existing_mbids:
            skipped.append({"mbid": mbid, "reason": "already exists in archive"})
            continue
        title = data.get("title") or "Blue Train"
        credits, new_people = credits_from_recording(data)
        for person_mbid, person in new_people.items():
            existing = people_by_mbid.get(person_mbid)
            if existing:
                person_id = existing["id"]
                for credit in credits:
                    if credit["personId"] == person["id"]:
                        credit["personId"] = person_id
            else:
                people.append(person)
                people_by_mbid[person_mbid] = person
        disambiguation = data.get("disambiguation") or ""
        date_clues = []
        places = []
        for rel in data.get("relations") or []:
            if not isinstance(rel, dict):
                continue
            if rel.get("begin"):
                date_clues.append(rel["begin"])
            target = rel.get("place") or rel.get("event") or rel.get("area")
            if isinstance(target, dict) and target.get("name"):
                places.append({"type": rel.get("type"), "name": target["name"],
                               "attributes": rel.get("attributes") or []})
        date_clues = sorted(set(date_clues))
        recording_id = uid("recording-mbid", mbid)
        release_rows = simplify_releases(data, mbid)
        isrcs = sorted({x.get("id") for x in data.get("isrcs") or [] if isinstance(x, dict) and x.get("id")})
        duration = data.get("length")
        recording = {
            "id": recording_id, "title": title,
            "disambiguation": disambiguation,
            "durationMs": duration,
            "recordingDate": unknown_date("Recording/session date has not been independently reviewed; see source-backed date candidates."),
            "recordingDateCandidates": [{
                "display": date, "start": date, "end": date, "precision": "day",
                "status": "source_assertion_not_reviewed", "confidence": "source_clue",
                "sourceIds": [mbid],
                "source": SOURCE,
                "sourceUrl": f"https://musicbrainz.org/recording/{mbid}",
                "note": "MusicBrainz recording disambiguation/recorded-at relationship clue; not independently verified."
            } for date in date_clues],
            "earliestReleaseDate": unknown_date("Earliest historical issue has not been established. MusicBrainz release appearances are candidates, not proof of first issue."),
            "earliestReleaseCandidates": [],
            "credits": credits, "works": [], "genres": [], "styles": [],
            "releases": release_rows,
            "identifiers": {"musicbrainz": mbid, "isrcs": isrcs},
            "sources": [{
                "source": SOURCE, "sourceId": mbid,
                "url": f"https://musicbrainz.org/recording/{mbid}",
                "note": POLICY
            }],
            "reviewStatus": "needs_review",
            "spotify": {"status": "not_checked", "note": "Spotify matching has not been performed for this recording."},
            "externalEvidence": {
                "musicbrainz": [{
                    "recording": data, "releaseListLimit": 25,
                    "releaseListMayBeIncomplete": True,
                    "placeClues": places,
                    "retrievedBy": "three-recording incremental addition pilot"
                }]
            }
        }
        candidate["recordings"].append(recording)
        added.append({"musicbrainzId": mbid, "archiveId": recording_id, "title": title,
                      "disambiguation": disambiguation, "durationMs": duration,
                      "releaseAppearances": len(release_rows), "performerAndArtistCredits": len(credits),
                      "dateClues": date_clues})
        for credit in credits:
            assertion = {
                "assertionId": hashlib.sha256(json.dumps([mbid, credit], sort_keys=True).encode()).hexdigest(),
                "entityType": "recording", "entityId": recording_id,
                "source": SOURCE, "sourceRecordId": mbid,
                "sourceUrl": f"https://musicbrainz.org/recording/{mbid}",
                "field": "credit", "value": credit,
                "status": "source_assertion_not_reviewed"
            }
            assertions.append(assertion)
    candidate["people"] = people
    before_ids = [r.get("id") for r in archive.get("recordings", [])]
    after_ids = [r.get("id") for r in candidate.get("recordings", [])]
    report = {
        "requestedRecordingIds": RECORDINGS, "added": added, "skipped": skipped,
        "recordingsBefore": len(before_ids), "recordingsAfter": len(after_ids),
        "addedCount": len(added), "allThreeAdded": len(added) == 3 and not skipped,
        "existingRecordingIdsAndOrderPreserved": after_ids[:len(before_ids)] == before_ids,
        "peopleAdded": len(people) - len(archive.get("people", [])),
        "assertionCount": len(assertions),
        "recordingDatesRemainUnverified": all(
            r["recordingDate"]["status"] == "unknown"
            for r in candidate["recordings"][-len(added):]
        ) if added else True,
        "earliestReleaseDatesRemainUnknown": all(
            r["earliestReleaseDate"]["status"] == "unknown"
            for r in candidate["recordings"][-len(added):]
        ) if added else True,
        "releaseAppearancesAreCandidates": True,
        "releaseListsMayBeIncomplete": True,
        "creditsAreSourceClaimsNotEditoriallyVerified": True,
        "archiveModified": False, "deployed": False
    }
    return candidate, assertions, report

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True)
    parser.add_argument("--out", default="build-output")
    args = parser.parse_args()
    archive = json.loads(Path(args.archive).read_text(encoding="utf-8"))
    session = requests.Session()
    session.headers.update({"User-Agent": "JazzRecordingArchive/0.1 (research; contact via GitHub repository)"})
    source_records = {}
    for i, mbid in enumerate(RECORDINGS):
        if i:
            time.sleep(1.1)
        source_records[mbid] = api_get(session, f"recording/{mbid}", {"inc": INC, "fmt": "json"})
    candidate, assertions, report = build_candidate(archive, source_records)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    (out / "three-recording-candidate.json").write_text(json.dumps(candidate, indent=2, ensure_ascii=False), encoding="utf-8")
    with (out / "three-recording-assertions.jsonl").open("w", encoding="utf-8") as f:
        for assertion in assertions:
            f.write(json.dumps(assertion, sort_keys=True, ensure_ascii=False) + "\n")
    (out / "three-recording-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
