-- One row per seeded MusicBrainz recording.
-- Input: archive_staging.recording_seed(recording_mbid).
-- Output is source evidence only; artist credit is not full session personnel.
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
FROM musicbrainz.recording AS r
JOIN archive_staging.recording_seed AS seed
  ON seed.recording_mbid = r.gid
JOIN musicbrainz.artist_credit AS ac
  ON ac.id = r.artist_credit
LEFT JOIN musicbrainz.recording_first_release_date AS rfr
  ON rfr.recording = r.id
ORDER BY r.gid
