"""Conservative recording-identity and fuzzy-duration utilities."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class DurationComparison:
    left_ms: int | None
    right_ms: int | None
    difference_ms: int | None
    band: str

def duration_ms(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(round(value))
    if isinstance(value, str):
        parts = value.strip().split(":")
        try:
            nums = [int(part) for part in parts]
        except ValueError:
            return None
        if len(nums) == 2 and nums[0] >= 0 and 0 <= nums[1] < 60:
            return (nums[0] * 60 + nums[1]) * 1000
        if len(nums) == 3 and nums[0] >= 0 and 0 <= nums[1] < 60 and 0 <= nums[2] < 60:
            return (nums[0] * 3600 + nums[1] * 60 + nums[2]) * 1000
    return None

def compare_duration(left: Any, right: Any) -> DurationComparison:
    a, b = duration_ms(left), duration_ms(right)
    if a is None or b is None:
        return DurationComparison(a, b, None, "unknown")
    delta = abs(a - b)
    band = "very_strong" if delta <= 2000 else "plausible" if delta <= 5000 else "weak" if delta <= 10000 else "different"
    return DurationComparison(a, b, delta, band)

def compare_recording_candidates(left: dict, right: dict) -> dict:
    li, ri = left.get("identifiers") or {}, right.get("identifiers") or {}
    lmb, rmb = li.get("musicbrainz"), ri.get("musicbrainz")
    shared_isrc = sorted(set(li.get("isrcs") or []) & set(ri.get("isrcs") or []))
    duration = compare_duration(left.get("durationMs"), right.get("durationMs"))
    ld = (left.get("recordingDate") or {}).get("display")
    rd = (right.get("recordingDate") or {}).get("display")
    conflicting_dates = bool(ld and rd and ld != rd)
    lt = " ".join((left.get("title") or "").casefold().split())
    rt = " ".join((right.get("title") or "").casefold().split())
    same_title = bool(lt and lt == rt)
    def people(row):
        return {c.get("personId") for c in row.get("credits") or []
                if c.get("personId") and c.get("role") in {"artist_credit", "performer"}}
    shared_people = sorted(people(left) & people(right))
    if lmb and lmb == rmb:
        verdict = "same_musicbrainz_recording"
    elif conflicting_dates:
        verdict = "likely_distinct"
    elif shared_isrc and same_title:
        verdict = "strong_duplicate_candidate"
    elif same_title and shared_people and duration.band == "very_strong":
        verdict = "strong_duplicate_candidate"
    elif same_title and (shared_people or duration.band in {"very_strong", "plausible"}):
        verdict = "review_candidate"
    else:
        verdict = "insufficient_evidence"
    return {
        "verdict": verdict, "sameTitle": same_title,
        "sharedIsrcs": shared_isrc, "sharedPerformerPersonIds": shared_people,
        "duration": {"leftMs": duration.left_ms, "rightMs": duration.right_ms,
                     "differenceMs": duration.difference_ms, "band": duration.band},
        "conflictingRecordingDates": conflicting_dates,
        "automaticMergeAllowed": False,
        "note": "Duration similarity supports review; it never proves recording identity by itself."
    }
