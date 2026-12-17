-- Explicitly report every seeded MBID, including identifiers absent from
-- this database snapshot. This prevents silent loss during bulk crosswalks.
SELECT
    seed.recording_mbid AS requested_recording_mbid,
    (r.id IS NOT NULL) AS found_in_musicbrainz_snapshot,
    r.gid AS matched_recording_mbid,
    r.name AS recording_title,
    r.comment AS recording_disambiguation,
    r.length AS recording_length_ms,
    CASE
        WHEN r.id IS NULL THEN 'not_found_in_snapshot'
        ELSE 'found'
    END AS lookup_status,
    CASE
        WHEN r.id IS NOT NULL
        THEN 'https://musicbrainz.org/recording/' || r.gid::text
        ELSE NULL
    END AS musicbrainz_source_url
FROM archive_staging.recording_seed AS seed
LEFT JOIN musicbrainz.recording AS r
  ON r.gid = seed.recording_mbid
ORDER BY seed.recording_mbid
