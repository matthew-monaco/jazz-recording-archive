#!/usr/bin/env python3
"""Build a non-destructive incremental-update candidate for two exact-ID records."""
import argparse, gzip, hashlib, json
from pathlib import Path

TARGET_TITLES = {"Ko-Ko", "I Know You Know"}
SOURCE = "Jazz Search compact export"
SNAPSHOT = "d6db067cb5e3c47af7045ea62fffe8648aa658ff"

def load_gzip(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)

def person_names(indices, names):
    return [names[i] for i in indices if isinstance(i, int) and 0 <= i < len(names)]

def evidence_view(rec, names):
    performers = []
    for item in rec.get("p", []):
        if isinstance(item, list) and item and isinstance(item[0], int) and 0 <= item[0] < len(names):
            performers.append({"name": names[item[0]], "sourceRoleData": item[1:]})
    return {
        "musicbrainzRecordingId": rec.get("i"),
        "title": rec.get("t"),
        "album": rec.get("al"),
        "year": rec.get("y"),
        "yearBasis": rec.get("yk"),
        "artists": person_names(rec.get("a", []), names),
        "performers": performers,
        "composers": person_names(rec.get("c", []), names),
        "lyricists": person_names(rec.get("l", []), names),
        "isrcs": list(rec.get("x") or []),
    }

def assertion_id(mbid, field, value):
    raw = json.dumps([SOURCE, SNAPSHOT, mbid, field, value], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def make_assertions(evidence):
    assertions = []
    for field in ("title", "album", "year", "yearBasis", "artists", "performers", "composers", "lyricists", "isrcs"):
        value = evidence.get(field)
        if value is None or value == [] or value == "":
            continue
        assertions.append({
            "assertionId": assertion_id(evidence["musicbrainzRecordingId"], field, value),
            "entityType": "recording",
            "source": SOURCE,
            "sourceSnapshot": SNAPSHOT,
            "sourceRecordId": evidence["musicbrainzRecordingId"],
            "sourceUrl": "https://musicbrainz.org/recording/" + evidence["musicbrainzRecordingId"],
            "field": field,
            "value": value,
            "status": "source_assertion_not_reviewed",
        })
    return assertions

def build(archive, jazz):
    names = jazz.get("names", [])
    source_by_id = {r.get("i"): r for r in jazz.get("recs", []) if r.get("i")}
    candidate = json.loads(json.dumps(archive))
    original_ids = [r.get("id") for r in archive.get("recordings", [])]
    assertions, updated, missing = [], [], []
    for record in candidate.get("recordings", []):
        if record.get("title") not in TARGET_TITLES:
            continue
        mbid = (record.get("identifiers") or {}).get("musicbrainz")
        source_rec = source_by_id.get(mbid)
        if not mbid or not source_rec:
            missing.append(record.get("title"))
            continue
        evidence = evidence_view(source_rec, names)
        # Exact source ID is required. Do not select a title/artist candidate.
        if evidence["musicbrainzRecordingId"] != mbid:
            missing.append(record.get("title"))
            continue
        record.setdefault("externalEvidence", {})
        record["externalEvidence"].setdefault("jazzSearch", [])
        snapshot_entry = {"snapshot": SNAPSHOT, "source": SOURCE, "evidence": evidence}
        if snapshot_entry not in record["externalEvidence"]["jazzSearch"]:
            record["externalEvidence"]["jazzSearch"].append(snapshot_entry)
        record.setdefault("sources", [])
        source_entry = {
            "source": SOURCE,
            "sourceId": mbid,
            "url": "https://musicbrainz.org/recording/" + mbid,
            "snapshot": SNAPSHOT,
            "note": "Compact discovery/enrichment evidence only; not independent proof of historical session or first issue."
        }
        if source_entry not in record["sources"]:
            record["sources"].append(source_entry)
        assertions.extend(make_assertions(evidence))
        updated.append(record.get("title"))
    if [r.get("id") for r in candidate.get("recordings", [])] != original_ids:
        raise ValueError("Stable recording IDs/order changed")
    if len(candidate.get("recordings", [])) != len(archive.get("recordings", [])):
        raise ValueError("Recording count changed")
    return candidate, assertions, {"targetTitles": sorted(TARGET_TITLES), "updated": updated, "missingExactId": missing,
                                   "recordingsBefore": len(archive.get("recordings", [])),
                                   "recordingsAfter": len(candidate.get("recordings", [])),
                                   "stableIdsPreserved": True, "creditsOverwritten": False,
                                   "datesOverwritten": False, "releasesOverwritten": False,
                                   "onlyExactMusicBrainzIdsUsed": True}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", required=True)
    ap.add_argument("--jazz", required=True)
    ap.add_argument("--out", default="build-output")
    args = ap.parse_args()
    archive = json.loads(Path(args.archive).read_text(encoding="utf-8"))
    jazz = load_gzip(args.jazz)
    candidate, assertions, report = build(archive, jazz)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    (out / "incremental-candidate.json").write_text(json.dumps(candidate, indent=2, ensure_ascii=False), encoding="utf-8")
    with (out / "source-assertions.jsonl").open("w", encoding="utf-8") as f:
        for assertion in assertions:
            f.write(json.dumps(assertion, ensure_ascii=False, sort_keys=True) + "\n")
    report.update({"assertionCount": len(assertions), "archiveModified": False, "deployed": False})
    (out / "incremental-update-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
