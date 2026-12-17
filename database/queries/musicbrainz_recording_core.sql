-- One row per seeded MusicBrainz recording.
-- Input: archive_staging.recording_seed(recording_mbid).
-- Output is source evidence only; artist credit is not full session personnel.
SELECT
    r.gid AS recording_mbid,
    r.name AS recording_title,
    r.comment AS recording_disambiguation,
    r.length AS recording_length_ms,
    ac.gid AS artist_credit_mbid,
    ac.name AS artist_credit_name,
    COALESCE(
        jsonb_agg(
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
        ) FILTER (WHERE acn.artist IS NOT NULL),
        '[]'::jsonb
    ) AS credited_artists,
    COALESCE(string_agg(DISTINCT i.isrc, ';' ORDER BY i.isrc), '') AS isrcs,
    'https://musicbrainz.org/recording/' || r.gid::text AS musicbrainz_source_url
FROM musicbrainz.recording AS r
JOIN archive_staging.recording_seed AS seed
  ON seed.recording_mbid = r.gid
JOIN musicbrainz.artist_credit AS ac
  ON ac.id = r.artist_credit
LEFT JOIN musicbrainz.artist_credit_name AS acn
  ON acn.artist_credit = ac.id
LEFT JOIN musicbrainz.artist AS a
  ON a.id = acn.artist
LEFT JOIN musicbrainz.isrc AS i
  ON i.recording = r.id
GROUP BY r.id, r.gid, r.name, r.comment, r.length, ac.gid, ac.name