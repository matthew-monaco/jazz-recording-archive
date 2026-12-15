# Three-recording end-to-end smoke test

This is intentionally separate from the broader evidence generator and the artist-browse workflow.

- Exactly three targets: “Black Bottom Stomp” (Jelly Roll Morton), “West End Blues” (Louis Armstrong), and “Ko-Ko” (Duke Ellington).
- MusicBrainz is used for recording identity, artist credits, recording relationships, work links and release entries.
- Person life dates are taken from MusicBrainz artist records where supplied.
- Recording date and historically earliest issue remain unknown unless independently established; MusicBrainz release-group dates are candidates only.
- Spotify strict match uses exact normalized title and artist with a 10-second duration tolerance when duration is available. Ambiguous/no exact match is labelled not found. API failures fail the job rather than masquerading as not found.
- The script merges these three records into the existing archive; it does not replace existing recordings.
- The workflow commits the archive and starts the Pages deployment.
- No more than these three targets are added by this workflow.
