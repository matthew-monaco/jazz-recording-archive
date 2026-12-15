# Twenty-recording canonical-dump dataset build

This workflow builds a clean archive of exactly twenty jazz recordings using the already-downloaded MetaBrainz canonical snapshot. It does not refresh or download the 2.3 GB source archive.

## Reusing the saved snapshot

The workflow downloads the GitHub Actions artifact named `canonical-musicbrainz-snapshot` from the prior successful snapshot run (default run ID: `49649532947`). The artifact is retained for 30 days from its upload. If it expires, the workflow will need a new snapshot download.

The canonical CSV is streamed from the compressed archive; it is not expanded into a giant in-memory object. It scans the approximately 32 million rows to find the requested title/artist pairs.

## Dataset contents

The 20 targets include the five previously tested canonical recordings plus fifteen more recordings across swing, vocal jazz, bebop, hard bop, cool jazz, modal jazz, avant-garde, fusion and contemporary jazz.

- Black Bottom Stomp — Jelly Roll Morton
- West End Blues — Louis Armstrong
- Ko-Ko — Duke Ellington
- Ornithology — Charlie Parker
- 'Round Midnight — Thelonious Monk
- Strange Fruit — Billie Holiday
- Sing, Sing, Sing — Benny Goodman
- A Night in Tunisia — Dizzy Gillespie
- Lullaby of Birdland — Sarah Vaughan
- Moanin' — Art Blakey
- Take Five — The Dave Brubeck Quartet
- So What — Miles Davis
- Giant Steps — John Coltrane
- Goodbye Pork Pie Hat — Charles Mingus
- Lonely Woman — Ornette Coleman
- Birdland — Weather Report
- I Know You Know — Esperanza Spalding
- Misty — Erroll Garner
- St. Thomas — Sonny Rollins
- How High the Moon — Ella Fitzgerald

If any target cannot be matched or the 20 selected MBIDs are not distinct, the workflow stops before modifying or publishing the archive.

## Enrichment work

After bulk discovery, the generator makes a bounded set of MusicBrainz requests for recording details, linked works and unique people, with MusicBrainz rate limiting. It then makes one batch MetaBrainz Spotify-ID lookup for all twenty recording MBIDs. These requests are still internet-dependent, but there is no per-title MusicBrainz search and no fresh canonical dump download.

Person biographies are looked up once per unique person so performer birth/death dates can be included where MusicBrainz has them. Session musicians are only credited where source relationships provide evidence; artist-credit is not treated as complete personnel.

Recording dates are estimated from the earliest known dated release entry only when a release year is available, and are clearly marked estimated rather than verified session dates. Release-group first-release dates remain candidates, not proven historical first issues.

## Replacement behavior

This generator intentionally writes a clean archive from the twenty generated recordings. It removes the original sixty-record artist-browse pilot entries and replaces the previous five-recording smoke-test data with their refreshed versions. The resulting archive should contain exactly twenty recordings and only people linked to those twenty recordings.

The older artist-browse, three-recording and five-recording workflows are left intact. No other workflows are deleted or disabled.

## Data source and limitations

The canonical dataset is a representative-version mapping, not a complete list of all distinct takes. It may group recordings that MusicBrainz considers mostly equivalent. We retain distinct selected MBIDs and source links, but canonical matching is still a discovery aid rather than proof that live versions, alternate takes or historical performances are interchangeable.

- [Canonical MusicBrainz data documentation](https://musicbrainz.org/doc/Canonical_MusicBrainz_data)
- [Official canonical dump directory](https://data.metabrainz.org/pub/musicbrainz/canonical_data/)


## Reusable canonical lookup index

The workflow now builds a compact SQLite index from the saved canonical snapshot on its first run and uploads it as the `canonical-recording-index` artifact (90-day retention). Leave the optional `index_run_id` input blank for that first run. On later runs, enter the run ID of the successful run that created the index; the workflow downloads and reuses it without scanning the full canonical dump again. Keep `snapshot_run_id` set to the snapshot used to build the index. The generator stores and checks both an index schema version and snapshot run ID, and refuses to query an index built from a different snapshot.

The first index build still reads the full snapshot once. Later runs skip that scan and only query the indexed title/artist pairs. MusicBrainz and Spotify enrichment requests still run for each build. The publishing step fetches and rebases onto the latest `main` before pushing, to avoid losing work if another commit lands during generation.
