#!/usr/bin/env python3
"""One-recording historical identity probe. Reads one anchor; never writes site data."""
from __future__ import annotations
import json, re, sys, time, unicodedata
from pathlib import Path
import requests

BASE = "https://musicbrainz.org/ws/2"
ANCHOR_PATH = Path("data/historical_recording_anchors.json")
OUT = Path("build-output/lonely-woman-identity-report.json")
UA = "JazzRecordingArchive/1.0 (https://github.com/matthew-monaco/jazz-recording-archive)"

def norm(value):
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(c for c in value if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()

def ms(value):
    parts = str(value).split(":")
    try:
        nums = [int(x) for x in parts]
    except ValueError:
        return None
    if len(nums) == 2 and 0 <= nums[1] < 60:
        return (nums[0] * 60 + nums[1]) * 1000
    return None

class MusicBrainz:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Accept": "application/json"})
        self.last = 0.0
        self.calls = 0

    def get(self, path, params=None):
        wait = 1.1 - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        for attempt, delay in enumerate((0, 3, 8), start=1):
            if delay:
                time.sleep(delay)
            response = self.session.get(f"{BASE}/{path}", params=params, timeout=25)
            self.last = time.monotonic()
            self.calls += 1
            if response.status_code == 200:
                return response.json()
            if response.status_code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise RuntimeError(f"MusicBrainz HTTP {response.status_code} after {attempt} bounded attempt(s): {response.text[:600]}")
        raise RuntimeError("MusicBrainz remained unavailable after bounded retries.")

def artist_names(credits):
    return [norm((x.get("artist") or {}).get("name") or x.get("name")) for x in credits or []]

def main():
    payload = json.loads(ANCHOR_PATH.read_text(encoding="utf-8"))
    anchor = next(x for x in payload["anchors"] if x["anchorId"] == "ornette-coleman-lonely-woman-1959-studio")
    identity = anchor["recordingIdentity"]
    expected_title = norm(anchor["recordingTitle"])
    expected_artist = norm(anchor["creditedArtist"])
    expected_album = norm(identity["originalRelease"]["title"])
    expected_durations = [x["milliseconds"] for x in anchor["durationObservations"]]
    mb = MusicBrainz()
    query = 'recording:"Lonely Woman" AND artist:"Ornette Coleman"'
    search = mb.get("recording/", {"query": query, "limit": 25, "fmt": "json"})
    ranked = []
    for item in search.get("recordings", []):
        title_ok = norm(item.get("title")) == expected_title
        names = artist_names(item.get("artist-credit"))
        artist_ok = expected_artist in names
        if not (title_ok and artist_ok):
            continue
        duration = item.get("length")
        nearest = min((abs(duration - d) for d in expected_durations), default=None) if duration else None
        ranked.append({
            "id": item.get("id"), "title": item.get("title"), "durationMs": duration,
            "nearestAnchorDurationDifferenceMs": nearest,
            "durationCompatible": nearest is not None and nearest <= 5000,
            "firstReleaseDateCandidate": item.get("first-release-date"),
            "artistCredits": names,
        })
    ranked.sort(key=lambda x: (not x["durationCompatible"], x["nearestAnchorDurationDifferenceMs"] if x["nearestAnchorDurationDifferenceMs"] is not None else 10**12, x["id"] or ""))
    details = []
    for candidate in ranked[:5]:
        record = mb.get(f'recording/{candidate["id"]}', {
            "inc": "artists+artist-credits+isrcs+releases+work-rels+artist-rels+recording-level-rels+place-rels",
            "fmt": "json",
        })
        releases = []
        for release in record.get("releases") or []:
            rg = release.get("release-group") or {}
            releases.append({
                "title": release.get("title"),
                "date": release.get("date"),
                "country": release.get("country"),
                "releaseGroupFirstReleaseDateCandidate": rg.get("first-release-date"),
                "releaseId": release.get("id"),
            })
        album_appearance = any(norm(x["title"]) == expected_album for x in releases)
        candidate["albumAppearanceFound"] = album_appearance
        candidate["matchingReleaseAppearances"] = [x for x in releases if norm(x["title"]) == expected_album]
        candidate["allReleaseAppearances"] = releases
        candidate["isrcs"] = record.get("isrcs") or []
        candidate["recordingRelations"] = [
            {"type": r.get("type"), "targetType": r.get("target-type"),
             "target": (r.get("artist") or {}).get("name") or (r.get("place") or {}).get("name") or (r.get("work") or {}).get("title"),
             "attributes": r.get("attributes") or []}
            for r in record.get("relations") or []
        ]
        candidate["candidateAssessment"] = (
            "historical_anchor_compatible_candidate"
            if candidate["durationCompatible"] and album_appearance
            else "candidate_needs_historical_review"
        )
        details.append(candidate)
    compatible = [x for x in details if x["candidateAssessment"] == "historical_anchor_compatible_candidate"]
    report = {
        "anchorId": anchor["anchorId"],
        "expectedIdentity": {
            "recording": anchor["recordingTitle"], "artist": anchor["creditedArtist"],
            "sessionDate": identity["sessionDate"]["value"],
            "originalRelease": identity["originalRelease"],
            "durationObservations": anchor["durationObservations"],
            "personnel": identity["personnel"],
        },
        "searchCandidateCount": len(search.get("recordings", [])),
        "exactTitleArtistCandidateCount": len(ranked),
        "detailsFetched": len(details),
        "compatibleCandidateCount": len(compatible),
        "outcome": "one_compatible_candidate" if len(compatible) == 1 else "multiple_compatible_candidates_review" if len(compatible) > 1 else "no_compatible_candidate",
        "automaticMergeAllowed": False,
        "importantCaveat": "An album appearance and a compatible runtime do not by themselves prove the earliest historical issue or session identity. The source-backed anchor remains authoritative; MusicBrainz dates are candidate assertions.",
        "musicbrainzRequests": mb.calls,
        "candidates": details,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("searchCandidateCount", "exactTitleArtistCandidateCount", "detailsFetched", "compatibleCandidateCount", "outcome", "musicbrainzRequests")}, indent=2))
    print(f"Report: {OUT}")
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        try:
            payload = json.loads(ANCHOR_PATH.read_text(encoding="utf-8"))
            anchor = next(x for x in payload["anchors"] if x["anchorId"] == "ornette-coleman-lonely-woman-1959-studio")
            expected = {"anchorId": anchor["anchorId"], "recording": anchor["recordingTitle"], "artist": anchor["creditedArtist"]}
        except Exception:
            expected = {"anchorId": "ornette-coleman-lonely-woman-1959-studio"}
        OUT.write_text(json.dumps({
            "status": "upstream_unavailable",
            "expectedIdentity": expected,
            "error": str(exc),
            "candidateAssessment": "not_run",
            "automaticMergeAllowed": False,
            "note": "The upstream MusicBrainz service did not return usable data. This is not a no-match result.",
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"UPSTREAM UNAVAILABLE: {exc}", file=sys.stderr)
        print(f"Diagnostic report saved: {OUT}")
        raise SystemExit(0)
