# Three-recording end-to-end smoke test

This is intentionally separate from the broader evidence generator and the artist-browse workflow.

- Exactly three targets: “Black Bottom Stomp” (Jelly Roll Morton), “West End Blues” (Louis Armstrong), and “Ko-Ko” (Duke Ellington).
- MusicBrainz is used for recording identity, artist credits, recording relationships, work links and release entries.
- Person life dates are taken from MusicBrainz artist records where supplied.
- Recording date and historically earliest issue remain unknown unless independently established; MusicBrainz release-group dates are candidates only.
- Spotify IDs are requested from MetaBrainz's ListenBrainz Dataset Hoster `spotify-id-from-mbid` endpoint using one JSON POST containing all three MusicBrainz recording MBIDs. The generator does not call Spotify's search API and does not require Spotify developer credentials.
- Exactly one returned Spotify ID is stored as matched. Multiple IDs are marked ambiguous and none is selected automatically. An empty successful result is marked not found; request/response errors are marked lookup_error.
- The script merges these three records into the existing archive; it does not replace existing recordings.
- The workflow commits the archive and starts the Pages deployment.
- No more than these three targets are added by this workflow.
