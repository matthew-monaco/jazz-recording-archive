# Five-recording canonical MusicBrainz smoke test

This is a new, separate workflow. It does not replace or disable the artist-browse, evidence-validation, or earlier three-recording workflows.

## What it tests

1. Sends all five artist/title pairs in one request to MetaBrainz's MusicBrainz Canonical Data lookup service. That service is backed by the canonical MusicBrainz dataset.
2. Requires exact normalized artist-credit and recording-title matches and five distinct recording MBIDs.
3. Uses the selected MBIDs for a small number of MusicBrainz recording lookups to retrieve recording-level artist credits, relationships, works, and release references.
4. Resolves Spotify IDs in one MetaBrainz batch request. One ID is a match; multiple IDs are marked ambiguous; an empty result is not found; request errors remain lookup errors.
5. Merges exactly five test recordings into `src/data/archive.json`, commits, and starts the existing Pages deployment workflow.

## Five test targets

- Black Bottom Stomp — Jelly Roll Morton
- West End Blues — Louis Armstrong
- Ko-Ko — Duke Ellington
- Ornithology — Charlie Parker
- 'Round Midnight — Thelonious Monk

## Important limitations

This is a canonical-dataset-index smoke test, not yet a full offline dump importer. It uses the hosted canonical lookup index for one batched discovery operation, then uses a small number of MBID-based MusicBrainz lookups for recording-level relationships. This is deliberately lighter than downloading the full JSON release dump, which was about 21 GB compressed in the 12 December 2026 snapshot. The canonical mapping is a candidate-selection aid: it must not be used to merge genuinely different live performances, alternate takes, or other distinct recordings.

The canonical index does not supply full session personnel, composer/lyricist relationships, birth/death dates, or verified recording/first-issue dates. Those fields remain absent or unknown unless supported by the recording-level response. Recording artist-credit is not treated as a complete personnel list. Work links are retained, but this test does not perform a separate lookup for every work.

The workflow updates the site only after all five targets resolve to five distinct recording MBIDs and the generator completes. The previous dataset is otherwise left untouched.
