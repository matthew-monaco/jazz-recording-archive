#!/usr/bin/env python3
"""Jazz-search-style targeted recording builder.

For the existing 20-track pilot this follows jazz-search's collection/enrichment
pattern: identify artists/recordings in MusicBrainz, look up each recording with
recording-level and work-level relationships, enumerate release appearances,
and batch-fetch artist life dates. It deliberately does not use the canonical
recording dump as the metadata source.

The output keeps the archive's existing schema and provenance model. Spotify
matching is a separate stage; this builder never fabricates a Spotify result.
"""
from __future__ import annotations

import json
import re
import sys
import time
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

MB = "https://musicbrainz.org/ws/2"
UA = "JazzRecordingArchive/1.0 ( https://github.com/matthew-monaco/jazz-recording-archive )"
ARCHIVE_PATH = Path("src/data/archive.json")
REQUEST_GAP = 1.12
PERSON_NAMESPACE = uuid.UUID("e2dce5b1-c02c-47b6-9d4c-82dbf88f88c1")
PERF_TYPES = {"instrument", "vocal", "performer", "conductor", "performing orchestra"}
DEFAULT_ROLE = {"instrument": "instrument", "vocal": "vocals", "performer": "performer",
                "conductor": "conductor", "performing orchestra": "orchestra"}
MODIFIER_ATTRS = {"additional", "guest", "solo", "assistant", "associate", "co", "minor",
                  "executive", "task", "other"}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def norm(value: str | None) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(c for c in value if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def year_of(value: str | None) -> int | None:
    match = re.match(r"\s*(\d{4})", value or "")
    if not match:
        return None
    year = int(match.group(1))
    return year if 1850 <= year <= datetime.now(timezone.utc).year + 1 else None


def date_obj(value: str | None, *, status="documented", confidence="medium", source_ids=None, note=None):
    if not value:
        return {"display": None, "start": None, "end": None, "precision": "unknown",
                "status": "unknown", "confidence": "unknown", "sourceIds": [], "note": note}
    match = re.match(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", value)
    if not match:
        return {"display": value, "start": value, "end": value, "precision": "unknown",
                "status": status, "confidence": confidence, "sourceIds": source_ids or [], "note": note}
    y, month, day = match.groups()
    precision = "day" if day else "month" if month else "year"
    display = value[:10]
    return {"display": display, "start": display, "end": display, "precision": precision,
            "status": status, "confidence": confidence, "sourceIds": source_ids or [], "note": note}


class MusicBrainz:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Accept": "application/json"})
        self.last = 0.0
        self.calls = 0

    def get(self, path: str, params: dict[str, Any] | None = None):
        url = path if path.startswith("http") else f"{MB}/{path.lstrip('/')}"
        for attempt in range(7):
            wait = REQUEST_GAP - (time.monotonic() - self.last)
            if wait > 0:
                time.sleep(wait)
            try:
                response = self.session.get(url, params=params, timeout=90)
                self.last = time.monotonic()
                self.calls += 1
            except requests.RequestException:
                if attempt == 6:
                    raise
                time.sleep(min(60, 3 * (attempt + 1)))
                continue
            if response.status_code == 200:
                return response.json()
            if response.status_code == 404:
                return None
            if response.status_code in (429, 500, 502, 503, 504):
                retry = response.headers.get("Retry-After")
                try:
                    delay = max(2, float(retry)) if retry else min(90, 5 * (2 ** attempt))
                except ValueError:
                    delay = min(90, 5 * (2 ** attempt))
                print(f"MusicBrainz HTTP {response.status_code}; waiting {delay:g}s", flush=True)
                time.sleep(delay)
                continue
            raise RuntimeError(f"MusicBrainz HTTP {response.status_code}: {response.text[:500]}")
        raise RuntimeError(f"MusicBrainz request failed after retries: {url}")


def person_id(mbid: str) -> str:
    return str(uuid.uuid5(PERSON_NAMESPACE, mbid))


def artist_from_credit(credit: list[dict[str, Any]]) -> list[dict[str, str]]:
    result = []
    for item in credit or []:
        artist = item.get("artist") or {}
        if artist.get("id"):
            result.append({"mbid": artist["id"], "name": artist.get("name") or item.get("name") or "Unknown"})
    return result


def candidate_score(item: dict[str, Any], title: str, artist: str) -> tuple[int, list[str]]:
    reasons = []
    exact_title = norm(item.get("title")) == norm(title)
    if exact_title:
        score = 60
        reasons.append("exact title")
    elif norm(title) in norm(item.get("title")) or norm(item.get("title")) in norm(title):
        score = 25
        reasons.append("partial title")
    else:
        return -1, []
    credits = artist_from_credit(item.get("artist-credit") or [])
    names = [norm(x["name"]) for x in credits]
    requested = norm(artist).removeprefix("the ")
    if any(n == requested or n.removeprefix("the ") == requested for n in names):
        score += 40
        reasons.append("exact artist credit")
    elif any(requested in n or n in requested for n in names):
        score += 20
        reasons.append("partial artist credit")
    else:
        return -1, []
    if item.get("score") is not None:
        score += min(5, int(item.get("score", 0)) // 20)
    return score, reasons


def choose_recording(mb: MusicBrainz, title: str, artist: str, old_mbid: str | None):
    safe_title = title.replace('"', r'\"')
    safe_artist = artist.replace('"', r'\"')
    query = f'recording:"{safe_title}" AND artist:"{safe_artist}"'
    result = mb.get("recording", {"query": query, "limit": 25, "fmt": "json"})
    items = (result or {}).get("recordings") or []
    ranked = []
    for item in items:
        score, reasons = candidate_score(item, title, artist)
        if score >= 0:
            # Retain prior identity only as a transparent tie-breaker, not as the source.
            if old_mbid and item.get("id") == old_mbid:
                score += 1
                reasons.append("same ID as previous pilot")
            ranked.append((score, item, reasons))
    if not ranked:
        # A broader query mirrors jazz-search's fallback to artist/title matching.
        query = f'{safe_title} {safe_artist}'
        result = mb.get("recording", {"query": query, "limit": 25, "fmt": "json"})
        for item in (result or {}).get("recordings") or []:
            score, reasons = candidate_score(item, title, artist)
            if score >= 0:
                ranked.append((score, item, reasons))
    if not ranked:
        raise RuntimeError(f"No credible MusicBrainz recording result for {title} — {artist}")
    ranked.sort(key=lambda x: (-x[0], x[1].get("id", "")))
    top_score, top, reasons = ranked[0]
    near = [x for x in ranked if top_score - x[0] <= 5]
    return top, {
        "score": top_score,
        "candidateCount": len(ranked),
        "ambiguous": len({x[1].get("id") for x in near}) > 1,
        "candidates": [{"id": x[1].get("id"), "title": x[1].get("title"),
                        "score": x[0], "reasons": x[2]} for x in ranked[:5]],
        "reasons": reasons,
    }


def unique_append(items: list, value):
    if value and value not in items:
        items.append(value)


def extract_recording(mb: MusicBrainz, summary: dict[str, Any]):
    mbid = summary["id"]
    inc = ("artists+artist-credits+isrcs+releases+work-rels+artist-rels+place-rels"
           "+recording-level-rels+work-level-rels")
    rec = mb.get(f"recording/{mbid}", {"inc": inc, "fmt": "json"})
    if not rec:
        raise RuntimeError(f"MusicBrainz recording lookup returned no result: {mbid}")

    people: dict[str, dict[str, Any]] = {}
    credits: list[dict[str, Any]] = []
    works: list[dict[str, Any]] = []
    source_ids = [mbid]

    def register(artist: dict[str, Any] | None):
        if not artist or not artist.get("id"):
            return None
        aid = artist["id"]
        people.setdefault(aid, {
            "id": person_id(aid), "name": artist.get("name") or "Unknown", "aliases": [],
            "disambiguation": artist.get("disambiguation") or None,
            "identifiers": {"musicbrainz": aid},
        })
        return aid

    lead = artist_from_credit(rec.get("artist-credit") or summary.get("artist-credit") or [])
    for item in lead:
        aid = item["mbid"]
        register({"id": aid, "name": item["name"]})
        credits.append({"personId": person_id(aid), "role": "artist_credit", "instruments": [],
                        "creditedAs": item["name"], "status": "source_credit",
                        "source": "MusicBrainz artist credit"})

    composer_ids, lyricist_ids = [], []
    recording_dates = []
    for relation in rec.get("relations") or []:
        typ = (relation.get("type") or "").lower()
        target_type = relation.get("target-type")
        if target_type == "artist" and typ in PERF_TYPES and relation.get("artist"):
            artist = relation["artist"]
            aid = register(artist)
            attrs = [str(x).lower() for x in (relation.get("attributes") or [])
                     if str(x).lower() not in MODIFIER_ATTRS]
            role_names = attrs if attrs and typ in ("instrument", "performer", "vocal") else [DEFAULT_ROLE.get(typ, typ)]
            for role in role_names:
                entry = {"personId": person_id(aid), "role": role, "instruments": [],
                         "creditedAs": artist.get("name") or None, "status": "source_credit",
                         "source": "MusicBrainz recording relationship"}
                if not any(c["personId"] == entry["personId"] and c["role"] == role for c in credits):
                    credits.append(entry)
        elif target_type == "work" and typ == "performance" and relation.get("work"):
            work = relation["work"]
            wid = work.get("id")
            if not wid:
                continue
            work_composers, work_lyricists = [], []
            for wr in work.get("relations") or []:
                if wr.get("target-type") != "artist" or not wr.get("artist"):
                    continue
                wt = (wr.get("type") or "").lower()
                aid = register(wr["artist"])
                if wt in ("composer", "writer"):
                    unique_append(work_composers, person_id(aid))
                    unique_append(composer_ids, person_id(aid))
                elif wt == "lyricist":
                    unique_append(work_lyricists, person_id(aid))
                    unique_append(lyricist_ids, person_id(aid))
            for aid in work_composers:
                credits.append({"personId": aid, "role": "composer", "instruments": [],
                                "status": "source_credit", "source": "MusicBrainz work relationship",
                                "workTitle": work.get("title") or ""})
            for aid in work_lyricists:
                credits.append({"personId": aid, "role": "lyricist", "instruments": [],
                                "status": "source_credit", "source": "MusicBrainz work relationship",
                                "workTitle": work.get("title") or ""})
            works.append({"id": wid, "title": work.get("title") or "",
                          "composerIds": work_composers, "lyricistIds": work_lyricists,
                          "firstReleaseDate": work.get("first-release-date") or None,
                          "compositionDate": date_obj(None, note="MusicBrainz does not provide a verified composition date here.")})

        elif target_type in ("place", "event", "area") and "record" in typ:
            date_value = relation.get("begin") or relation.get("end")
            if date_value:
                recording_dates.append(date_value)

    # Work-level relationships are not always embedded in the recording response.
    # Fetch each linked work once if its composer/lyricist links were not returned.
    for work in list(works):
        if work.get("composerIds") or work.get("lyricistIds"):
            continue
        detail = mb.get(f"work/{work['id']}", {"inc": "artist-rels", "fmt": "json"})
        for rel in (detail or {}).get("relations") or []:
            if rel.get("target-type") != "artist" or not rel.get("artist"):
                continue
            artist = rel["artist"]
            aid = register(artist)
            typ = (rel.get("type") or "").lower()
            role = "composer" if typ in ("composer", "writer") else "lyricist" if typ == "lyricist" else None
            if role:
                ids = work["composerIds"] if role == "composer" else work["lyricistIds"]
                unique_append(ids, person_id(aid))
                unique_append(composer_ids if role == "composer" else lyricist_ids, person_id(aid))
                credits.append({"personId": person_id(aid), "role": role, "instruments": [],
                                "status": "source_credit", "source": "MusicBrainz work relationship",
                                "workTitle": work["title"]})

    # Browse every release appearance for the recording, following jazz-search's
    # practice of retaining alternate album appearances rather than one canonical album.
    releases = []
    offset = 0
    for _ in range(20):
        page = mb.get("release", {"recording": mbid, "limit": 100, "offset": offset, "fmt": "json"})
        batch = (page or {}).get("releases") or []
        if not batch:
            break
        for release in batch:
            releases.append({
                "releaseId": release.get("id", ""),
                "title": release.get("title") or "",
                "date": release.get("date") or None,
                "datePrecision": "day" if re.match(r"^\d{4}-\d{2}-\d{2}$", release.get("date") or "") else
                                 "month" if re.match(r"^\d{4}-\d{2}$", release.get("date") or "") else
                                 "year" if year_of(release.get("date")) else "unknown",
                "releaseGroupId": (release.get("release-group") or {}).get("id"),
                "releaseGroupFirstReleaseDate": (release.get("release-group") or {}).get("first-release-date"),
                "country": release.get("country"),
                "status": release.get("status"),
            })
        offset += len(batch)
        total = page.get("release-count", 0)
        if offset >= total:
            break
    releases.sort(key=lambda r: (r.get("date") or "9999", r.get("title") or ""))

    # Include any releases linked directly from the recording lookup if browse did not return them.
    known = {r["releaseId"] for r in releases}
    for release in rec.get("releases") or []:
        if release.get("id") in known:
            continue
        releases.append({"releaseId": release.get("id", ""), "title": release.get("title") or "",
                         "date": release.get("date") or None,
                         "datePrecision": "year" if year_of(release.get("date")) else "unknown",
                         "releaseGroupId": (release.get("release-group") or {}).get("id"),
                         "releaseGroupFirstReleaseDate": (release.get("release-group") or {}).get("first-release-date"),
                         "country": release.get("country"), "status": release.get("status")})
    releases.sort(key=lambda r: (r.get("date") or "9999", r.get("title") or ""))

    for release in releases:
        unique_append(source_ids, release.get("releaseId"))

    session_date = min(recording_dates) if recording_dates else None
    if session_date:
        recording_date = date_obj(session_date, status="documented", confidence="high",
                                  source_ids=[mbid], note="MusicBrainz recording relationship date; verify underlying session documentation.")
    else:
        first_dated = next((r.get("date") for r in releases if year_of(r.get("date"))), None)
        first_dated = first_dated or rec.get("first-release-date")
        recording_date = date_obj(first_dated, status="estimated", confidence="low",
                                  source_ids=[r["releaseId"] for r in releases if r.get("date") == first_dated],
                                  note="Estimated from the earliest dated MusicBrainz release appearance; not a verified recording/session date.")

    earliest = next((r.get("date") for r in releases if year_of(r.get("date"))), None)
    if earliest:
        earliest_release = date_obj(earliest, status="estimated", confidence="medium",
                                    source_ids=[r["releaseId"] for r in releases if r.get("date") == earliest],
                                    note="Earliest dated MusicBrainz release appearance found by browsing this recording's releases; not proof of the first historical issue.")
    else:
        earliest_release = date_obj(None, note="No dated release appearance was found in the MusicBrainz browse results.")

    isrcs = []
    for code in rec.get("isrcs") or summary.get("isrcs") or []:
        unique_append(isrcs, code)

    # Attach composer/lyricist roles to their people, preserving source and work.
    for role, ids in (("composer", composer_ids), ("lyricist", lyricist_ids)):
        for pid in ids:
            if not any(c["personId"] == pid and c["role"] == role for c in credits):
                credits.append({"personId": pid, "role": role, "instruments": [],
                                "status": "source_credit", "source": "MusicBrainz work relationship"})

    recording = {
        "id": mbid,
        "title": rec.get("title") or summary.get("title") or "",
        "disambiguation": rec.get("disambiguation") or "",
        "durationMs": rec.get("length") or summary.get("length"),
        "recordingDate": recording_date,
        "recordingDateCandidates": [],
        "earliestReleaseDate": earliest_release,
        "earliestReleaseCandidates": [],
        "credits": credits,
        "works": works,
        "genres": [g.get("name") for g in rec.get("genres") or [] if g.get("name")],
        "styles": [],
        "releases": releases,
        "identifiers": {"musicbrainz": mbid, "isrcs": isrcs},
        "sources": [
            {"source": "MusicBrainz JSON web service", "sourceId": mbid,
             "url": f"https://musicbrainz.org/recording/{mbid}",
             "note": "Recording lookup with artist credits, ISRCs, recording-level relationships and work-level relationships; collection logic adapted from jazz-search."},
        ],
        "reviewStatus": "needs_review",
        "spotify": {"status": "not_checked",
                    "note": "Spotify matching is a separate staged pass. No absence or match is inferred by this metadata build."},
        "_people": people,
    }
    for release in releases:
        recording["sources"].append({"source": "MusicBrainz release browse",
                                     "sourceId": release["releaseId"],
                                     "url": f"https://musicbrainz.org/release/{release['releaseId']}",
                                     "note": "Release appearance linked to this recording; release date is not treated as a verified session date."})
    return recording


def fetch_life_dates(mb: MusicBrainz, people: dict[str, dict[str, Any]]):
    ids = list(people)
    for start in range(0, len(ids), 40):
        chunk = ids[start:start + 40]
        query = "arid:(" + " OR ".join(chunk) + ")"
        result = mb.get("artist", {"query": query, "limit": 100, "fmt": "json"})
        by_id = {a.get("id"): a for a in (result or {}).get("artists") or []}
        for mbid in chunk:
            artist = by_id.get(mbid)
            if not artist:
                continue
            lifespan = artist.get("life-span") or {}
            birth = year_of(lifespan.get("begin"))
            death = year_of(lifespan.get("end"))
            people[mbid]["birthDate"] = str(birth) if birth else None
            people[mbid]["deathDate"] = str(death) if death else None
            people[mbid]["disambiguation"] = artist.get("disambiguation") or people[mbid].get("disambiguation")


def main():
    archive = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    old_recordings = archive.get("recordings") or []
    if len(old_recordings) != 20:
        raise RuntimeError(f"Safety check: expected the 20-recording pilot; found {len(old_recordings)}")
    targets = [
        ("Black Bottom Stomp", "Jelly Roll Morton"),
        ("West End Blues", "Louis Armstrong"),
        ("Ko-Ko", "Duke Ellington"),
        ("Ornithology", "Charlie Parker"),
        ("'Round Midnight", "Thelonious Monk"),
        ("Strange Fruit", "Billie Holiday"),
        ("Sing, Sing, Sing", "Benny Goodman"),
        ("A Night in Tunisia", "Dizzy Gillespie"),
        ("Lullaby of Birdland", "Sarah Vaughan"),
        ("Moanin'", "Art Blakey"),
        ("Take Five", "The Dave Brubeck Quartet"),
        ("So What", "Miles Davis"),
        ("Giant Steps", "John Coltrane"),
        ("Goodbye Pork Pie Hat", "Charles Mingus"),
        ("Lonely Woman", "Ornette Coleman"),
        ("Birdland", "Weather Report"),
        ("I Know You Know", "Esperanza Spalding"),
        ("Misty", "Erroll Garner"),
        ("St. Thomas", "Sonny Rollins"),
        ("How High the Moon", "Ella Fitzgerald"),
    ]
    old_by_title = {norm(r.get("title")): r for r in old_recordings}
    mb = MusicBrainz()
    built = []
    all_people: dict[str, dict[str, Any]] = {}
    report = {"startedAt": utcnow(), "method": "jazz-search-style MusicBrainz recording and release enrichment",
              "recordings": [], "errors": []}

    for index, (title, artist) in enumerate(targets, 1):
        print(f"[{index}/20] Discovering {title} — {artist}", flush=True)
        old = old_by_title.get(norm(title), {})
        old_mbid = (old.get("identifiers") or {}).get("musicbrainz")
        try:
            summary, selection = choose_recording(mb, title, artist, old_mbid)
            recording = extract_recording(mb, summary)
            recording["_people"].pop  # keep the dict intact until merged
            for mbid, person in recording.pop("_people").items():
                all_people[mbid] = person
            recording["canonicalLookup"] = {
                "source": "MusicBrainz recording search (jazz-search-style discovery)",
                "score": selection["score"],
                "candidateCount": selection["candidateCount"],
                "candidates": selection["candidates"],
            }
            if selection["ambiguous"]:
                recording["reviewStatus"] = "needs_review"
                recording["titleReviewFlags"] = ["Multiple close MusicBrainz recording candidates; review recording identity."]
            # Preserve the old Spotify state only as state; it is not asserted by this builder.
            recording["spotify"] = old.get("spotify") or {"status": "not_checked",
                "note": "Spotify matching is separate; no result inferred by metadata collection."}
            built.append(recording)
            report["recordings"].append({
                "title": title, "artist": artist, "musicbrainzId": recording["id"],
                "credits": len(recording["credits"]), "works": len(recording["works"]),
                "releaseAppearances": len(recording["releases"]), "isrcs": len(recording["identifiers"]["isrcs"]),
                "candidateCount": selection["candidateCount"], "ambiguous": selection["ambiguous"],
                "selectionReasons": selection["reasons"],
            })
            print(f"  selected {recording['id']}; {len(recording['credits'])} credits, "
                  f"{len(recording['releases'])} release appearances", flush=True)
        except Exception as exc:
            report["errors"].append({"title": title, "artist": artist, "error": str(exc)})
            print(f"  ERROR: {exc}", flush=True)

    if len(built) != 20:
        report["finishedAt"] = utcnow()
        report["musicBrainzRequests"] = mb.calls
        Path("jazz-search-style-build-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        raise RuntimeError(f"Refusing to replace archive: only {len(built)}/20 recordings built. See build report.")

    print(f"Fetching life dates for {len(all_people)} unique people", flush=True)
    fetch_life_dates(mb, all_people)
    people = sorted(all_people.values(), key=lambda p: (norm(p["name"]), p["id"]))
    for person in people:
        person.pop("disambiguation", None) if not person.get("disambiguation") else None
    for recording in built:
        recording["generatedAt"] = utcnow()
        recording.pop("_people", None)
    archive["generatedAt"] = utcnow()
    archive["sourceDataset"] = "jazz-search-style-musicbrainz-recording-release-crawl"
    archive["recordings"] = built
    archive["people"] = people
    ARCHIVE_PATH.write_text(json.dumps(archive, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["finishedAt"] = utcnow()
    report["musicBrainzRequests"] = mb.calls
    report["people"] = len(people)
    report["recordingCount"] = len(built)
    Path("jazz-search-style-build-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"BUILT {len(built)} recordings, {len(people)} people using {mb.calls} MusicBrainz requests", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)
