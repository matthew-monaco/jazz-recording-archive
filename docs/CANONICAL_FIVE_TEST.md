# Five-recording canonical-dump test

This workflow is separate from the older artist-browse and three-recording workflows.

## Two-job, reusable snapshot workflow

1. The `download-snapshot` job discovers and downloads the latest dated official MetaBrainz canonical snapshot.
2. It uploads the original compressed archive as the `canonical-musicbrainz-snapshot` GitHub Actions artifact with 30-day retention and no additional compression.
3. The `generate-and-publish` job downloads that artifact, streams the CSV, enriches the five selected recordings, performs one batch Spotify-ID lookup, and publishes only if all five distinct recordings are resolved.

If generation fails, use **Re-run failed jobs** on the same workflow run. GitHub Actions keeps the successful download job and its artifact, so the generator job can be retried without downloading the 2.22 GB source archive from MetaBrainz again. The artifact still has to be transferred from GitHub to the processing runner.

## Test recordings

- Black Bottom Stomp — Jelly Roll Morton
- West End Blues — Louis Armstrong
- Ko-Ko — Duke Ellington
- Ornithology — Charlie Parker
- 'Round Midnight — Thelonious Monk

If any target is missing or the five IDs are not distinct, the workflow stops without publishing.

## Enrichment and limits

- MusicBrainz recording lookups provide artist credits, recording relationships, work links and release references.
- Artist-credit is not treated as complete session personnel.
- Release-group first-release dates remain candidates, not verified earliest historical issues. Recording/session dates remain unknown unless separately evidenced.
- Spotify IDs are requested in one MetaBrainz batch lookup. A unique returned ID is matched; multiple IDs are ambiguous; successful empty results are not found; request/response failures are lookup errors.
- The canonical dataset is a representative-version mapping and can group versions that MusicBrainz considers mostly equivalent. It is not proof that alternate takes, live performances or historically distinct versions are interchangeable. The five selected recordings remain separate entries and the source MBIDs are retained.
- The workflow merges exactly five generated records into the existing archive, then commits and deploys. It does not modify or disable the older workflows.

## Data source

MetaBrainz canonical MusicBrainz data is CC0, supplied as zstd-compressed CSV and updated twice monthly. See the [canonical data documentation](https://musicbrainz.org/doc/Canonical_MusicBrainz_data) and [download directory](https://data.metabrainz.org/pub/musicbrainz/canonical_data/).
