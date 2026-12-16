#!/usr/bin/env python3
"""Isolated append-only pilot for adding one previously absent recording candidate.

A candidate is added only when exact title + exact credited artist resolves to
one distinct MusicBrainz recording MBID in the pinned source snapshot. It is
created as needs_review with no inferred session date or original release.
"""
import argparse, gzip, json, re, uuid, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.incremental_update_pilot import SNAPSHOT, SOURCE, evidence_view, make_assertions

NAMESPACE = uuid.UUID("0a5ec1d2-bf4a-4a63-8db9-95c6b5b4a2d1")

def norm(value):
    value = re.sub(r"\s*\([^)]*\d{4}[^)]*\)\s*$", "", value or "")
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()

def unknown_date(note):
    return {"display": None, "start": None, "end": None, "precision": "unknown",
            "status": "unknown", "confidence": "unknown", "sourceIds": [], "note": note}

def build_new_recording(archive, jazz, title, artist):
    names = jazz.get("names", [])
    existing_mbids = {((r.get("identifiers") or {}).get("musicbrainz")) for r in archive.get("recordings", [])}
    candidates = []
    for rec in jazz.get("recs", []):
        if norm(rec.get("t")) != norm(title) or not rec.get("i") or rec.get("i") in existing_mbids:
            continue
        artist_names = [names[i] for i in rec.get("a", []) if isinstance(i, int) and 0 <= i < len(names)]
        if any(norm(name) == norm(artist) for name in artist_names):
            candidates.append(rec)
    by_id = {}
    for rec in candidates:
        by_id.setdefault(rec["i"], rec)
    if len(by_id) != 1:
        return json.loads(json.dumps(archive)), [], {
            "status": "unresolved_no_candidate" if not by_id else "unresolved_multiple_recording_ids",
            "requestedTitle": title, "requestedArtist": artist,
            "candidateMusicBrainzIds": sorted(by_id), "recordingsBefore": len(archive.get("recordings", [])),
            "recordingsAfter": len(archive.get("recordings", [])), "added": False,
            "reason": "No unique exact-title and exact-artist MusicBrainz recording ID; no candidate was added."
        }
    mbid, source_rec = next(iter(by_id.items()))
    evidence = evidence_view(source_rec, names)
    entity_id = str(uuid.uuid5(NAMESPACE, "musicbrainz-recording:" + mbid))
    record = {
        "id": entity_id,
        "title": source_rec.get("t") or title,
        "disambiguation": "",
        "recordingDate": unknown_date("No verified recording/session date supplied by this import."),
        "recordingDateCandidates": [],
        "earliestReleaseDate": unknown_date("Original/earliest historical issue not established."),
        "earliestReleaseCandidates": [],
        "credits": [],
        "works": [],
        "genres": [],
        "styles": [],
        "releases": [],
        "identifiers": {"musicbrainz": mbid},
        "sources": [{
            "source": SOURCE, "sourceId": mbid,
            "url": "https://musicbrainz.org/recording/" + mbid,
            "snapshot": SNAPSHOT,
            "note": "Candidate identity from exact title/artist crosswalk; source evidence only, not historically verified."
        }],
        "reviewStatus": "needs_review",
        "spotify": {"status": "not_checked", "note": "Not checked in this pilot."},
        "externalEvidence": {"jazzSearch": [{"snapshot": SNAPSHOT, "source": SOURCE, "evidence": evidence}]}
    }
    candidate = json.loads(json.dumps(archive))
    candidate.setdefault("recordings", []).append(record)
    assertions = make_assertions(evidence, entity_id)
    report = {
        "status": "candidate_added_needs_review",
        "requestedTitle": title, "requestedArtist": artist,
        "selectedMusicBrainzId": mbid, "candidateMusicBrainzIds": sorted(by_id),
        "newArchiveEntityId": entity_id, "reviewStatus": "needs_review",
        "recordingsBefore": len(archive.get("recordings", [])),
        "recordingsAfter": len(candidate.get("recordings", [])),
        "added": True, "existingRecordingIdsPreserved": [
            r.get("id") for r in archive.get("recordings", [])
        ] == [r.get("id") for r in candidate.get("recordings", [])[:-1]],
        "recordingDateLeftUnknown": record["recordingDate"]["status"] == "unknown",
        "earliestReleaseLeftUnknown": record["earliestReleaseDate"]["status"] == "unknown",
        "noReleaseAppearancesInvented": record["releases"] == [],
        "noCreditsPromotedWithoutReview": record["credits"] == [],
        "assertionCount": len(assertions),
        "sourceSnapshot": SNAPSHOT,
        "archiveModified": False, "deployed": False
    }
    return candidate, assertions, report

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", required=True); ap.add_argument("--jazz", required=True)
    ap.add_argument("--out", default="build-output")
    ap.add_argument("--title", default="Blue Train"); ap.add_argument("--artist", default="John Coltrane")
    args = ap.parse_args()
    archive = json.loads(Path(args.archive).read_text(encoding="utf-8"))
    with gzip.open(args.jazz, "rt", encoding="utf-8") as f: jazz = json.load(f)
    candidate, assertions, report = build_new_recording(archive, jazz, args.title, args.artist)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    (out / "new-recording-candidate.json").write_text(json.dumps(candidate, indent=2, ensure_ascii=False), encoding="utf-8")
    with (out / "new-recording-assertions.jsonl").open("w", encoding="utf-8") as f:
        for item in assertions: f.write(json.dumps(item, sort_keys=True, ensure_ascii=False) + "\n")
    (out / "new-recording-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__": main()
