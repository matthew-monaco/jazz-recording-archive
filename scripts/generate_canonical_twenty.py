#!/usr/bin/env python3
"""Twenty-recording dataset build using the official MetaBrainz canonical MusicBrainz dump.

Discovery scans the official compressed canonical CSV dump once, rather than
calling a failing online lookup service or searching MusicBrainz per recording.
A small number of MBID-based lookups then enrich the selected recordings.
"""
import argparse
import csv
import io
import json
import re
import sqlite3
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
import zstandard

CANONICAL_INDEX = "https://data.metabrainz.org/pub/musicbrainz/canonical_data/"
SPOTIFY_URL = "https://labs.api.listenbrainz.org/spotify-id-from-mbid/json"
MB = "https://musicbrainz.org/ws/2"
UA = "JazzRecordingArchive/0.7 (canonical-dataset 20-recording test)"
TARGETS = [
    # Retain the five already validated canonical-test recordings.
    ("Black Bottom Stomp", "Jelly Roll Morton"),
    ("West End Blues", "Louis Armstrong"),
    ("Ko-Ko", "Duke Ellington"),
    ("Ornithology", "Charlie Parker"),
    ("'Round Midnight", "Thelonious Monk"),
    # Add fifteen recordings spanning swing, vocal jazz, bebop, hard bop,
    # cool jazz, modal jazz, avant-garde, fusion and contemporary jazz.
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
_last_mb_request = 0.0


def now():
    return datetime.now(timezone.utc).isoformat()


def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def norm_artist(value):
    return re.sub(r'^the\s+', '', norm(value))


def request_json(session, method, url, *, json_body=None, params=None, mb_rate_limit=False):
    global _last_mb_request
    for attempt in range(5):
        if mb_rate_limit:
            wait = 1.1 - (time.monotonic() - _last_mb_request)
            if wait > 0:
                time.sleep(wait)
        try:
            response = session.request(method, url, json=json_body, params=params, timeout=60)
            if mb_rate_limit:
                _last_mb_request = time.monotonic()
            if response.status_code == 429 or response.status_code in (500, 502, 503, 504):
                if attempt == 4:
                    response.raise_for_status()
                retry = response.headers.get("Retry-After")
                try:
                    delay = max(1.0, float(retry)) if retry else min(30.0, 2 ** (attempt + 1))
                except (TypeError, ValueError):
                    delay = min(30.0, 2 ** (attempt + 1))
                print(f"  HTTP {response.status_code}; retrying in {delay:.1f}s", flush=True)
                time.sleep(delay)
                continue
            if not response.ok:
                detail = (response.text or "")[:1200]
                raise requests.HTTPError(
                    f"{response.status_code} {response.reason} for {url}; response: {detail}",
                    response=response,
                )
            return response.json()
        except requests.RequestException:
            if attempt == 4:
                raise
            time.sleep(min(20.0, 2 ** (attempt + 1)))
    raise RuntimeError(f"Request failed: {url}")


def download_canonical_dump(session, output_path):
    """Download the latest official snapshot to a reusable file."""
    print("Finding the latest official canonical dump", flush=True)
    index_response = session.get(CANONICAL_INDEX, timeout=60)
    index_response.raise_for_status()
    folders = re.findall(r'href="(musicbrainz-canonical-dump-(\d{8}-\d{6})/)"', index_response.text)
    if not folders:
        raise RuntimeError("No dated canonical dump directory found at the official MetaBrainz index")
    folder, stamp = max(folders, key=lambda item: item[1])
    dump_url = CANONICAL_INDEX + folder + folder.rstrip("/") + ".tar.zst"
    print(f"Downloading canonical snapshot {stamp}: {dump_url}", flush=True)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with session.get(dump_url, stream=True, timeout=(30, 180)) as response:
        response.raise_for_status()
        total = int(response.headers.get("Content-Length", "0") or 0)
        downloaded = 0
        with output_path.open("wb") as target:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    target.write(chunk)
                    downloaded += len(chunk)
                    if downloaded % (100 * 1024 * 1024) < 1024 * 1024:
                        print(f"  downloaded {downloaded / (1024**3):.2f} GiB" + (f" / {total / (1024**3):.2f} GiB" if total else ""), flush=True)
    print(f"Saved canonical snapshot to {output_path} ({output_path.stat().st_size:,} bytes)", flush=True)


def build_canonical_index(archive_path, index_path, snapshot_run_id):
    """Build a compact, reusable SQLite lookup index from the canonical dump."""
    archive_path, index_path = Path(archive_path), Path(index_path)
    if not archive_path.is_file():
        raise FileNotFoundError(f"Canonical snapshot artifact not found: {archive_path}")
    if index_path.exists():
        index_path.unlink()
    index_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"Building reusable canonical lookup index at {index_path}", flush=True)
    connection = sqlite3.connect(index_path)
    try:
        connection.execute("PRAGMA journal_mode=OFF")
        connection.execute("PRAGMA synchronous=OFF")
        connection.execute("PRAGMA temp_store=MEMORY")
        connection.execute("PRAGMA cache_size=-200000")
        connection.execute("""
            CREATE TABLE index_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        connection.executemany(
            "INSERT INTO index_metadata (key, value) VALUES (?, ?)",
            [("index_version", "1"), ("snapshot_run_id", str(snapshot_run_id))],
        )
        connection.execute("""
            CREATE TABLE canonical_recordings (
                title_norm TEXT NOT NULL,
                artist_norm TEXT NOT NULL,
                recording_mbid TEXT NOT NULL,
                recording_name TEXT,
                score REAL NOT NULL
            )
        """)
        batch = []
        with archive_path.open("rb") as compressed:
            reader = zstandard.ZstdDecompressor().stream_reader(compressed)
            with tarfile.open(fileobj=reader, mode="r|") as archive:
                found_csv = False
                for member in archive:
                    if not member.isfile() or not member.name.endswith("canonical_musicbrainz_data.csv"):
                        continue
                    found_csv = True
                    source = archive.extractfile(member)
                    if source is None:
                        raise RuntimeError("Could not read canonical CSV member from dump")
                    class NonSeekableReader(io.RawIOBase):
                        def readable(self):
                            return True
                        def readinto(self, buffer):
                            chunk = source.read(len(buffer))
                            if not chunk:
                                return 0
                            buffer[:len(chunk)] = chunk
                            return len(chunk)
                    text_stream = io.TextIOWrapper(io.BufferedReader(NonSeekableReader()), encoding="utf-8", newline="")
                    rows_seen = 0
                    for row in csv.DictReader(text_stream):
                        rid = row.get("recording_mbid")
                        title = row.get("recording_name")
                        artist = row.get("artist_credit_name")
                        if not rid or not title or not artist:
                            continue
                        try:
                            score = float(row.get("score") or 0)
                        except (TypeError, ValueError):
                            score = 0.0
                        batch.append((norm(title), norm_artist(artist), rid, title, score))
                        if len(batch) >= 10000:
                            connection.executemany("INSERT INTO canonical_recordings VALUES (?, ?, ?, ?, ?)", batch)
                            connection.commit()
                            batch.clear()
                        rows_seen += 1
                        if rows_seen % 2000000 == 0:
                            print(f"  indexed {rows_seen:,} canonical rows", flush=True)
                    if batch:
                        connection.executemany("INSERT INTO canonical_recordings VALUES (?, ?, ?, ?, ?)", batch)
                        connection.commit()
                        batch.clear()
                    print(f"Indexed {rows_seen:,} rows from {member.name}", flush=True)
                    break
                if not found_csv:
                    raise RuntimeError("canonical_musicbrainz_data.csv was not present in the downloaded archive")
        print("Creating title/artist lookup index", flush=True)
        connection.execute("CREATE INDEX idx_canonical_title_artist ON canonical_recordings(title_norm, artist_norm)")
        connection.commit()
        count = connection.execute("SELECT COUNT(*) FROM canonical_recordings").fetchone()[0]
        print(f"Reusable index ready: {count:,} rows; {index_path.stat().st_size:,} bytes", flush=True)
    finally:
        connection.close()


def canonical_batch_lookup(index_path, expected_snapshot_run_id):
    """Resolve target pairs from the reusable SQLite index."""
    targets = {(norm(title), norm_artist(artist)): (title, artist) for title, artist in TARGETS}
    matches = {key: [] for key in targets}
    index_path = Path(index_path)
    if not index_path.is_file():
        raise FileNotFoundError(f"Canonical lookup index not found: {index_path}")
    connection = sqlite3.connect(f"file:{index_path.resolve()}?mode=ro", uri=True)
    try:
        metadata = dict(connection.execute("SELECT key, value FROM index_metadata").fetchall())
        if metadata.get("index_version") != "1":
            raise RuntimeError("Canonical lookup index has an unsupported version; rebuild it.")
        if metadata.get("snapshot_run_id") != str(expected_snapshot_run_id):
            raise RuntimeError(
                f"Canonical index belongs to snapshot run {metadata.get('snapshot_run_id')}, "
                f"not requested snapshot run {expected_snapshot_run_id}."
            )
        for key, (title, artist) in targets.items():
            rows = connection.execute("""
                SELECT recording_mbid, recording_name, score
                FROM canonical_recordings
                WHERE title_norm = ? AND (artist_norm = ? OR instr(artist_norm, ?) > 0)
            """, (key[0], key[1], key[1])).fetchall()
            for rid, recording_name, score in rows:
                matches[key].append({
                    "recording_mbid": rid,
                    "recording_name": recording_name,
                    "score": score,
                })
    finally:
        connection.close()

    selected = []
    for key, (title, artist) in targets.items():
        by_id = {}
        for row in matches[key]:
            rid = row.get("recording_mbid")
            if not rid:
                continue
            try:
                score = float(row.get("score") or 0)
            except (TypeError, ValueError):
                score = 0.0
            if rid not in by_id or score > by_id[rid][0]:
                by_id[rid] = (score, row)
        if not by_id:
            raise RuntimeError(f"Canonical index had no exact match for {title} / {artist}")
        ranked = sorted(by_id.values(), key=lambda item: item[0], reverse=True)
        chosen = dict(ranked[0][1])
        chosen["_candidate_count"] = len(by_id)
        chosen["_lookup_score"] = ranked[0][0]
        chosen["_requested_title"] = title
        chosen["_requested_artist"] = artist
        if len(by_id) > 1:
            print(f"REVIEW: {title} / {artist} has {len(by_id)} distinct recording IDs; highest-scored retained as unreviewed candidate", flush=True)
        selected.append(chosen)
    if len({x.get("recording_mbid") for x in selected}) != len(TARGETS):
        raise RuntimeError(f"Canonical index did not resolve {len(TARGETS)} distinct recording MBIDs")
    print(f"Resolved all {len(TARGETS)} target pairs from reusable canonical index.", flush=True)
    return selected

def spotify_batch(session, recordings):
    payload = [{"recording_mbid": rec["id"]} for rec in recordings]
    try:
        rows = request_json(session, "POST", SPOTIFY_URL, json_body=payload)
        if not isinstance(rows, list):
            raise ValueError(f"Unexpected Spotify mapping response: {type(rows).__name__}")
        indexed = {str(x.get("recording_mbid")): x for x in rows if isinstance(x, dict) and x.get("recording_mbid")}
        output = {}
        for rec in recordings:
            row = indexed.get(rec["id"])
            if row is None:
                output[rec["id"]] = {"status": "lookup_error", "note": "MetaBrainz response omitted this recording MBID."}
                continue
            ids = list(dict.fromkeys(x for x in (row.get("spotify_track_ids") or []) if isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9]{22}", x)))
            if len(ids) == 1:
                output[rec["id"]] = {"status": "matched", "trackId": ids[0], "source": "MetaBrainz spotify-id-from-mbid"}
            elif len(ids) > 1:
                output[rec["id"]] = {
                    "status": "ambiguous",
                    "candidateTrackIds": ids,
                    "candidateMatches": [
                        {"trackId": track_id, "confidenceRank": rank, "rankingSource": "MetaBrainz matching score order"}
                        for rank, track_id in enumerate(ids, start=1)
                    ],
                    "suggestedTrackId": ids[0],
                    "trackId": ids[0],
                    "status": "matched",
                    "source": "MetaBrainz spotify-id-from-mbid (candidate 1 selected)",
                    "rankingMethod": "Candidate 1 is the highest-ranked result returned by MetaBrainz; numeric confidence scores are not exposed.",
                    "note": f"MetaBrainz returned {len(ids)} candidates; candidate 1 selected automatically as the highest-ranked result.",
                }
            else:
                output[rec["id"]] = {"status": "not_found", "note": "MetaBrainz returned no Spotify track ID for this recording MBID."}
        return output
    except (requests.RequestException, ValueError) as exc:
        note = f"MetaBrainz Spotify-ID lookup failed: {str(exc)[:240]}"
        return {rec["id"]: {"status": "lookup_error", "note": note} for rec in recordings}


def unknown_date(note):
    return {"display": None, "start": None, "end": None, "precision": "unknown", "status": "unknown", "confidence": "unknown", "sourceIds": [], "note": note}


def person_entry(persons, artist):
    pid = artist.get("id")
    name = artist.get("name")
    if not pid or not name:
        return None
    if pid not in persons:
        persons[pid] = {"id": pid, "name": name, "aliases": [], "identifiers": {"musicbrainz": pid}}
    return pid


def enrich_person_biography(session, persons, artist):
    pid = person_entry(persons, artist)
    if not pid:
        return None
    person = persons[pid]
    if not person.get("birthDate") or "deathDate" not in person:
        detail = request_json(
            session, "GET", f"{MB}/artist/{pid}",
            params={"fmt": "json", "inc": "aliases"}, mb_rate_limit=True,
        )
        life = detail.get("life-span") or {}
        person["name"] = detail.get("name") or person["name"]
        person["birthDate"] = life.get("begin")
        person["deathDate"] = life.get("end")
        person["disambiguation"] = detail.get("disambiguation") or person.get("disambiguation")
        person["aliases"] = list(dict.fromkeys(
            (person.get("aliases") or []) +
            [a.get("name") for a in detail.get("aliases", []) if a.get("name")]
        ))
    return pid


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--download-only', action='store_true')
    parser.add_argument('--snapshot', default='canonical-snapshot.tar.zst')
    parser.add_argument('--index', default='canonical-index.sqlite')
    parser.add_argument('--build-index-only', action='store_true')
    parser.add_argument('--snapshot-run-id', default='49649532947')
    args = parser.parse_args()
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Accept": "application/json"})
    if args.download_only:
        download_canonical_dump(session, args.snapshot)
        return
    if args.build_index_only:
        build_canonical_index(args.snapshot, args.index, args.snapshot_run_id)
        return

    archive_path = Path("src/data/archive.json")
    archive = json.loads(archive_path.read_text(encoding="utf-8"))
    # Rebuild a clean 20-recording archive; this deliberately replaces the
    # old 60-record pilot and the earlier five-recording smoke-test entries.
    people = {}
    recordings = {}

    canonical_rows = canonical_batch_lookup(args.index, args.snapshot_run_id)
    generated = []
    for row in canonical_rows:
        mbid = row.get("recording_mbid") or row.get("recording_id")
        title = row.get("_requested_title")
        artist_name = row.get("_requested_artist")
        print(f"Enriching {title} — {artist_name} ({mbid})", flush=True)
        detail = request_json(
            session, "GET", f"{MB}/recording/{mbid}",
            params={"fmt": "json", "inc": "artists+artist-credits+releases+work-rels+artist-rels"},
            mb_rate_limit=True,
        )
        credits, works, releases = [], [], []
        sources = [{
            "source": "MetaBrainz MusicBrainz Canonical Data",
            "sourceId": mbid,
            "url": f"https://musicbrainz.org/recording/{mbid}",
            "note": "Recording candidate discovered from the canonical MusicBrainz dataset index; canonical selection is a matching aid, not proof that alternate takes or live performances are equivalent.",
        }, {
            "source": "MusicBrainz JSON web service",
            "sourceId": mbid,
            "url": f"https://musicbrainz.org/recording/{mbid}",
            "note": "Recording-level credits, relationships and release references. Artist-credit is not assumed to be complete session personnel.",
        }]
        for ac in detail.get("artist-credit", []):
            if not isinstance(ac, dict):
                continue
            artist = ac.get("artist") or {}
            pid = enrich_person_biography(session, people, artist)
            if pid:
                credits.append({"personId": pid, "role": "artist_credit", "instruments": [], "creditedAs": ac.get("name") or artist.get("name"), "status": "source_credit", "source": "MusicBrainz artist credit"})
        for rel in detail.get("relations", []):
            if rel.get("target-type") == "artist":
                artist = rel.get("artist") or {}
                pid = enrich_person_biography(session, people, artist)
                if not pid:
                    continue
                rel_type = (rel.get("type") or "").lower()
                attrs = rel.get("attributes") or []
                if rel_type == "instrument":
                    credits.append({"personId": pid, "role": "instrument", "instruments": attrs, "status": "candidate", "source": "MusicBrainz recording relationship"})
                elif rel_type:
                    credits.append({"personId": pid, "role": rel_type.replace("-", "_"), "instruments": [], "status": "candidate", "source": "MusicBrainz recording relationship"})
            elif rel.get("target-type") == "work":
                work = rel.get("work") or {}
                if work.get("id") and not any(w["id"] == work["id"] for w in works):
                    works.append({"id": work["id"], "title": work.get("title") or "Untitled work"})
        for release in detail.get("releases", []):
            rg = release.get("release-group") or {}
            date = release.get("date")
            releases.append({
                "releaseId": release.get("id") or "", "title": release.get("title") or "Untitled release",
                "date": date, "datePrecision": "day" if len(date or "") == 10 else "month" if len(date or "") == 7 else "year" if len(date or "") == 4 else "unknown",
                "releaseGroupId": rg.get("id"), "releaseGroupFirstReleaseDate": rg.get("first-release-date"),
                "country": release.get("country"), "status": release.get("status"),
            })
        # Enrich linked works separately: composer/lyricist roles belong to the
        # composition, not automatically to every recording credit.
        enriched_works = []
        for work_ref in works:
            work_detail = request_json(
                session, "GET", f"{MB}/work/{work_ref['id']}",
                params={"fmt": "json", "inc": "artist-rels"}, mb_rate_limit=True,
            )
            composer_ids, lyricist_ids = [], []
            for rel in work_detail.get("relations", []):
                if rel.get("target-type") != "artist":
                    continue
                rel_type = (rel.get("type") or "").casefold().replace("-", " ")
                if rel_type not in ("composer", "lyricist"):
                    continue
                pid = enrich_person_biography(session, people, rel.get("artist") or {})
                if not pid:
                    continue
                destination = composer_ids if rel_type == "composer" else lyricist_ids
                if pid not in destination:
                    destination.append(pid)
                credits.append({
                    "personId": pid, "role": rel_type, "instruments": [],
                    "status": "candidate", "source": "MusicBrainz work relationship",
                    "workTitle": work_detail.get("title") or work_ref.get("title"),
                })
            enriched_works.append({
                **work_ref,
                "title": work_detail.get("title") or work_ref.get("title"),
                "composerIds": composer_ids,
                "lyricistIds": lyricist_ids,
                "firstReleaseDate": work_detail.get("first-release-date"),
                "compositionDate": unknown_date(
                    "MusicBrainz provides a work first-release date, not a verified date of composition."
                ),
            })
        works = enriched_works

        candidate_dates = []
        for release in releases:
            if release.get("releaseGroupFirstReleaseDate"):
                candidate_dates.append({"date": release["releaseGroupFirstReleaseDate"], "releaseGroupId": release.get("releaseGroupId"), "releaseGroupTitle": release["title"], "status": "candidate", "source": "MusicBrainz release-group first-release-date"})
        dated_releases = sorted((x for x in releases if x.get("date")), key=lambda x: x.get("date") or "")
        if dated_releases:
            first_release_year = (dated_releases[0].get("date") or "")[:4]
            if re.fullmatch(r"\d{4}", first_release_year):
                recording_date = {
                    "display": first_release_year, "start": first_release_year, "end": first_release_year,
                    "precision": "year", "status": "estimated", "confidence": "low",
                    "sourceIds": [dated_releases[0].get("releaseId", "")],
                    "note": "Estimated from the year of the earliest known release entry; not a verified recording/session date.",
                }
            else:
                recording_date = unknown_date("No verified recording/session date or usable release year was established.")
        else:
            recording_date = unknown_date("No verified recording/session date or dated release entry was found.")
        rec = {
            "id": mbid, "title": detail.get("title") or row.get("recording_name") or title,
            "disambiguation": detail.get("disambiguation"), "durationMs": detail.get("length"),
            "recordingDate": recording_date,
            "recordingDateCandidates": [],
            "earliestReleaseDate": unknown_date("Earliest historical issue is not established; MusicBrainz release-group dates are retained only as candidates."),
            "earliestReleaseCandidates": candidate_dates, "credits": credits, "works": works,
            "genres": [], "styles": [], "releases": releases, "identifiers": {"musicbrainz": mbid},
            "sources": sources, "reviewStatus": "needs_review" if row.get("_candidate_count", 1) > 1 else "unreviewed",
            "spotify": {"status": "lookup_pending"},
            "canonicalLookup": {"score": row.get("_lookup_score"), "candidateCount": row.get("_candidate_count", 1), "source": "MetaBrainz MusicBrainz Canonical Data"},
        }
        recordings[mbid] = rec
        generated.append(rec)
        print(f"  {len(credits)} credit rows; {len(works)} works; {len(releases)} release references", flush=True)

    if len(generated) != len(TARGETS):
        raise RuntimeError(f"Expected exactly {len(TARGETS)} recordings, got {len(generated)}")
    print("Resolving Spotify IDs in one batch request", flush=True)
    spotify = spotify_batch(session, generated)
    for rec in generated:
        rec["spotify"] = spotify[rec["id"]]
        print(f"  {rec['title']}: {rec['spotify']['status']}", flush=True)

    archive.update({
        "schemaVersion": max(archive.get("schemaVersion", 2), 3),
        "generatedAt": now(),
        "sourceDataset": "metabrainz-canonical-index-twenty-recording-test",
        "recordings": list(recordings.values()),
        "people": list(people.values()),
    })
    archive_path.write_text(json.dumps(archive, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Prepared a clean archive of exactly {len(generated)} recordings; {len(people)} linked people.", flush=True)


if __name__ == "__main__":
    main()
