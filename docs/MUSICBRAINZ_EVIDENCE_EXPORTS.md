# Bulk MusicBrainz evidence exports

Use the official MusicBrainz PostgreSQL schema and the existing bulk importer, then run
targeted SQL exports over a seed list of recording MBIDs. This reuses the upstream
relational model rather than rebuilding it in a custom database.

## Why not the alternative DuckDB importer?

The public afairless/music_db_mb project demonstrates a useful streaming TSV-to-DuckDB
pattern and imports many useful relationship tables. Its documented manifest does not
include link_attribute, however, so it cannot expose all typed relationship attributes
needed for performer/instrument interpretation. Its repository does not declare a
licence, so no code from it is copied. We reuse the general bulk-extraction idea only.

## Seed file and run

Create a UTF-8 text file or one-column CSV containing one MusicBrainz recording MBID per
line. A header named recording_mbid or mbid is accepted. The runner validates UUIDs,
removes duplicates and blank lines, and stages the identifiers in
archive_staging.recording_seed.

Requirements: Bash, Python 3, PostgreSQL client, and a database with the complete
MusicBrainz core schema imported into schema musicbrainz.

~~~bash
MB_DATABASE_URL='postgresql://...' bash scripts/export_musicbrainz_evidence.sh /path/to/recording-mbids.txt /path/to/evidence-export
~~~

The runner writes:

| CSV | Contents |
|---|---|
| musicbrainz_recording_seed_coverage.csv | Every requested MBID, including explicit not-found-in-snapshot results |
| musicbrainz_recording_core.csv | Recording identity, duration, artist credit, artist life-date candidates, ISRCs and MusicBrainz-calculated first-release-date candidate |
| musicbrainz_recording_performers.csv | Recording-to-artist relationship assertions, relationship type, dates, typed attributes, credited-as names and text values |
| musicbrainz_recording_instruments.csv | Direct instrument-to-recording relationships (the core dump omits this relationship table, so a core-only import leaves this export empty; this is not negative instrument evidence) |
| musicbrainz_recording_work_credits.csv | Recording-to-work links and work-to-artist role relationships |
| musicbrainz_recording_release_appearances.csv | Release track appearances with track and release artist credits, release-group type, country/date and core-derived MusicBrainz-calculated release first-date evidence, labels and catalogue numbers |
| musicbrainz_recording_session_context.csv | Event, place and area relationship clues |
| musicbrainz_spotify_recording_links.csv | Direct Spotify track URLs recorded in MusicBrainz |

The script does not modify the website's src/data/archive.json or curated records.

## Interpretation safeguards

1. An artist credit is not a full personnel list.
2. A recording-to-artist relationship is a source assertion; retain its type and attributes.
3. Direct instrument-to-recording relationships and instrument attributes on artist
   relationships are separate evidence paths. The official core dump does not include
   l_instrument_recording, so the direct-instrument CSV is expected to be empty after a
   core-only import; treat that as unavailable source coverage, not evidence of no
   instruments. The typed instrument attributes on l_artist_recording are included in
   the performers export. Do not infer a musician's instrument from unrelated release-level
   or artist-level credits.
4. A recording-to-work relationship does not identify composers by itself. Follow the
   work-to-artist link and retain the exact role (composer, lyricist, arranger, etc.).
5. A release date is not a recording date. The core and release-appearance exports derive
   MusicBrainz's calculated release and recording first-release-date candidates directly
   from core release-event, track and medium tables. They mirror the upstream calculations
   (including exclusion of withdrawn releases) without relying on derived materialized
   date tables, which are not populated by a core-dump import alone. These dates are useful
   candidates, not proof of the earliest historical issue. Earliest release is a historical
   conclusion, not simply the minimum date string in MusicBrainz.
6. Event/place relationships can support a session hypothesis but do not automatically
   establish a recording date or venue.
7. Preserve conflicting source assertions; do not auto-merge uncertain recording
   identities or promote unreviewed candidates.
8. The core dump is CC0. Do not silently add MusicBrainz derived data (tags, ratings,
   annotations, search indexes), which has separate CC BY-NC-SA terms.

## Validation boundary

The schema-31 sample-import workflow exercises the exports against an official sample
database. The recording and release first-release-date calculations are compared with
MusicBrainz's own materialized-table build functions after those tables are populated in
the disposable test database. The first full dump import remains a separate guarded
compatibility test. A successful sample import is not proof that every full-dump table or
every query here has been exercised.
