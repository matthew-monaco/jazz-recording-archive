-- One row per seeded MusicBrainz recording.
-- Input: archive_staging.recording_seed(recording_mbid).
-- Output is source evidence only; artist credit is not full session personnel.
--
-- MusicBrainz's recording_first_release_date and release_first_release_date
-- tables are derived and are not populated by the core dump importer. Rebuild
-- the same result directly from the shipped release-event, track and medium
-- tables for this seed set. This mirrors the upstream
-- get_release_first_release_date_rows() and
-- get_recording_first_release_date_rows() functions, including exclusion of
-- withdrawn releases (status 6), without requiring a full materialized-table
-- build across the database.

WITH seed_recordings AS (
    SELECT
        r.id,
        r.gid,
        r.name,
        r.comment,
        r.length,
        r.artist_credit
    FROM musicbrainz.recording AS r
    JOIN archive_staging.recording_seed AS seed
      ON seed.recording_mbid = r.gid
),
seed_releases AS (
    SELECT DISTINCT medium.release
    FROM seed_recordings AS seeded
    JOIN musicbrainz.track AS track
      ON track.recording = seeded.id
    JOIN musicbrainz.medium AS medium
      ON medium.id = track.medium
),
release_date_candidates AS (
    SELECT
        release_country.release,
        release_country.date_year AS year,
        release_country.date_month AS month,
        release_country.date_day AS day
    FROM musicbrainz.release_country AS release_country
    JOIN seed_releases AS seeded
      ON seeded.release = release_country.release
    WHERE release_country.date_year IS NOT NULL
       OR release_country.date_month IS NOT NULL
       OR release_country.date_day IS NOT NULL

    UNION ALL

    SELECT
        release_unknown_country.release,
        release_unknown_country.date_year AS year,
        release_unknown_country.date_month AS month,
        release_unknown_country.date_day AS day
    FROM musicbrainz.release_unknown_country AS release_unknown_country
    JOIN seed_releases AS seeded
      ON seeded.release = release_unknown_country.release
),
release_first_dates AS (
    SELECT DISTINCT ON (candidate.release)
        candidate.release,
        candidate.year,
        candidate.month,
        candidate.day
    FROM release_date_candidates AS candidate
    WHERE NOT EXISTS (
        SELECT 1
        FROM musicbrainz.release AS withdrawn
        WHERE withdrawn.id = candidate.release
          AND withdrawn.status = 6
    )
    ORDER BY
        candidate.release,
        candidate.year NULLS LAST,
        candidate.month NULLS LAST,
        candidate.day NULLS LAST
),
recording_first_dates AS (
    SELECT DISTINCT ON (track.recording)
        track.recording,
        release_date.year,
        release_date.month,
        release_date.day
    FROM seed_recordings AS seeded
    JOIN musicbrainz.track AS track
      ON track.recording = seeded.id
    JOIN musicbrainz.medium AS medium
      ON medium.id = track.medium
    JOIN release_first_dates AS release_date
      ON release_date.release = medium.release
    ORDER BY
        track.recording,
        release_date.year NULLS LAST,
        release_date.month NULLS LAST,
        release_date.day NULLS LAST
)
SELECT
    r.gid AS recording_mbid,
    r.name AS recording_title,
    r.comment AS recording_disambiguation,
    r.length AS recording_length_ms,
    rfr.year AS musicbrainz_calculated_first_release_year,
    rfr.month AS musicbrainz_calculated_first_release_month,
    rfr.day AS musicbrainz_calculated_first_release_day,
    ac.gid AS artist_credit_mbid,
    ac.name AS artist_credit_name,
    COALESCE((
        SELECT jsonb_agg(
            jsonb_build_object(
                'artist_mbid', a.gid,
                'artist_name', acn.name,
                'join_phrase', acn.join_phrase,
                'birth_year', a.begin_date_year,
                'birth_month', a.begin_date_month,
                'birth_day', a.begin_date_day,
                'death_year', a.end_date_year,
                'death_month', a.end_date_month,
                'death_day', a.end_date_day,
                'artist_disambiguation', a.comment
            ) ORDER BY acn.position
        )
        FROM musicbrainz.artist_credit_name AS acn
        JOIN musicbrainz.artist AS a ON a.id = acn.artist
        WHERE acn.artist_credit = ac.id
    ), '[]'::jsonb) AS credited_artists,
    COALESCE((
        SELECT string_agg(DISTINCT i.isrc, ';' ORDER BY i.isrc)
        FROM musicbrainz.isrc AS i
        WHERE i.recording = r.id
    ), '') AS isrcs,
    'https://musicbrainz.org/recording/' || r.gid::text AS musicbrainz_source_url
FROM seed_recordings AS r
JOIN musicbrainz.artist_credit AS ac
  ON ac.id = r.artist_credit
LEFT JOIN recording_first_dates AS rfr
  ON rfr.recording = r.id
ORDER BY r.gid
