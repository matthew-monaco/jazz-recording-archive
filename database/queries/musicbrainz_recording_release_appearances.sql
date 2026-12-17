-- Release/track appearances for seeded recordings.
-- Each row is a particular track appearance and country/date assertion.
-- Release dates are not recording dates and do not by themselves establish
-- the earliest historical issue.
--
-- release_first_release_date is derived and is not populated by a core-dump
-- import. Reconstruct the official calculation from core release-event rows
-- for releases containing the seeded recordings, excluding withdrawn releases.
WITH seed_releases AS (
    SELECT DISTINCT medium.release
    FROM archive_staging.recording_seed AS seed
    JOIN musicbrainz.recording AS seeded_recording
      ON seeded_recording.gid = seed.recording_mbid
    JOIN musicbrainz.track AS seeded_track
      ON seeded_track.recording = seeded_recording.id
    JOIN musicbrainz.medium AS medium
      ON medium.id = seeded_track.medium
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
)
SELECT
    r.gid AS recording_mbid,
    r.name AS recording_title,
    t.gid AS track_mbid,
    t.position AS track_position,
    t.number AS track_number,
    t.name AS track_title_as_issued,
    t.length AS track_length_ms,
    m.position AS medium_position,
    m.name AS medium_name,
    rel.gid AS release_mbid,
    rel.name AS release_title,
    rel.barcode AS release_barcode,
    rg.gid AS release_group_mbid,
    rg.name AS release_group_title,
    rgpt.name AS release_group_primary_type,
    rfd.year AS musicbrainz_release_first_release_year,
    rfd.month AS musicbrainz_release_first_release_month,
    rfd.day AS musicbrainz_release_first_release_day,
    date_assertion.date_year AS release_date_year,
    date_assertion.date_month AS release_date_month,
    date_assertion.date_day AS release_date_day,
    date_assertion.date_source_table,
    country.gid AS country_mbid,
    country.name AS country_name,
    lab.gid AS label_mbid,
    lab.name AS label_name,
    rl.catalog_number,
    ac.name AS release_artist_credit,
    track_ac.name AS track_artist_credit,
    'https://musicbrainz.org/release/' || rel.gid::text AS musicbrainz_release_url,
    'https://musicbrainz.org/recording/' || r.gid::text AS musicbrainz_recording_url
FROM archive_staging.recording_seed AS seed
JOIN musicbrainz.recording AS r
  ON r.gid = seed.recording_mbid
JOIN musicbrainz.track AS t
  ON t.recording = r.id
JOIN musicbrainz.medium AS m
  ON m.id = t.medium
JOIN musicbrainz.release AS rel
  ON rel.id = m.release
JOIN musicbrainz.release_group AS rg
  ON rg.id = rel.release_group
LEFT JOIN musicbrainz.release_group_primary_type AS rgpt
  ON rgpt.id = rg.type
LEFT JOIN release_first_dates AS rfd
  ON rfd.release = rel.id
LEFT JOIN musicbrainz.artist_credit AS ac
  ON ac.id = rel.artist_credit
LEFT JOIN musicbrainz.artist_credit AS track_ac
  ON track_ac.id = t.artist_credit
LEFT JOIN LATERAL (
    SELECT rc.date_year, rc.date_month, rc.date_day,
           'release_country'::text AS date_source_table, rc.country AS country_id
    FROM musicbrainz.release_country AS rc
    WHERE rc.release = rel.id
    UNION ALL
    SELECT ruc.date_year, ruc.date_month, ruc.date_day,
           'release_unknown_country'::text AS date_source_table,
           NULL::integer AS country_id
    FROM musicbrainz.release_unknown_country AS ruc
    WHERE ruc.release = rel.id
) AS date_assertion ON TRUE
LEFT JOIN musicbrainz.country_area AS ca
  ON ca.area = date_assertion.country_id
LEFT JOIN musicbrainz.area AS country
  ON country.id = ca.area
LEFT JOIN musicbrainz.release_label AS rl
  ON rl.release = rel.id
LEFT JOIN musicbrainz.label AS lab
  ON lab.id = rl.label
ORDER BY r.gid, rel.name, m.position, t.position, date_assertion.date_year NULLS LAST