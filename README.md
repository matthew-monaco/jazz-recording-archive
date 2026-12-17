# Jazz Recording Archive

A metadata-first, recording-level jazz archive. Initial milestone: 5,000–10,000 recordings. Spotify matching/playback is deferred until the historical metadata pipeline is reliable.

## Principles
- Broad jazz scope: mainstream jazz and associated genres, earliest recordings to today.
- Canonical unit: distinct recording, not album track listing.
- One composition can have many recordings; one recording can appear on many releases.
- Preserve MusicBrainz/Discogs IDs and source assertions.
- Keep recording date and earliest known release date separate, with precision, confidence and provenance.
- Store people once, including birth/death dates and external IDs, to distinguish namesakes.
- Support person A AND person B searches.
- Do not use the paid Tom Lord Jazz Discography resource.
- Spotify matching is a later phase.

## Stack
React + TypeScript + Vite; GitHub Pages; PostgreSQL for ingestion/curation; JSON exports for the static site; Python for data processing.

GitHub Pages cannot run PostgreSQL or Python. Process data separately and publish curated JSON.

## Quick start
Requires Node.js 20+.

```bash
npm install
npm run dev
```

The Vite base path is configured for `/jazz-recording-archive/` in `vite.config.ts`. Change it if the repository name changes.

## Database
Create a PostgreSQL database and run:

```bash
psql "$DATABASE_URL" -f database/schema.sql
```

## Sources and licensing
MusicBrainz:
- https://musicbrainz.org/doc/MusicBrainz_Database
- https://musicbrainz.org/doc/MusicBrainz_Database/Download
- https://musicbrainz.org/doc/MusicBrainz_API

Discogs:
- https://www.discogs.com/data/
- https://www.discogs.com/developers

Review current licences, attribution and terms before redistribution. Do not assume all fields or datasets have identical permissions. Preserve source provenance. The scripts are pilot/staging tools, not a complete historical reconciliation engine.

## Date policy
Each date stores display value, start/end when known, precision (`day`, `month`, `year`, `decade`, `range`, `unknown`), status (`documented`, `estimated`, `unknown`), confidence (`high`, `medium`, `low`, `unknown`) and source IDs. Never use a reissue date as the original release date just because it is easier to find. Earliest release is a research conclusion and may remain unknown or disputed.

## First milestone
1. Load a bounded MusicBrainz pilot.
2. Enrich/cross-check with Discogs where permitted.
3. Identify jazz and associated recordings without restricting to one era.
4. Deduplicate conservatively.
5. Curate 5,000–10,000 recordings.
6. Export JSON and test multi-person AND searches.
7. Only then begin Spotify matching.


## Cloud-based MusicBrainz artist-browse import

A manual GitHub Actions workflow collects recordings by confirmed MusicBrainz artist identity. It uses paginated browse requests (up to 100 recordings per page), rather than searching for a small number of tracks and then making a separate detail request for every recording.

1. Open Actions.
2. Select **Build MusicBrainz artist-browse dataset**.
3. Choose **Run workflow** and confirm.
4. Open the completed run and download the **musicbrainz-artist-browse** artifact.

The importer resolves each artist name to one exact MusicBrainz artist name. If the result is ambiguous or has no exact match, it records the candidates for review and skips that artist rather than guessing. It browses recordings by artist MBID, then browses releases both by release-level artist credit and by track-level artist credit (`track_artist`) so appearances on various-artists releases can be found. Recordings, releases, and release groups are deduplicated by their MusicBrainz IDs. Release track appearances retain the medium and track position. Progress is checkpointed after each artist.

To reduce run time and API load, this first artist-browse pass makes **no per-recording detail lookups and no per-person or per-work biography lookups**. Person life dates and detailed composer/lyricist role enrichment are deliberately deferred to a later cached enrichment pass. MusicBrainz requests remain rate-limited to about one per second, as required by its API policy.

The artist-centric import is not a strict jazz-tag filter: it collects MusicBrainz-linked recordings for the selected artists, and genre/scope review remains a separate step. Artist credits are not complete session-musician credits. Recording dates remain unknown unless separately verified. MusicBrainz first-release dates are source assertions, not independent proof of the earliest historical issue. A source-attributed credit such as `[traditional]` remains a valid candidate credit and is not treated as an ordinary biographical person.

The workflow creates a review artifact only. It does not modify the live website or commit imported data automatically.

Person display convention for the website:
- Deceased: Name (YYYY–YYYY)
- Living: Name (YYYY-)
- Unknown birth/death year: omit the unknown year; never invent it.

## Website search and dataset publishing

The website reads its recording/person index from `src/data/archive.json`. The current search UI supports free-text search across titles, people/aliases, works, releases and instruments; person filters use Boolean AND, OR and NOT; instrument filtering; and recording-year filtering when verified recording dates exist.

To populate or refresh the website from an existing Actions artifact:

1. Open Actions and select **Publish MusicBrainz dataset to website**.
2. Leave the artifact name as `musicbrainz-recording-pilot` to publish the earlier 60-record enriched pilot, or choose `musicbrainz-artist-browse` after the artist-first run has finished.
3. Run the workflow. It downloads the most recent unexpired artifact with that name, converts it to the website schema, and commits `src/data/archive.json`. The Pages deployment then updates the site.

Imported data is a working research sample, not a curated discography. Candidate personnel and composer/lyricist credits are labelled as unreviewed; recording dates and historically earliest releases remain unknown unless independently verified. Release-group first-release dates are shown only as source-reported candidates.

## Bulk MusicBrainz evidence extraction

The full MusicBrainz core database is the bulk source; recording-level exports are
implemented in [docs/MUSICBRAINZ_EVIDENCE_EXPORTS.md](docs/MUSICBRAINZ_EVIDENCE_EXPORTS.md).
The SQL exports cover recording identity, recording-to-artist relationships and typed
attributes, direct instrument links, recording-to-work and work-author roles, release
track appearances, event/place/area clues, and direct Spotify track URLs.

The exports are seeded by recording MBID and preserve MusicBrainz relationship IDs,
types, attributes and source URLs. They produce candidate source evidence only; they do
not automatically establish complete personnel, recording dates or earliest historical
release dates. The schema-31 sample-import workflow also exercises all export queries
against the official sample database.
