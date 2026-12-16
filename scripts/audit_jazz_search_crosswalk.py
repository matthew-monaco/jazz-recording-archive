#!/usr/bin/env python3
"""Offline crosswalk between the archive's existing recordings and jazz-search.

This is an audit only: it never edits archive.json or calls MusicBrainz/Spotify APIs.
"""
import argparse, csv, gzip, json, re, unicodedata
from collections import Counter
from pathlib import Path

def norm(value):
    s = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ")
    # Jazz Search display names append life dates (e.g. "Charlie Parker 1920-1955"
    # or "Art Blakey 19191990"). Strip those suffixes for person identity comparison.
    s = re.sub(r"\\b(?:b\\s*)?\\d{4}(?:\\s*[-–/]?\\s*\\d{4})?\\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\bthe\b", " ", s)
    return " ".join(s.split())

def read_gz(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)

def unique_names(indices, names):
    return {norm(names[i]) for i in indices if isinstance(i, int) and 0 <= i < len(names)}

def archive_people(record, people):
    out = set()
    for c in record.get("credits", []):
        role = (c.get("role") or "").lower()
        if role not in {"artist_credit", "performer", "instrument", "vocal", "recording"}:
            continue
        p = people.get(c.get("personId"), {})
        for n in [c.get("creditedAs"), p.get("name"), *(p.get("aliases") or [])]:
            if norm(n): out.add(norm(n))
    return out

def archive_isrcs(record):
    ids = record.get("identifiers") or {}
    vals = ids.get("isrcs") or ids.get("isrc") or record.get("isrcs") or []
    if isinstance(vals, str): vals = [vals]
    return {re.sub(r"[^A-Z0-9]", "", str(x).upper()) for x in vals if x}

def candidate_view(rec, names):
    artists = unique_names(rec.get("a", []), names)
    performers = {norm(names[p[0]]) for p in rec.get("p", [])
                  if isinstance(p, list) and p and isinstance(p[0], int) and p[0] < len(names)}
    composers = unique_names(rec.get("c", []), names)
    lyricists = unique_names(rec.get("l", []), names)
    return {
        "mbid": rec.get("i"), "title": rec.get("t") or "", "title_norm": norm(rec.get("t")),
        "album": rec.get("al") or "", "album_norm": norm(rec.get("al")),
        "year": rec.get("y"), "year_basis": rec.get("yk"),
        "isrcs": {re.sub(r"[^A-Z0-9]", "", str(x).upper()) for x in (rec.get("x") or [])},
        "artists": artists, "performers": performers, "people": artists | performers,
        "composers": composers, "lyricists": lyricists,
    }

def score_candidate(target, candidate):
    reasons, score = [], 0
    if target["mbid"] and target["mbid"] == candidate["mbid"]:
        return 1000, ["exact_musicbrainz_recording_id"]
    shared_isrc = target["isrcs"] & candidate["isrcs"]
    if shared_isrc:
        score += 100
        reasons.append("shared_isrc:" + ",".join(sorted(shared_isrc)))
    if target["title_norm"] and target["title_norm"] == candidate["title_norm"]:
        score += 45; reasons.append("exact_normalized_title")
    elif target["title_norm"] and (target["title_norm"] in candidate["title_norm"] or candidate["title_norm"] in target["title_norm"]):
        score += 20; reasons.append("partial_title")
    shared_people = target["people"] & candidate["people"]
    if shared_people:
        score += min(35, 15 + 5 * (len(shared_people)-1))
        reasons.append("personnel_overlap:" + ", ".join(sorted(shared_people)[:5]))
    shared_composers = target["composers"] & candidate["composers"]
    if shared_composers:
        score += 8; reasons.append("composer_overlap")
    if target["album_norm"] and target["album_norm"] == candidate["album_norm"]:
        score += 20; reasons.append("album_title_match")
    elif target["album_norm"] and candidate["album_norm"] and (
        target["album_norm"] in candidate["album_norm"] or candidate["album_norm"] in target["album_norm"]):
        score += 8; reasons.append("partial_album_match")
    if target["year"] and candidate["year"]:
        try:
            delta = abs(int(str(target["year"])[:4]) - int(str(candidate["year"])[:4]))
            if delta == 0: score += 8; reasons.append("same_year")
            elif delta <= 1: score += 4; reasons.append("year_within_one")
        except (ValueError, TypeError): pass
    if not target["title_norm"] or target["title_norm"] != candidate["title_norm"]:
        # Prevent a weak personnel/album coincidence from becoming a confident title match.
        score = min(score, 49)
    return score, reasons

def audit(archive, jazz, spotify):
    names, recs = jazz.get("names", []), jazz.get("recs", [])
    people = {p.get("id"): p for p in archive.get("people", [])}
    by_id = {r.get("i"): r for r in recs}
    views = [candidate_view(r, names) for r in recs]
    by_title = {}
    for c in views: by_title.setdefault(c["title_norm"], []).append(c)
    results = []
    spotify_map = (spotify or {}).get("m", {})
    for record in archive.get("recordings", []):
        ids = record.get("identifiers") or {}
        mbid = ids.get("musicbrainz")
        releases = record.get("releases") or []
        albums = {norm(x.get("title")) for x in releases if x.get("title")}
        if record.get("album"): albums.add(norm(record["album"]))
        target = {
            "mbid": mbid, "title": record.get("title") or "", "title_norm": norm(record.get("title")),
            "album_norm": next(iter(albums), "") if len(albums) == 1 else "",
            "albums": albums, "year": ((record.get("recordingDate") or {}).get("start") if (record.get("recordingDate") or {}).get("status") == "documented" else None),
            "isrcs": archive_isrcs(record), "people": archive_people(record, people),
            "composers": set(), "lyricists": set(),
        }
        for c in record.get("credits", []):
            role = (c.get("role") or "").lower()
            p = people.get(c.get("personId"), {})
            vals = [c.get("creditedAs"), p.get("name"), *(p.get("aliases") or [])]
            if role == "composer": target["composers"].update(norm(v) for v in vals if norm(v))
            if role == "lyricist": target["lyricists"].update(norm(v) for v in vals if norm(v))
        # Search the title bucket first; exact MBID can be present even if title differs.
        pool = list(by_title.get(target["title_norm"], []))
        exact = by_id.get(mbid)
        if exact and all(x["mbid"] != mbid for x in pool):
            pool.append(candidate_view(exact, names))
        scored = []
        for c in pool:
            c = dict(c)
            if target["albums"]:
                if c["album_norm"] in target["albums"]:
                    pass
                # score against each archive release title, not a guessed single album
                best = (0, [])
                for album in target["albums"]:
                    tcopy = dict(target, album_norm=album)
                    sc, why = score_candidate(tcopy, c)
                    if sc > best[0]: best = (sc, why)
                sc, why = best
            else:
                sc, why = score_candidate(target, c)
            if target["mbid"] == c["mbid"]:
                sc, why = 1000, ["exact_musicbrainz_recording_id"]
            scored.append({"musicbrainzId": c["mbid"], "title": c["title"], "album": c["album"],
                           "year": c["year"], "score": sc, "evidence": why,
                           "isrcs": sorted(c["isrcs"]), "artistNames": sorted(c["artists"]),
                           "performerNames": sorted(c["performers"])})
        scored.sort(key=lambda x: (-x["score"], x["musicbrainzId"] or ""))
        top = scored[:10]
        if top and top[0]["score"] >= 1000:
            classification = "exact_id"
        elif top and top[0]["score"] >= 85 and (len(top) == 1 or top[0]["score"] - top[1]["score"] >= 12):
            classification = "strong_candidate_review"
        elif top and top[0]["score"] >= 55:
            classification = "ambiguous_review"
        elif top:
            classification = "weak_candidate_review"
        else:
            classification = "no_title_candidate"
        saved_spotify = spotify_map.get(mbid) if mbid else None
        results.append({
            "archiveId": record.get("id"), "title": record.get("title"), "archiveMusicBrainzId": mbid,
            "classification": classification, "candidateCount": len(scored), "topCandidates": top,
            "archiveIsrcs": sorted(target["isrcs"]), "archiveDurationMs": record.get("durationMs"),
            "jazzSearchHasExactMusicBrainzId": bool(exact),
            "spotifySavedMapping": saved_spotify,
            "notes": ["Jazz Search compact export has no duration field; duration comparison is not possible in this crosswalk.",
                      "No candidate is auto-merged. Candidate scores are triage signals, not historical identity proof."]
        })
    return {
        "schemaVersion": 1,
        "auditType": "read_only_offline_crosswalk",
        "jazzSearchMeta": jazz.get("meta", {}),
        "archiveGeneratedAt": archive.get("generatedAt"),
        "counts": dict(Counter(x["classification"] for x in results)),
        "recordingCount": len(results),
        "jazzSearchRecordingCount": len(recs),
        "spotifyMappingEntries": len(spotify_map),
        "spotifyMappingMatched": sum(bool(v) for v in spotify_map.values()),
        "results": results,
        "safety": {"archiveModified": False, "automaticMerges": 0, "externalApiCalls": 0}
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", required=True)
    ap.add_argument("--jazz", required=True)
    ap.add_argument("--spotify", required=False)
    ap.add_argument("--out", default="build-output")
    args = ap.parse_args()
    archive = json.loads(Path(args.archive).read_text(encoding="utf-8"))
    jazz = read_gz(args.jazz)
    spotify = read_gz(args.spotify) if args.spotify and Path(args.spotify).exists() else {}
    report = audit(archive, jazz, spotify)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    (out / "crosswalk-report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    with (out / "crosswalk-summary.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["archive_title","classification","candidate_count","top_mbid","top_score","top_album","top_evidence"])
        for r in report["results"]:
            top = (r["topCandidates"] or [{}])[0]
            w.writerow([r["title"],r["classification"],r["candidateCount"],top.get("musicbrainzId"),top.get("score"),top.get("album"),"; ".join(top.get("evidence",[]))])
    (out / "incremental-update-design.json").write_text(json.dumps({
        "schemaVersion": 1,
        "policy": "additive_non_destructive",
        "existingArchiveIsSourceOfTruth": True,
        "preserveStableRecordingIds": True,
        "preserveExistingSourceAssertions": True,
        "appendNewAssertionsInsteadOfOverwritingConflicts": True,
        "externalIdsAreAliasesNotPrimaryKeys": True,
        "proposedTables": ["recordings","compositions","sessions","performances","release_appearances","people","credits","identifiers","source_assertions","assertion_links","review_decisions"],
        "idempotency": "unique source + source_record_id + field + normalized assertion value; re-imports update retrieval metadata, not duplicate assertions",
        "mergeRule": "Only link records on explicit reviewed decisions or exact stable source identity; duration/title similarity creates review candidates only.",
        "exportStrategy": "Continue generating the current archive.json site format from the normalized store; schema changes remain additive and versioned."
    }, indent=2), encoding="utf-8")
    print(json.dumps({"counts":report["counts"],"recordings":report["recordingCount"],
                      "jazzSearchRecordings":report["jazzSearchRecordingCount"],
                      "spotifyMappingEntries":report["spotifyMappingEntries"],
                      "output":str(out)}, indent=2))

if __name__ == "__main__": main()
