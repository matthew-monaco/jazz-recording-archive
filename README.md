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


## Cloud-based MusicBrainz pilot

A small, manual GitHub Actions workflow creates a reviewable pilot artifact. It does not modify the live website or commit imported data automatically.

1. Open Actions.
2. Select Build MusicBrainz pilot dataset.
3. Choose Run workflow and confirm.
4. Open the completed run and download the musicbrainz-recording-pilot artifact.

The pilot queries a small set of representative jazz artists, deduplicates by MusicBrainz recording MBID, and preserves source links. The enriched artifact includes source-supplied birth/death dates and aliases for linked people where available, raw recording-person relationship rows, grouped personnel candidates, work-credit candidates, individual release editions, and linked release-group metadata. Release groups include MusicBrainz first-release dates, primary/secondary types, and source IDs where returned. Repeated work lookups and person lookups are cached during a run.

A source-attributed credit such as `[traditional]` is retained as a valid composer/lyricist candidate; it is not treated as an ordinary biographical person. Grouped instrument candidates include only relationships explicitly typed as instruments; other relationship types remain separate.

This remains a discovery/review artifact, not a curated discography. It intentionally does not claim that artist credits are complete session credits, that candidate personnel or work roles are definitive, that first-release dates are recording dates, or that a search sample is a comprehensive jazz dataset. MusicBrainz release-group first-release dates are source-reported dates within a release group, not independent proof of the earliest historical issue of a recording; linked release/release-group lists are also subject to API result limits. Date clues extracted from disambiguation text remain unverified. The workflow does not publish the artifact to the live website.

Person display convention for the website:
- Deceased: Name (YYYY–YYYY)
- Living: Name (YYYY-)
- Unknown birth/death year: omit the unknown year; never invent it.
