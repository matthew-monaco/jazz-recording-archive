# Bulk MusicBrainz ingestion pipeline

## Decision

Use the official MusicBrainz **PostgreSQL full core dump**, not per-recording API calls, as the archive's principal metadata source.

Use the MIT-licensed [musicbrainz-database-setup](https://github.com/rafacm/musicbrainz-database-setup) CLI to download, checksum-verify, create the upstream schema and stream every core table into PostgreSQL with COPY FROM STDIN. Pin the importer to commit 2feec60638f371f1a2fbcd544df5a4db02c5f2f2 and the MusicBrainz Server SQL to v-2026-09-21.0 (schema sequence 31) for reproducibility.

This is an external dependency, not copied code. Its repository is MIT-licensed. The pinned importer commit predates schema 31, and its README still lists schema-sequence cross-checking as forthcoming; the wrapper in this repository therefore checks the dump's `SCHEMA_SEQUENCE` before import. On 2026-12-16, the GitHub Actions integration test successfully created the pinned schema-31 core schema, filtered the official combined sample fixture to tables defined by that schema, imported those tables, applied post-import constraints and indexes, queried recording/release/track/ISRC/recording-URL tables, and executed the Spotify-link SQL. The sample contained 2,970,954 recordings, 28,347 releases, 575,178 tracks, 652,718 ISRC rows and 175,205 recording-to-URL links. This establishes compatibility with the tested sample fixture, not yet with every table in the full production dump. The first full import therefore remains a guarded compatibility test against a fresh, empty database only. If it fails, stop and investigate or use the official MusicBrainz Server `admin/InitDb.pl` procedure rather than patching around unexplained errors. Re-review the dependency and update both pins deliberately when refreshing.

## Why this route

- MusicBrainz itself publishes full PostgreSQL dumps and documents Docker Compose as the recommended mirror setup. Its schema has recordings, works, releases, tracks, artists, instruments, places, events, URLs and relationship tables.
- The core dump contains the full relationship system, including recording-to-URL links. We can therefore query existing Spotify track links without making Spotify search requests.
- The import tool streams the dump into PostgreSQL; it does not make one web-service request per recording.
- The archive already has a PostgreSQL curation schema in database/schema.sql. Keep MusicBrainz's upstream tables in schema musicbrainz and the archive's curated tables in the normal application schema. Do not edit upstream MusicBrainz tables.

## Licensing boundary

Start with modules=core only. MusicBrainz's core database dump is CC0. The derived dump contains tags, ratings, annotations and search indexes and has different CC BY-NC-SA terms. Do not import or redistribute derived data until its specific use, attribution and share-alike treatment have been decided. The core import is sufficient for recording IDs, tracklists, durations, ISRCs, artist credits, works, release data, labels, catalogue numbers, URLs and core relationships.

The separate musicbrainz-database-setup software is MIT-licensed. The separate music_db_mb DuckDB repository was useful as an architecture reference but has no declared repository license, so its code is not reused here.

## Hardware and operating model

This is a local/database workload, not a GitHub Pages build step.

The importer project's current reference guide estimates:
- roughly 10–15 GB of core dump downloads;
- roughly 100–160 GB for the resulting PostgreSQL database after indexes;
- 8 GB for the PostgreSQL container and 16 GB total RAM recommended when running the client and database on one machine.

Check available disk before starting. GitHub-hosted runners are not the right place for this full import. Use Docker PostgreSQL 18 with a persistent volume. The pinned MusicBrainz schema-31 release requires PostgreSQL 18; the importer project's generic PostgreSQL 16+ statement is not sufficient for this specific upstream schema. Keep the dump files so the import is reproducible and resumable at the download stage.

The importer currently performs a full snapshot import. For a future snapshot, create a **fresh database** and import there; do not assume re-running run refreshes an existing database. The importer records imported archive names, and its normal end-to-end command does not expose the force-reimport option. Do not drop or overwrite the previous database until the new snapshot has passed validation.

## First import

Requirements: Docker, a PostgreSQL 18 instance, psql, Python 3.11+, uv/uvx, curl, and enough free disk for the dump and database.

1. Create a fresh PostgreSQL database and persistent Docker volume. Do not point the importer at the archive's production database unless it is intentionally the same database and the musicbrainz schema does not already exist.
2. Set MB_DATABASE_URL to the connection URL for that empty database.
3. From the repository root, run:

    export MB_DATABASE_URL='postgresql://postgres:YOUR_PASSWORD@localhost:5432/jazz_archive'
    export MB_WORKDIR="$HOME/musicbrainz-dumps"
    bash scripts/import_musicbrainz_core.sh

The script:
- checks that the target PostgreSQL server is version 18 or later before downloading the multi-gigabyte dump;
- resolves the current full-export snapshot;
- downloads the core archive with the import tool's SHA-256 verification;
- checks that SCHEMA_SEQUENCE is 31 before PostgreSQL schema creation/import;
- imports all core tables using the pinned upstream schema;
- refuses to run if a musicbrainz schema already exists.

After the core import, create the archive's own curation tables in the same database (or in a separate archive database, if preferred):

    psql "$MB_DATABASE_URL" -v ON_ERROR_STOP=1 -f database/schema.sql

The current schema uses the public/default schema for archive tables; MusicBrainz's tables live in musicbrainz, so the namespaces do not collide.

## What we can now extract in bulk

| Archive field | MusicBrainz source |
|---|---|
| Recording MBID, title, duration, ISRCs | recording, isrc |
| Release track appearances and positions | track → medium → release |
| Release date, country, label, catalogue number | release, release_country, release_label, label |
| Composer/lyricist candidates | recording → work; work → artist relationships |
| Performer and instrument candidates | recording-to-artist relationships and link attributes |
| Person life-date candidates | artist.begin_date_*, artist.end_date_* |
| Recording place/event clues | recording-to-place and recording-to-event relationships |
| Spotify track URL candidates | l_recording_url → link → link_type + url |

Important semantics:
- MusicBrainz recording artist credit is not the same as a complete session personnel list.
- Recording duration is useful identity evidence, not proof by itself.
- Recording-to-place/event relationships are evidence clues; they do not automatically prove a session date.
- Release dates, even a MusicBrainz first-release date, do not by themselves prove the earliest historical issue.
- A release's track appearances are obtained through track → medium → release; do not rely on the sparse l_recording_release table as the full appearance index.

## Spotify: extract existing links first

MusicBrainz defines Recording → URL relationship UUID 7e41ef12-a124-4324-afdb-fdbae687a89c as **Free streaming**, and explicitly names Spotify as an example. The relationship is represented in the core database by l_recording_url, link, link_type and url.

Run the query in database/queries/musicbrainz_spotify_recording_links.sql after import. It returns recording MBIDs and direct Spotify track IDs already linked by MusicBrainz contributors, plus the MusicBrainz relationship-row ID, link ID, link-type MBID and URL MBID needed to retain relationship-level provenance. Join those MBIDs to the archive and measure coverage before considering any API search.

Do not treat every returned link as an automatically confirmed archive match. Validate recording title, artist, version and duration, retain the MusicBrainz source relationship, and preserve ambiguous or conflicting candidates. Release-level Spotify album URLs are not track IDs and must not be assigned to every track on an album.

## Next implementation stages

1. Complete the local core import and capture snapshot date, schema sequence, replication sequence, row counts and database size.
2. Run the Spotify-link SQL and report direct-link coverage across all imported recordings and the current archive's 23 MBIDs.
3. Build bulk SQL exports for release appearances, recording/work links, composer/lyricist relationships, performer/instrument relationships, person life dates and place/event clues.
4. Crosswalk the Jazz Search MBID corpus offline against the full MusicBrainz database. Use Jazz Search for discovery candidates, not as the historical authority.
5. Write source assertions into the existing evidence model. Keep source values and conflicts; do not auto-promote session dates or original issue dates.
6. Only then add targeted historical sources for the gaps MusicBrainz cannot settle.

The validation workflow checks only the wrapper's syntax and preflight tests; it does **not** validate the third-party importer's compatibility with the full schema-31 dump. No site deployment or archive data changes are part of this PR.
