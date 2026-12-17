# Selective MusicBrainz core-dump extraction

## Purpose

The full MusicBrainz core importer remains available as a fallback. This is the preferred path for the current workstation: it creates a recording-scoped subset from the already-downloaded official core dump, without importing the full MusicBrainz database.

The extractor scans the compressed tar archive once, stages whichever of the selected schema-31 core TSV tables are present (only the recording table is mandatory), and refuses to proceed only if the required recording table is absent. Missing selected source tables are explicitly listed in the manifest and mark the extract as `partial`; they are never silently treated as complete. It then filters the staged rows by explicit recording MBIDs. Selected upstream rows are copied verbatim. The generated PostgreSQL schema uses upstream column names and order, represented as TEXT to avoid coercing or silently changing source values. This is a compact evidence extract, not a partial MusicBrainz mirror; upstream foreign keys are intentionally not installed.

## Inputs

- --archive-json src/data/archive.json reads recording MBIDs from the archive.
- Repeat --mbid-list path.txt for newline-delimited MBIDs; blank lines and # comments are ignored.
- --jazz-search-json-gz /path/to/jazz.json.gz reads recs[].i from the Jazz Search export.

The current 23-recording archive is the first validation scope. The `recording` table is required; selected core tables are staged when present and any genuinely missing core table is listed in the manifest. Derived and documentation-only tables are not expected. Jazz Search's larger corpus can then be used for broader candidate extraction. Its complete flag refers to completion of its discovered artist list, not the universe of jazz recordings.

## Extracted evidence

The selected closure includes source evidence from core tables. The documentation-only `l_instrument_recording` table is not shipped in the core dump; instrument evidence is retained where it appears as attributes on recording-to-artist links. Release-group context is derived through track → medium → release → release group. Missing source tables are reported in `manifest.json`; a `partial` status means that expected core-table evidence is unavailable and must not be interpreted as a negative result. The selected closure includes:

- recording identity, title, disambiguation, duration and ISRCs;
- artist credits, credited name components, artist identity, aliases, and life-date fields;
- recording-to-artist, recording-to-work, and work-to-artist relationships;
- relationship row IDs, link IDs, link-type MBIDs, relationship dates, typed attributes, creditable/text-attribute classifications, attribute credits, text values and attribute-type definitions;
- track → medium → release appearances, known- and unknown-country issue-date assertions, labels and catalogue numbers;
- release status/packaging, release-group primary type, medium format, and artist/work/event/place/area/instrument/label type vocabularies;
- direct recording URLs, including any MusicBrainz-linked Spotify track URLs;
- recording-to-place/event/area relationships when present; direct recording-to-instrument link tables are not shipped in the core dump.

Original numeric IDs and MBIDs are retained. One-hop recording-to-recording relationships and related recording identity rows are retained as context, not merged identities. The extraction does not recursively expand that graph.

## Evidence policy

MusicBrainz artist credits are not assumed to be complete session personnel. Recording-to-artist relationships and instrument attributes remain source assertions/candidates. Recording first-release-date and release dates are release evidence candidates, not recording/session dates or proof of earliest historical issue. Place/event relationship dates are not automatically promoted to recording dates. No automatic write to src/data/archive.json is performed.

## Output bundle

- manifest.json: snapshot identifier, schema and replication sequence, requested/matched/missing MBID counts, table row counts and evidence policy.
- requested_mbids.txt and missing_mbids.txt.
- One TSV per selected upstream table, containing original source rows.
- recording_scope.tsv: requested versus one-hop-related recording identity.
- schema.sql, indexes.sql and load.sh: create and load a separate musicbrainz_extract PostgreSQL schema.

The loader refuses to overwrite an existing musicbrainz_extract schema. It does not touch public or the website JSON. Inspect the manifest and missing-ID list before loading.

## Run

From the repository root in Ubuntu/WSL, run:

    python3 scripts/extract_musicbrainz_subset.py --archive /mnt/e/MusicBrainzDumps/20261216-002810/mbdump.tar.bz2 --archive-json src/data/archive.json --output /mnt/e/MusicBrainzDumps/20261216-002810/archive-extract

After the archive-only pilot has been reviewed, add the Jazz Search export:

    python3 scripts/extract_musicbrainz_subset.py --archive /mnt/e/MusicBrainzDumps/20261216-002810/mbdump.tar.bz2 --archive-json src/data/archive.json --jazz-search-json-gz /path/to/jazz-search/data/jazz.json.gz --output /mnt/e/MusicBrainzDumps/20261216-002810/jazz-extract

The output directory must be new or empty for a fresh run. If a prior run failed after staging, pass `--reuse-staging` to resume from the single retained `.mb-stage-*` directory inside the output directory; this skips archive decompression. It removes only recognized extractor-generated files left by a failed filtering attempt and refuses to touch unrecognized files. New staging runs persist schema, replication sequence, archive identity and table inventory in `stage_metadata.json`, which is checked automatically on resume. For the already-failed run for snapshot `20261216-002810`, no stage metadata was written, so supply its known replication sequence explicitly with `--replication-sequence 191282`. On success, staging is removed unless `--keep-staging` is supplied. The output bundle remains available for inspection and later loading.

To load the completed bundle, set MB_DATABASE_URL securely in the shell and run ./load.sh. Do not paste credentials into chat or commit them.

## Validation boundary

Automated tests use a synthetic schema-31 tar fixture with recording-to-artist relationships, typed relationship attributes and their credit/text mappings, track → medium → release appearances, unknown-country release dates, and event-to-place venue context. They also check UTF-8 decoding, MBID validation, required-recording-table rejection and sparse optional-table handling, schema-sequence rejection, source-row preservation, output schema/index generation, shell syntax and malformed-row handling. Selected source-table column maps are pinned to schema 31; the official dump inventory distinguishes core tables from derived and documentation-only tables. Tests do not claim to validate every row in the production dump. The first local run should use the 23-recording archive scope, and only after reviewing its manifest should we expand to Jazz Search's larger candidate set.
