# Database generation architecture

## Current implementation boundary

The production website remains a static React application. Database generation is a separate ETL process. Generated candidate data is not published automatically.

## Stage 1: recording-centred validation pilot

The script scripts/build_recording_pilot.py starts with the 20 agreed title/artist seeds and uses MusicBrainz recording search rather than crawling every release by each artist. For each candidate it:

1. Searches for a recording using title and artist.
2. Scores exact title and artist-credit agreement and reports alternatives.
3. Fetches the selected recording with artist credits, ISRCs, release appearances, recording artist relationships and work relationships.
4. Fetches linked work records to retrieve composer, writer and lyricist relationships.
5. Retrieves person life dates in batches by MusicBrainz artist MBID.
6. Exports a schema-compatible candidate archive and a detailed matching report.

The pilot deliberately leaves recording/session dates unknown unless supported by evidence. Release dates are candidates, not proof of earliest historical issue. Spotify matching is separate.

The workflow writes only a GitHub Actions artifact. It does not modify src/data/archive.json, commit generated data, or deploy the website.

## Recording identity and fuzzy duration matching

Duration is a first-class comparison signal, but never a unique identifier. The helper
scripts/recording_identity.py compares durations with tolerant bands: up to 2 seconds
is very strong similarity, 3-5 seconds is plausible, 6-10 seconds is weak, and larger
differences are generally dissimilar. Preserve each source's raw duration rather than
overwriting it with a normalized value.

Duplicate review also considers title, shared ISRCs, performer overlap and recording
dates. A conflicting documented session date is evidence against merging. Similar
duration alone never authorizes a merge. The tool emits an explainable candidate
verdict and keeps automatic merging disabled.

The seed-matching stage must not choose one of several near-tied title/artist matches.
Such a seed remains unresolved until a specific historical recording is established
using session, original-release, personnel and other source evidence. A generic
title/artist query is not a historical identity.

## Stage 2: bulk snapshot feasibility and ETL

The long-term pipeline should use MusicBrainz JSON data dumps as its bulk source, with streaming decompression and joins between artist, release, recording and work entities. Jazz-search's tag list and artist-ranking method are retained for discovery, but release appearances and recording identity must remain distinct.

Before committing to a full dump implementation, benchmark the release dump's compressed download size, uncompressed stream throughput, temporary disk use, memory use, and elapsed runner time. Do not store full dumps or derived bulk indexes in Git history or ordinary Actions artifacts. If GitHub-hosted runners cannot handle the benchmark within their disk/time limits, move only the ETL compute to an inexpensive persistent worker/object-storage setup; keep the website and generated static data on GitHub Pages.

## Data principles

- Recording, work, release and track appearance are separate entities.
- Person identity is keyed by MusicBrainz MBID, not name.
- Every credit retains its role, instrument attributes, source record and review status.
- Artist credits are not treated as complete session personnel.
- A release date is not a recording/session date.
- A MusicBrainz first-release date is not proof of earliest historical issue.
- Conflicting assertions are retained rather than silently overwritten.
- Canonical MusicBrainz data is a candidate-discovery aid, not the authority for merging recording identities.
- Spotify matching is a separate, rate-limited enrichment stage with explicit matched, ambiguous, not-found, lookup-error and not-checked states.

## Later enrichment sources

Use MusicBrainz for core identifiers and relationships; DAHR, Library of Congress/National Jukebox, original label documentation and specialist discographies for historical session and issue evidence; authority files and Wikidata for carefully reconciled person-life-date gaps. Review reuse terms before storing data from any third-party source.
