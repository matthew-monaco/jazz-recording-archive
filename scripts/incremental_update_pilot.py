#!/usr/bin/env python3
"""Build a non-destructive incremental-update candidate for two exact-ID records.

Jazz Search's compact export is discovery/enrichment evidence, not historical
proof. In particular, its year may be a release-year fallback and its album
field is a selected release appearance, not proof of the first issue.
"""
import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path

TARGET_TITLES = {"Ko-Ko", "I Know You Know"}
SOURCE = "Jazz Search compact export"
SNAPSHOT = "d6db067cb5e3c47af7045ea62fffe8648aa658ff"
YEAR_HAS_RECORD_RELATION_CLUE = 0
YEAR_IS_RELEASE_FALLBACK = 1

def load_gzip(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)

def display_labels(indices, names):
    return [names[i] for i in indices if isinstance(i, int) and 0 <= i < len(names)]

def person_label(label):
    """Split display-only life-date suffix without asserting structured life dates."""
    match = re.match(r"^(.*?)\s+\(([^()]*(?:\d{4}|b\.).*?)\)$", label)
    if not match:
        return {"displayLabel": label, "displayName": label, "lifeDateLabel": None}
    return {"displayLabel": label, "displayName": match.group(1).strip(),
            "lifeDateLabel": match.group(2).strip()}

def evidence_view(rec, names):
    performer_credits = []
    for item in rec.get("p", []):
        if isinstance(item, list) and item and isinstance(item[0], int) and 0 <= item[0] < len(names):
            performer_credits.append({
                **person_label(names[item[0]]),
                "roleOrInstrument": item[1] if len(item) > 1 else None,
                "sourceFlag": item[2] if len(item) > 2 else None,
            })
    artists = [person_label(x) for x in display_labels(rec.get("a", []), names)]
    composers = [person_label(x) for x in display_labels(rec.get("c", []), names)]
    lyricists = [person_label(x) for x in display_labels(rec.get("l", []), names)]
    year = rec.get("y")
    basis = rec.get("yk")
    if year is None:
        year_semantics = "unknown"
    elif basis == YEAR_HAS_RECORD_RELATION_CLUE:
        year_semantics = "recording_related_year_clue"
    elif basis == YEAR_IS_RELEASE_FALLBACK:
        year_semantics = "release_year_fallback"
    else:
        year_semantics = "unclassified_year_do_not_display_as_recording_date"
    return {
        "musicbrainzRecordingId": rec.get("i"),
        "title": rec.get("t"),
        "candidateReleaseTitle": rec.get("al"),
        "yearValue": year,
        "yearBasisCode": basis,
        "yearSemantics": year_semantics,
        "artistLabels": artists,
        "performerCredits": performer_credits,
        "composerLabels": composers,
        "lyricistLabels": lyricists,
        "isrcs": list(rec.get("x") or []),
        "limitations": [
            "Compact export does not provide complete release appearances or original-issue proof.",
            "Person life-date suffixes are display labels only; they are not structured birth/death assertions.",
            "No duration is present in this compact export."
        ]
    }

def assertion_id(mbid, field, value):
    raw = json.dumps([SOURCE, SNAPSHOT, mbid, field, value], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def make_assertions(evidence, archive_entity_id=None):
    mbid = evidence["musicbrainzRecordingId"]
    assertions = []
    def add(field, value, meaning, status="source_assertion_not_reviewed"):
        if value is None or value == [] or value == "":
            return
        assertions.append({
            "assertionId": assertion_id(mbid, field, value),
            "entityType": "recording",
            "entityId": archive_entity_id,
            "source": SOURCE,
            "sourceSnapshot": SNAPSHOT,
            "sourceRecordId": mbid,
            "sourceUrl": "https://musicbrainz.org/recording/" + mbid,
            "field": field,
            "value": value,
            "meaning": meaning,
            "status": status,
        })
    add("sourceTitle", evidence.get("title"), "Recording title as represented in the source export.")
    add("candidateReleaseTitle", evidence.get("candidateReleaseTitle"),
        "A selected release appearance in the source export; not evidence of the original or earliest issue.")
    year = evidence.get("yearValue")
    semantics = evidence.get("yearSemantics")
    if year is not None and semantics == "recording_related_year_clue":
        add("recordingRelatedYearClue", year,
            "Year derived from a MusicBrainz relation whose type contains record; clue only, year precision, not a verified session date.")
    elif year is not None and semantics == "release_year_fallback":
        add("releaseYearFallback", year,
            "Release-year fallback only; must not be used or displayed as the recording/session date.")
    elif year is not None:
        add("unclassifiedSourceYear", {"value": year, "basisCode": evidence.get("yearBasisCode")},
            "Unclassified year; do not treat as recording date or original release date.")
    for field in ("artistLabels", "performerCredits", "composerLabels", "lyricistLabels", "isrcs"):
        add(field, evidence.get(field), "Source credit/identifier data; not independently reviewed.")
    return assertions

def accumulate_assertions(*ledgers):
    """Append assertions idempotently; retain different values as conflicts."""
    by_id = {}
    for ledger in ledgers:
        for assertion in ledger:
            aid = assertion.get("assertionId")
            if not aid:
                raise ValueError("Every assertion must have a deterministic assertionId")
            if aid in by_id and by_id[aid] != assertion:
                raise ValueError("Same assertionId has different payloads")
            by_id[aid] = assertion
    merged = list(by_id.values())
    groups = {}
    for assertion in merged:
        key = (assertion.get("entityType"), assertion.get("entityId"), assertion.get("field"))
        groups.setdefault(key, []).append(assertion)
    conflicts = []
    for key, items in groups.items():
        distinct = {json.dumps(item.get("value"), sort_keys=True, ensure_ascii=False) for item in items}
        if len(distinct) > 1:
            conflicts.append({
                "entityType": key[0], "entityId": key[1], "field": key[2],
                "assertionIds": [item["assertionId"] for item in items],
                "values": [item.get("value") for item in items],
                "status": "conflict_requires_review"
            })
    return merged, conflicts

def build(archive, jazz):
    names = jazz.get("names", [])
    source_by_id = {r.get("i"): r for r in jazz.get("recs", []) if r.get("i")}
    candidate = json.loads(json.dumps(archive))
    original_ids = [r.get("id") for r in archive.get("recordings", [])]
    assertions, updated, missing = [], [], []
    semantics_counts = {"recording_related_year_clue": 0, "release_year_fallback": 0, "unknown_or_unclassified": 0}
    for record in candidate.get("recordings", []):
        if record.get("title") not in TARGET_TITLES:
            continue
        mbid = (record.get("identifiers") or {}).get("musicbrainz")
        source_rec = source_by_id.get(mbid)
        if not mbid or not source_rec:
            missing.append(record.get("title"))
            continue
        evidence = evidence_view(source_rec, names)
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
            "note": "Compact discovery/enrichment evidence only; not independent proof of session date, first issue, or complete credits."
        }
        if source_entry not in record["sources"]:
            record["sources"].append(source_entry)
        assertions.extend(make_assertions(evidence, record.get("id")) )
        if evidence["yearSemantics"] in semantics_counts:
            semantics_counts[evidence["yearSemantics"]] += 1
        else:
            semantics_counts["unknown_or_unclassified"] += 1
        updated.append(record.get("title"))
    if [r.get("id") for r in candidate.get("recordings", [])] != original_ids:
        raise ValueError("Stable recording IDs/order changed")
    if len(candidate.get("recordings", [])) != len(archive.get("recordings", [])):
        raise ValueError("Recording count changed")
    report = {
        "targetTitles": sorted(TARGET_TITLES), "updated": updated, "missingExactId": missing,
        "recordingsBefore": len(archive.get("recordings", [])),
        "recordingsAfter": len(candidate.get("recordings", [])),
        "stableIdsPreserved": True, "creditsOverwritten": False,
        "datesOverwritten": False, "releasesOverwritten": False,
        "onlyExactMusicBrainzIdsUsed": True, "yearSemanticsCounts": semantics_counts,
        "releaseTitlesAreCandidatesOnly": True,
        "personLifeDatesAreDisplayLabelsOnly": True,
    }
    return candidate, assertions, report

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", required=True)
    ap.add_argument("--jazz", required=True)
    ap.add_argument("--out", default="build-output")
    args = ap.parse_args()
    archive = json.loads(Path(args.archive).read_text(encoding="utf-8"))
    jazz = load_gzip(args.jazz)
    candidate, assertions, report = build(archive, jazz)
    assertions, actual_conflicts = accumulate_assertions(assertions)
    # A clearly synthetic fixture proves that two source values are retained
    # and surfaced for review; it is never added to the candidate archive.
    fixture_a = {
        "assertionId": "fixture-source-a", "entityType": "recording",
        "entityId": "synthetic-recording-1", "source": "Synthetic source A",
        "field": "sessionDate", "value": "1959-05-22", "status": "source_assertion_not_reviewed"
    }
    fixture_b = {
        "assertionId": "fixture-source-b", "entityType": "recording",
        "entityId": "synthetic-recording-1", "source": "Synthetic source B",
        "field": "sessionDate", "value": "1959-05-23", "status": "source_assertion_not_reviewed"
    }
    fixture_assertions, fixture_conflicts = accumulate_assertions([fixture_a], [fixture_b])
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    (out / "incremental-candidate.json").write_text(json.dumps(candidate, indent=2, ensure_ascii=False), encoding="utf-8")
    with (out / "source-assertions.jsonl").open("w", encoding="utf-8") as f:
        for assertion in assertions:
            f.write(json.dumps(assertion, ensure_ascii=False, sort_keys=True) + "\n")
    report.update({
        "assertionCount": len(assertions),
        "actualConflictCount": len(actual_conflicts),
        "actualConflicts": actual_conflicts,
        "syntheticConflictTest": {
            "synthetic": True,
            "assertionsRetained": len(fixture_assertions),
            "conflictCount": len(fixture_conflicts),
            "conflicts": fixture_conflicts,
            "winnerSelected": False
        },
        "archiveModified": False,
        "deployed": False
    })
    (out / "conflict-handling-fixture.json").write_text(json.dumps({
        "synthetic": True,
        "assertions": fixture_assertions,
        "conflicts": fixture_conflicts,
        "winnerSelected": False
    }, indent=2), encoding="utf-8")
    (out / "incremental-update-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
