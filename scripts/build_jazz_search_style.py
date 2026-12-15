#!/usr/bin/env python3
"""Targeted port of jazz-search's artist -> release -> recording collection pipeline.

Builder revision: 2026-12-15 discography-crawl pilot.\n\nThis pilot starts from the same 20 seed artists/titles as the archive test, but
uses the jazz-search method: resolve artists, browse their official releases,
choose the earliest official release per release group (excluding compilation,
remix, demo and other secondary-only groups), fetch each release with recording,
artist, ISRC, recording-level and work-level relationships, aggregate tracks and
release appearances, then batch-fetch life dates. It does not use canonical-dump
matching to create metadata.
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
SKIP_SECONDARY = {"compilation", "dj-mix", "interview", "spokenword", "audiobook",
                  "audio drama", "mixtape/street", "remix", "demo"}
RELEASE_INC = ("recordings+artist-credits+isrcs+artist-rels+place-rels+work-rels"
               "+recording-level-rels+work-level-rels")
TARGETS = [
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


def now():
    return datetime.now(timezone.utc).isoformat()


def norm(value):
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(c for c in value if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def year_of(value):
    match = re.match(r"\s*(\d{4})", value or "")
    if not match:
        return None
    year = int(match.group(1))
    return year if 1850 <= year <= datetime.now(timezone.utc).year + 1 else None


def date_obj(value, status="documented", confidence="medium", source_ids=None, note=None):
    if not value:
        return {"display": None, "start": None, "end": None, "precision": "unknown",
                "status": "unknown", "confidence": "unknown", "sourceIds": [], "note": note}
    match = re.match(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", value)
    if not match:
        return {"display": value, "start": value, "end": value, "precision": "unknown",
                "status": status, "confidence": confidence, "sourceIds": source_ids or [], "note": note}
    y, month, day = match.groups()
    precision = "day" if day else "month" if month else "year"
    return {"display": value[:10], "start": value[:10], "end": value[:10], "precision": precision,
            "status": status, "confidence": confidence, "sourceIds": source_ids or [], "note": note}


class MusicBrainz:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Accept": "application/json"})
        self.last = 0.0
        self.calls = 0

    def get(self, path, params=None):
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


def pid(mbid):
    return str(uuid.uuid5(PERSON_NAMESPACE, mbid))


def add_unique(items, value):
    if value and value not in items:
        items.append(value)


def register_person(people, artist):
    if not artist or not artist.get("id"):
        return None
    mbid = artist["id"]
    people.setdefault(mbid, {
        "id": pid(mbid), "name": artist.get("name") or "Unknown", "aliases": [],
        "identifiers": {"musicbrainz": mbid},
        **({"disambiguation": artist["disambiguation"]} if artist.get("disambiguation") else {}),
    })
    return mbid


def artist_credit_ids(credit, people):
    out = []
    for item in credit or []:
        artist = item.get("artist") or {}
        mbid = register_person(people, artist)
        if mbid:
            add_unique(out, mbid)
    return out


def resolve_artist(mb, name):
    escaped = name.replace('"', r'\"')
    result = mb.get("artist", {"query": f'artist:"{escaped}"', "limit": 25, "fmt": "json"})
    candidates = (result or {}).get("artists") or []
    target = norm(name).removeprefix("the ")
    ranked = []
    for artist in candidates:
        candidate = norm(artist.get("name")).removeprefix("the ")
        if candidate == target:
            score = 100
        elif target in candidate or candidate in target:
            score = 60
        else:
            continue
        if artist.get("type") == "Group" and any(x in target for x in ("quartet", "orchestra", "messengers", "band")):
            score += 5
        ranked.append((score, artist))
    if not ranked:
        raise RuntimeError(f"Could not resolve artist '{name}' in MusicBrainz")
    ranked.sort(key=lambda x: (-x[0], x[1].get("id", "")))
    top = ranked[0][1]
    near = [a for s, a in ranked if s == ranked[0][0]]
    return top, {"candidateCount": len(ranked), "ambiguous": len({a.get("id") for a in near}) > 1,
                 "candidates": [{"id": a.get("id"), "name": a.get("name"), "type": a.get("type"),
                                 "disambiguation": a.get("disambiguation")} for _, a in ranked[:5]]}


def list_release_candidates(mb, artist_id):
    """Jazz-search rule: one earliest official release per release-group; skip secondary-only types."""
    releases, offset = [], 0
    for _ in range(12):
        page = mb.get("release", {"artist": artist_id, "status": "official",
                                  "inc": "release-groups", "limit": 100, "offset": offset, "fmt": "json"})
        batch = (page or {}).get("releases") or []
        releases.extend(batch)
        offset += len(batch)
        if not batch or offset >= (page or {}).get("release-count", 0):
            break
    best = {}
    for release in releases:
        group = release.get("release-group") or {}
        secondary = {str(x).lower() for x in group.get("secondary-types") or []}
        if secondary & SKIP_SECONDARY:
            continue
        key = group.get("id") or release.get("id")
        date = release.get("date") or "9999"
        if key not in best or date < (best[key].get("date") or "9999"):
            best[key] = release
    chosen = sorted(best.values(), key=lambda x: x.get("date") or "9999")
    return [r["id"] for r in chosen if r.get("id")]


def parse_release(release, store):
    release_id = release.get("id")
    release_date = release.get("date") or None
    album = release.get("title") or ""
    release_group = release.get("release-group") or {}
    rel_ref = {
        "releaseId": release_id, "title": album, "date": release_date,
        "datePrecision": "day" if re.match(r"^\d{4}-\d{2}-\d{2}$", release_date or "") else
                         "month" if re.match(r"^\d{4}-\d{2}$", release_date or "") else
                         "year" if year_of(release_date) else "unknown",
        "releaseGroupId": release_group.get("id"),
        "releaseGroupFirstReleaseDate": release_group.get("first-release-date"),
        "country": release.get("country"), "status": release.get("status"),
    }
    rel_artist_names = []
    for credit in release.get("artist-credit") or []:
        artist = credit.get("artist") or {}
        add_unique(rel_artist_names, artist.get("name") or credit.get("name"))

    added = 0
    for medium in release.get("media") or []:
        for track in medium.get("tracks") or []:
            rec = track.get("recording")
            if not rec or not rec.get("id"):
                continue
            mbid = rec["id"]
            r = store["recordings"].get(mbid)
            if r is None:
                r = {
                    "id": mbid, "title": rec.get("title") or track.get("title") or "",
                    "disambiguation": rec.get("disambiguation") or "", "durationMs": rec.get("length"),
                    "lead": [], "performers": [], "composers": [], "lyricists": [],
                    "works": {}, "isrcs": [], "recordingDates": [], "releases": [],
                    "releaseDate": release_date, "album": album, "releaseIds": [],
                    "firstReleaseDate": rec.get("first-release-date"),
                }
                store["recordings"][mbid] = r
                added += 1
            if release_id and release_id not in r["releaseIds"]:
                r["releaseIds"].append(release_id)
                r["releases"].append(dict(rel_ref))
            # Match jazz-search's primary artist-credit + recording ISRC collection.
            for artist_id in artist_credit_ids(rec.get("artist-credit") or track.get("artist-credit") or [], store["people"]):
                add_unique(r["lead"], artist_id)
            for code in rec.get("isrcs") or []:
                add_unique(r["isrcs"], code)

            for relation in rec.get("relations") or []:
                typ = (relation.get("type") or "").lower()
                target_type = relation.get("target-type")
                if target_type == "artist" and typ in PERF_TYPES and relation.get("artist"):
                    artist = relation["artist"]
                    aid = register_person(store["people"], artist)
                    attrs = [str(x).lower() for x in (relation.get("attributes") or [])
                             if str(x).lower() not in MODIFIER_ATTRS]
                    roles = attrs if attrs and typ in ("instrument", "performer", "vocal") else [DEFAULT_ROLE.get(typ, typ)]
                    for role in roles:
                        entry = {"personId": pid(aid), "role": role, "instruments": [],
                                 "creditedAs": artist.get("name") or None,
                                 "status": "source_credit", "source": "MusicBrainz recording relationship"}
                        if not any(x["personId"] == entry["personId"] and x["role"] == role for x in r["performers"]):
                            r["performers"].append(entry)
                elif target_type == "work" and typ == "performance" and relation.get("work"):
                    work = relation["work"]
                    wid = work.get("id")
                    if not wid:
                        continue
                    w = r["works"].setdefault(wid, {
                        "id": wid, "title": work.get("title") or "", "composerIds": [],
                        "lyricistIds": [], "compositionBegin": None,
                        "firstReleaseDate": work.get("first-release-date"),
                    })
                    for wr in work.get("relations") or []:
                        if wr.get("target-type") != "artist" or not wr.get("artist"):
                            continue
                        artist = wr["artist"]
                        aid = register_person(store["people"], artist)
                        wt = (wr.get("type") or "").lower()
                        role = "composer" if wt in ("composer", "writer") else "lyricist" if wt == "lyricist" else None
                        if role:
                            target = w["composerIds"] if role == "composer" else w["lyricistIds"]
                            add_unique(target, pid(aid))
                            if role == "composer":
                                add_unique(r["composers"], pid(aid))
                            else:
                                add_unique(r["lyricists"], pid(aid))
                            begin = year_of(wr.get("begin"))
                            if begin:
                                w["compositionBegin"] = begin if not w["compositionBegin"] else min(w["compositionBegin"], begin)
                elif target_type in ("place", "event", "area") and "record" in typ:
                    date_value = relation.get("begin") or relation.get("end")
                    if date_value:
                        add_unique(r["recordingDates"], date_value)
    store["releases"][release_id] = {
        "title": album, "artist": " / ".join(rel_artist_names), "date": release_date,
        "recordings": [t.get("recording", {}).get("id") for medium in release.get("media") or []
                       for t in medium.get("tracks") or [] if t.get("recording", {}).get("id")],
    }
    return added


def fetch_work_composers(mb, store):
    # The release lookup can include work-level relationships. Fill any gaps with
    # one work lookup, just as jazz-search follows work relationships when present.
    seen = set()
    for rec in store["recordings"].values():
        for work in rec["works"].values():
            if work["id"] in seen or work["composerIds"] or work["lyricistIds"]:
                continue
            seen.add(work["id"])
            detail = mb.get(f"work/{work['id']}", {"inc": "artist-rels", "fmt": "json"})
            for relation in (detail or {}).get("relations") or []:
                if relation.get("target-type") != "artist" or not relation.get("artist"):
                    continue
                artist = relation["artist"]
                aid = register_person(store["people"], artist)
                typ = (relation.get("type") or "").lower()
                role = "composer" if typ in ("composer", "writer") else "lyricist" if typ == "lyricist" else None
                if role:
                    ids = work["composerIds"] if role == "composer" else work["lyricistIds"]
                    add_unique(ids, pid(aid))
                    add_unique(rec["composers"] if role == "composer" else rec["lyricists"], pid(aid))
                    begin = year_of(relation.get("begin"))
                    if begin and (not work["compositionBegin"] or begin < work["compositionBegin"]):
                        work["compositionBegin"] = begin


def fetch_life_dates(mb, people):
    ids = list(people)
    for start in range(0, len(ids), 40):
        chunk = ids[start:start + 40]
        query = "arid:(" + " OR ".join(chunk) + ")"
        result = mb.get("artist", {"query": query, "limit": 100, "fmt": "json"})
        found = {a.get("id"): a for a in (result or {}).get("artists") or []}
        for mbid in chunk:
            artist = found.get(mbid)
            if not artist:
                continue
            life = artist.get("life-span") or {}
            people[mbid]["birthDate"] = str(year_of(life.get("begin"))) if year_of(life.get("begin")) else None
            people[mbid]["deathDate"] = str(year_of(life.get("end"))) if year_of(life.get("end")) else None
            if artist.get("disambiguation"):
                people[mbid]["disambiguation"] = artist["disambiguation"]


def target_match_score(rec, target_title, target_artist, people, old_mbid):
    title_norm = norm(rec["title"])
    wanted_title = norm(target_title)
    if title_norm == wanted_title:
        score = 100
        reasons = ["exact recording title"]
    elif wanted_title in title_norm or title_norm in wanted_title:
        score = 45
        reasons = ["partial recording title"]
    else:
        return -1, []
    artist_names = [norm(people.get(a, {}).get("name")) for a in rec["lead"]]
    performer_names = [norm(p.get("creditedAs") or people.get(next((k for k,v in people.items() if pid(k)==p["personId"]), ""), {}).get("name"))
                       for p in rec["performers"]]
    wanted_artist = norm(target_artist).removeprefix("the ")
    lead_hit = any(n == wanted_artist or n.removeprefix("the ") == wanted_artist for n in artist_names)
    perf_hit = any(n == wanted_artist or n.removeprefix("the ") == wanted_artist for n in performer_names)
    partial = any(wanted_artist in n or n in wanted_artist for n in artist_names + performer_names if n)
    if lead_hit:
        score += 55
        reasons.append("exact release/recording artist credit")
    elif perf_hit:
        score += 50
        reasons.append("exact recording performer credit")
    elif partial:
        score += 20
        reasons.append("partial artist name")
    else:
        return -1, []
    if old_mbid and rec["id"] == old_mbid:
        score += 3
        reasons.append("same recording ID as previous pilot")
    return score, reasons


def build_archive_record(rec, selection, people):
    release_list = sorted(rec["releases"], key=lambda x: (x.get("date") or "9999", x.get("title") or ""))
    sources = [{"source": "MusicBrainz JSON web service", "sourceId": rec["id"],
                "url": f"https://musicbrainz.org/recording/{rec['id']}",
                "note": "Recording-level credits, ISRCs, release appearances and recording/work relationships collected using the jazz-search artist-discography pipeline."}]
    for release in release_list:
        sources.append({"source": "MusicBrainz release lookup", "sourceId": release["releaseId"],
                        "url": f"https://musicbrainz.org/release/{release['releaseId']}",
                        "note": "Official release selected as the earliest release in its MusicBrainz release group, following jazz-search's release-group deduplication rule."})
    session_date = min(rec["recordingDates"]) if rec["recordingDates"] else None
    if session_date:
        recording_date = date_obj(session_date, "documented", "high", [rec["id"]],
                                  "MusicBrainz recording-related date; underlying session documentation should still be reviewed.")
    else:
        fallback = next((r.get("date") for r in release_list if year_of(r.get("date"))), None) or rec.get("firstReleaseDate")
        recording_date = date_obj(fallback, "estimated", "low",
                                  [r["releaseId"] for r in release_list if r.get("date") == fallback],
                                  "Estimated from earliest dated official MusicBrainz release appearance in the crawled artist discographies; not a verified session date.")
    earliest_release_value = next((r.get("date") for r in release_list if year_of(r.get("date"))), None)
    earliest_release = date_obj(earliest_release_value, "estimated", "medium",
                                [r["releaseId"] for r in release_list if r.get("date") == earliest_release_value],
                                "Earliest dated official release appearance found in the crawled artist discographies; not proof of the first historical issue.")
    credits = []
    for aid in rec["lead"]:
        credits.append({"personId": pid(aid), "role": "artist_credit", "instruments": [],
                        "creditedAs": people.get(aid, {}).get("name"), "status": "source_credit",
                        "source": "MusicBrainz artist credit"})
    credits.extend(rec["performers"])
    works = []
    for work in rec["works"].values():
        works.append({
            "id": work["id"], "title": work["title"],
            "composerIds": work["composerIds"], "lyricistIds": work["lyricistIds"],
            "firstReleaseDate": work["firstReleaseDate"],
            "compositionDate": date_obj(str(work["compositionBegin"]) if work["compositionBegin"] else None,
                                         "estimated" if work["compositionBegin"] else "unknown",
                                         "low" if work["compositionBegin"] else "unknown",
                                         [work["id"]] if work["compositionBegin"] else [],
                                         "Year from composer relationship begin date; not necessarily the composition date." if work["compositionBegin"] else "No composition date established."),
        })
    for role, ids in (("composer", rec["composers"]), ("lyricist", rec["lyricists"])):
        for person_id in ids:
            credits.append({"personId": person_id, "role": role, "instruments": [],
                            "status": "source_credit", "source": "MusicBrainz work relationship"})
    # Preserve separate assertion provenance when one person has multiple roles.
    deduped = []
    seen = set()
    for credit in credits:
        key = (credit.get("personId"), credit.get("role"), tuple(credit.get("instruments") or []), credit.get("workTitle"))
        if key not in seen:
            seen.add(key)
            deduped.append(credit)
    return {
        "id": rec["id"], "title": rec["title"], "disambiguation": rec["disambiguation"],
        "durationMs": rec["durationMs"], "recordingDate": recording_date,
        "recordingDateCandidates": [], "earliestReleaseDate": earliest_release,
        "earliestReleaseCandidates": [], "credits": deduped, "works": works,
        "genres": [], "styles": [], "releases": release_list,
        "identifiers": {"musicbrainz": rec["id"], "isrcs": rec["isrcs"]},
        "sources": sources, "reviewStatus": "needs_review",
        "canonicalLookup": {"source": "MusicBrainz artist discography crawl",
                            "score": selection["score"], "candidateCount": selection["candidateCount"],
                            "candidates": selection["candidates"]},
        "spotify": {"status": "not_checked",
                    "note": "Spotify matching is a separate stage; no match or absence is inferred by metadata collection."},
    }


def main():
    archive = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    old_recordings = archive.get("recordings") or []
    if len(old_recordings) != 20:
        raise RuntimeError(f"Safety check: expected the 20-recording pilot; found {len(old_recordings)}")
    old_by_title = {norm(r.get("title")): r for r in old_recordings}
    mb = MusicBrainz()
    store = {"recordings": {}, "releases": {}, "people": {}}
    report = {"startedAt": now(), "method": "jazz-search artist discovery -> official release-group crawl -> track-level credits/works/ISRCs -> batched life dates",
              "artists": [], "recordings": [], "errors": []}

    # Seed this small pilot with the 20 artists already represented by the requested tracks.
    # The crawling, release-group filtering, recording parsing and life-date steps mirror jazz-search.
    for index, (_, artist_name) in enumerate(TARGETS, 1):
        print(f"[artist {index}/20] Resolving {artist_name}", flush=True)
        try:
            artist, artist_selection = resolve_artist(mb, artist_name)
            register_person(store["people"], artist)
            release_ids = list_release_candidates(mb, artist["id"])
            report["artists"].append({"requested": artist_name, "musicbrainzId": artist["id"],
                                      "resolvedName": artist.get("name"), "releaseGroups": len(release_ids),
                                      "artistCandidates": artist_selection["candidates"]})
            print(f"  {artist.get('name')}: {len(release_ids)} official release-group representatives", flush=True)
            for rel_index, release_id in enumerate(release_ids, 1):
                release = mb.get(f"release/{release_id}", {"inc": RELEASE_INC, "fmt": "json"})
                if release:
                    added = parse_release(release, store)
                else:
                    added = 0
                if rel_index % 25 == 0:
                    print(f"  {rel_index}/{len(release_ids)} releases read; "
                          f"{len(store['recordings'])} distinct recordings collected", flush=True)
            print(f"  completed {artist.get('name')}", flush=True)
        except Exception as exc:
            report["errors"].append({"artist": artist_name, "error": str(exc)})
            print(f"  ARTIST ERROR: {exc}", flush=True)

    # Work out missing composer/lyricist links before selecting the 20 requested recordings.
    fetch_work_composers(mb, store)
    selected = []
    for title, artist_name in TARGETS:
        old = old_by_title.get(norm(title), {})
        old_mbid = (old.get("identifiers") or {}).get("musicbrainz")
        ranked = []
        for rec in store["recordings"].values():
            score, reasons = target_match_score(rec, title, artist_name, store["people"], old_mbid)
            if score >= 0:
                ranked.append((score, rec, reasons))
        ranked.sort(key=lambda x: (-x[0], x[1]["id"]))
        if not ranked:
            report["errors"].append({"title": title, "artist": artist_name,
                                     "error": "No matching recording found in the crawled official artist releases."})
            continue
        score, rec, reasons = ranked[0]
        near = [x for x in ranked if score - x[0] <= 5]
        selection = {"score": score, "candidateCount": len(ranked),
                     "ambiguous": len({x[1]["id"] for x in near}) > 1,
                     "candidates": [{"id": x[1]["id"], "title": x[1]["title"], "score": x[0],
                                     "reasons": x[2]} for x in ranked[:5]],
                     "reasons": reasons}
        selected.append((title, artist_name, rec, selection))
        report["recordings"].append({
            "title": title, "artist": artist_name, "musicbrainzId": rec["id"],
            "credits": len(rec["lead"]) + len(rec["performers"]) + len(rec["composers"]) + len(rec["lyricists"]),
            "works": len(rec["works"]), "releaseAppearances": len(rec["releases"]),
            "isrcs": len(rec["isrcs"]), "candidateCount": len(ranked),
            "ambiguous": selection["ambiguous"], "selectionReasons": reasons,
        })
        print(f"SELECTED {title}: {rec['id']} ({len(rec['releases'])} release appearances)", flush=True)

    if len(selected) != 20:
        report["finishedAt"] = now()
        report["musicBrainzRequests"] = mb.calls
        Path("jazz-search-style-build-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        raise RuntimeError(f"Refusing to replace archive: only {len(selected)}/20 target recordings found. See report.")

    selected_person_ids = set()
    for _, _, rec, _ in selected:
        selected_person_ids.update(rec["lead"])
        selected_person_ids.update(p["personId"] for p in rec["performers"])
        selected_person_ids.update(rec["composers"])
        selected_person_ids.update(rec["lyricists"])
    selected_people = {mbid: person for mbid, person in store["people"].items() if pid(mbid) in selected_person_ids}
    print(f"Fetching life dates for {len(selected_people)} unique people", flush=True)
    fetch_life_dates(mb, selected_people)

    recordings = []
    for title, artist_name, rec, selection in selected:
        item = build_archive_record(rec, selection, selected_people)
        if selection["ambiguous"]:
            item["titleReviewFlags"] = ["Multiple close recordings found in the crawled artist releases; review take/version identity."]
        recordings.append(item)
    people = sorted(selected_people.values(), key=lambda p: (norm(p["name"]), p["id"]))
    archive["generatedAt"] = now()
    archive["sourceDataset"] = "jazz-search-style-artist-release-recording-crawl"
    archive["recordings"] = recordings
    archive["people"] = people

    report["finishedAt"] = now()
    report["musicBrainzRequests"] = mb.calls
    report["recordingCount"] = len(recordings)
    report["people"] = len(people)
    report["totalReleaseGroupsCrawled"] = sum(a.get("releaseGroups", 0) for a in report["artists"])
    report["distinctRecordingsCollected"] = len(store["recordings"])
    report["totalReleaseAppearancesForSelectedTracks"] = sum(len(r["releases"]) for r in recordings)
    ARCHIVE_PATH.write_text(json.dumps(archive, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    Path("jazz-search-style-build-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"BUILT {len(recordings)} target recordings from {report['totalReleaseGroupsCrawled']} release-group representatives; "
          f"{len(store['recordings'])} distinct recordings crawled; {len(people)} people; "
          f"{mb.calls} MusicBrainz requests", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)
