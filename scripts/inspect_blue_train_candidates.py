#!/usr/bin/env python3
"""Inspect every exact Blue Train / John Coltrane candidate without choosing or merging."""
import argparse, json, time
from pathlib import Path
import requests

CANDIDATES = [
    "1f1fd94d-35f2-4ca4-8b29-01100caa2a19",
    "5fd651f1-db8a-4df2-af8e-df19ad378dd0",
    "b71ad0d1-b475-4f7c-be5e-c7b4e58a6591",
]
BASE = "https://musicbrainz.org/ws/2"
INC = "artist-credits+isrcs+releases+work-rels+artist-rels+place-rels+event-rels+area-rels"

def names_from_credit(credits):
    names = []
    for item in credits or []:
        # MusicBrainz artist-credit arrays may interleave artist objects and joinphrase strings.
        if not isinstance(item, dict):
            continue
        artist = item.get("artist") if isinstance(item.get("artist"), dict) else {}
        name = (item.get("name") or artist.get("name") or "").strip()
        if name:
            names.append(name)
    return names

def normalise_isrcs(values):
    result = set()
    for item in values or []:
        value = item.get("id") if isinstance(item, dict) else item if isinstance(item, str) else None
        if value:
            result.add(value)
    return sorted(result)

def simplify(data):
    relations = data.get("relations") or []
    people, places, works, dates = [], [], [], set()
    for rel in relations:
        if not isinstance(rel, dict):
            continue
        typ = rel.get("type", "")
        target = rel.get("artist") or rel.get("place") or rel.get("work") or rel.get("event") or {}
        if not isinstance(target, dict):
            target = {}
        name = target.get("name") or target.get("title")
        if name:
            row = {"type": typ, "name": name, "attributes": rel.get("attributes", [])}
            if rel.get("artist"): people.append(row)
            elif rel.get("work"): works.append(row)
            else: places.append(row)
        for key in ("begin", "end"):
            if rel.get(key): dates.add(rel[key])
        for attr in rel.get("attributes") or []:
            if isinstance(attr, str) and len(attr) >= 4 and attr[:4].isdigit():
                dates.add(attr[:10])
    releases = []
    for rel in data.get("releases") or []:
        if not isinstance(rel, dict):
            continue
        releases.append({
            "id": rel.get("id"), "title": rel.get("title"),
            "date": rel.get("date"), "country": rel.get("country"),
            "status": rel.get("status"),
            "labelInfo": [{"label": ((x.get("label") or {}).get("name") if isinstance(x.get("label"), dict) else None), "catalogNumber": x.get("catalog-number")} for x in rel.get("label-info") or [] if isinstance(x, dict)],
            "releaseGroupId": (rel.get("release-group") or {}).get("id"),
            "media": [{
                "format": medium.get("format"),
                "tracks": [{
                    "position": track.get("position"),
                    "title": track.get("title"),
                    "length": track.get("length"),
                } for track in medium.get("tracks") or []]
            } for medium in rel.get("media") or []]
        })
    return {
        "id": data.get("id"), "title": data.get("title"),
        "disambiguation": data.get("disambiguation"),
        "lengthMs": data.get("length"),
        "artistCredits": names_from_credit(data.get("artist-credit")),
        "isrcs": normalise_isrcs(data.get("isrcs")),
        "releases": releases,
        "performerAndArtistRelations": people,
        "workRelations": works,
        "placeAndEventRelations": places,
        "relationDateClues": sorted(dates),
    }

def duration_relation(a, b):
    x, y = a.get("lengthMs"), b.get("lengthMs")
    if x is None or y is None:
        return {"differenceMs": None, "band": "unknown"}
    diff = abs(x-y)
    band = "very_strong" if diff <= 2000 else "plausible" if diff <= 5000 else "weak" if diff <= 10000 else "different"
    return {"differenceMs": diff, "band": band}

def compare(a, b):
    dur = duration_relation(a, b)
    same_isrc = sorted(set(a.get("isrcs", [])) & set(b.get("isrcs", [])))
    aa, bb = set(a.get("artistCredits", [])), set(b.get("artistCredits", []))
    shared_people = sorted(aa & bb)
    date_a, date_b = set(a.get("relationDateClues", [])), set(b.get("relationDateClues", []))
    shared_releases = sorted({r.get("id") for r in a.get("releases", []) if r.get("id")} &
                             {r.get("id") for r in b.get("releases", []) if r.get("id")})
    # Deliberately do not infer identity or merge from matching MBID-independent metadata.
    return {
        "left": a.get("id"), "right": b.get("id"),
        "duration": dur, "sharedIsrcs": same_isrc,
        "sharedArtistCredits": shared_people,
        "sharedReleaseIds": shared_releases,
        "sharedDateClues": sorted(date_a & date_b),
        "differentDocumentedDateClues": sorted(date_a ^ date_b),
        "assessment": (
            "possible_same_audio_or_performance_review" if same_isrc or
            (dur["band"] == "very_strong" and shared_people) else
            "evidence_of_distinct_recording_candidates_review" if dur["band"] == "different" or
            (date_a and date_b and not date_a.intersection(date_b)) else
            "insufficient_evidence_review"
        ),
        "automaticMergeAllowed": False
    }

def fetch_one(session, mbid):
    url = f"{BASE}/recording/{mbid}"
    last = None
    for attempt, delay in enumerate((0, 3, 8), start=1):
        if delay: time.sleep(delay)
        response = session.get(url, params={"inc": INC, "fmt": "json"}, timeout=30)
        if response.status_code == 200:
            return response.json()
        last = f"HTTP {response.status_code}: {response.text[:500]}"
        if response.status_code not in (429, 500, 502, 503, 504):
            break
    raise RuntimeError(f"{mbid}: {last}")

def inspect(ids=CANDIDATES, sleep_seconds=1.1):
    session = requests.Session()
    session.headers.update({"User-Agent": "JazzRecordingArchive/0.1 (research; contact via GitHub repository)"})
    records, errors = [], []
    for i, mbid in enumerate(ids):
        if i: time.sleep(sleep_seconds)
        try:
            records.append(simplify(fetch_one(session, mbid)))
        except Exception as exc:
            errors.append({"id": mbid, "error": str(exc)})
    pairs = [compare(records[i], records[j]) for i in range(len(records)) for j in range(i+1, len(records))]
    return {
        "requestedTitle": "Blue Train", "requestedArtist": "John Coltrane",
        "candidateIds": list(ids), "candidateIdSource": "Jazz Search compact export at commit d6db067cb5e3c47af7045ea62fffe8648aa658ff", "recordsInspected": len(records),
        "records": records, "pairComparisons": pairs, "errors": errors,
        "conclusion": "not_assessed" if errors else "candidate_evidence_collected_review_required",
        "automaticMergeAllowed": False,
        "policy": "Each distinct historical performance or take should become its own archive recording. Different MBIDs are candidates, not proof by themselves; same-title matches are never collapsed solely by title/artist. Release appearances are not separate recordings. No automatic merge or production write is performed."
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="build-output")
    args = ap.parse_args()
    result = inspect()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    (out/"blue-train-candidate-inspection.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("recordsInspected","candidateIds","pairComparisons","errors","conclusion")}, indent=2))
    # Upstream errors remain explicit in the artifact; they are not treated as no-match results.

if __name__ == "__main__": main()
