# Direct Spotify matching pilot

This workflow updates the existing 20-recording archive in place. It does not add recordings or replace the MusicBrainz-derived metadata and credits.

## Matching process

1. Reuse an ISRC already stored on the recording, or request ISRCs from the MusicBrainz recording endpoint.
2. Search Spotify directly with exact ISRC queries first.
3. Search using structured track + artist queries, then broader title/artist and title/album/artist queries.
4. Compare normalized title, credited artist names, known release titles, duration, and live/alternate-version markers.
5. Automatically accept only an exact ISRC match, or an exact title + artist + known release match. Other plausible candidates are retained for manual review.
6. Mark a recording `not_found_on_spotify` only after successful searches return no acceptable candidates. API/authentication/rate-limit failures are `lookup_error`.

The matcher stores Spotify track IDs and matching evidence only; it does not persist Spotify track names or artwork. Candidate IDs, scores, match method, evidence, query count, market, and checked time are saved to the archive.

## GitHub Actions setup

Add these repository Actions secrets:

- `SPOTIFY_CLIENT_ID`
- `SPOTIFY_CLIENT_SECRET`

They are the Spotify application credentials used by the separate jazz-search project, but GitHub secrets are repository-scoped and must be added to this repository as well.

Then run **Actions → Match the twenty archive recordings directly to Spotify → Run workflow**.

The workflow checks that the archive still contains exactly 20 recordings, validates Python and the Vite/TypeScript build, runs matching, commits the updated `src/data/archive.json`, and triggers the Pages deployment.

## Manual review

A confident match gets the Play button. Ambiguous results are not auto-played; candidate links and scoring evidence appear in the expanded metadata panel. Search failures remain retryable and are never presented as confirmed no-match results.
