# Five-recording canonical-dump test

This workflow is separate from the older artist-browse and three-recording workflows.

## Discovery

- Downloads the latest dated archive from the official MetaBrainz canonical-data directory.
- Streams the zstd-compressed tar archive and scans `canonical_musicbrainz_data.csv`; it does not load the 23-million-row CSV into memory or rely on the failing Dataset Hoster lookup service.
- Selects exact normalized recording-title and artist-credit matches for five fixed test pairs:
  - Black Bottom Stomp — Jelly Roll Morton
  - West End Blues — Louis Armstrong
  - Ko-Ko — Duke Ellington
  - Ornithology — Charlie Parker
  - 'Round Midnight — Thelonious Monk
- If any target is missing or the five IDs are not distinct, the workflow stops without publishing.

## Enrichment and limits

- MusicBrainz recording lookups provide artist credits, recording relationships, work links and release references.
- Artist-credit is not treated as complete session personnel.
- Release-group first-release dates remain candidates, not verified earliest historical issues. Recording/session dates remain unknown unless separately evidenced.
- Spotify IDs are requested in one MetaBrainz batch lookup. A unique returned ID is matched; multiple IDs are ambiguous; successful empty results are not found; request/response failures are lookup errors.
- The canonical dataset is a representative-version mapping and can group versions that MusicBrainz considers mostly equivalent. It is not proof that alternate takes, live performances or historically distinct versions are interchangeable. The five selected recordings remain separate entries and the source MBIDs are retained.
- The workflow merges exactly five generated records into the existing archive, then commits and deploys. It does not modify or disable the older workflows.

## Data source

MetaBrainz canonical MusicBrainz data is CC0, supplied as zstd-compressed CSV and updated twice monthly. The generator discovers the latest dated snapshot from the official directory at runtime. See the [canonical data documentation](https://musicbrainz.org/doc/Canonical_MusicBrainz_data) and [download directory](https://data.metabrainz.org/pub/musicbrainz/canonical_data/).
