-- Direct Spotify track links already recorded by MusicBrainz contributors.
--
-- MusicBrainz relationship type UUID:
--   7e41ef12-a124-4324-afdb-fdbae687a89c
-- This is the Recording -> URL "Free streaming" relationship. Spotify is
-- explicitly listed by MusicBrainz as an example for this relationship.
--
-- A returned URL is a strong candidate cross-reference, not an automatically
-- verified archive match. Validate title, credited artist, version and
-- duration before setting spotify.status = 'matched'.
--
-- Run against the full MusicBrainz core database imported into schema
-- "musicbrainz". No Spotify API request is made by this query.

SELECT
    recording_url.id AS musicbrainz_recording_url_relationship_id,
    l.id AS musicbrainz_link_id,
    lt.gid AS musicbrainz_link_type_mbid,
    u.gid AS musicbrainz_url_mbid,
    r.gid AS musicbrainz_recording_mbid,
    r.name AS musicbrainz_recording_title,
    u.url AS spotify_url,
    substring(u.url FROM '/track/([A-Za-z0-9]{22})') AS spotify_track_id,
    l.begin_date_year,
    l.begin_date_month,
    l.begin_date_day,
    l.end_date_year,
    l.end_date_month,
    l.end_date_day,
    'MusicBrainz recording-URL free-streaming relationship'::text AS evidence_type,
    'https://musicbrainz.org/recording/' || r.gid::text AS musicbrainz_source_url
FROM archive_staging.recording_seed AS seed
JOIN musicbrainz.recording AS r
  ON r.gid = seed.recording_mbid
JOIN musicbrainz.l_recording_url AS recording_url
  ON recording_url.entity0 = r.id
JOIN musicbrainz.url AS u
  ON u.id = recording_url.entity1
JOIN musicbrainz.link AS l
  ON l.id = recording_url.link
JOIN musicbrainz.link_type AS lt
  ON lt.id = l.link_type
WHERE lt.gid = '7e41ef12-a124-4324-afdb-fdbae687a89c'::uuid
  AND u.url ~* 'spotify\.com/(intl-[a-z]{2}/)?track/[A-Za-z0-9]{22}'
ORDER BY r.gid, u.url;
