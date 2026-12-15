# Five-recording metadata enrichment

This follow-up workflow enriches the five canonical test recordings already present in `src/data/archive.json`. It does not download or scan the canonical 2.2 GB snapshot.

It queries MusicBrainz work relationships for composer and lyricist credits, retrieves life dates for newly linked people, and preserves those relationships as unreviewed candidate credits. It also exposes the existing MetaBrainz Spotify candidate order (highest matching score first).

**Important date distinction:** MusicBrainz work `first-release-date` is not a composition date. The archive therefore keeps the composition date as unknown unless a separate source documents it. It does not convert first release into composition date.

The workflow processes exactly the five records marked with `canonicalLookup`, updates the archive, commits it, and triggers the Pages deployment. It does not change the older artist-browse workflow.
