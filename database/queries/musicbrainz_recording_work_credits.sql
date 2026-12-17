-- Recording -> work -> artist/work relationship graph.
-- Do not collapse role names: composer, lyricist, arranger and other
-- relationship types remain separately reviewable.
SELECT
    r.gid AS recording_mbid,
    r.name AS recording_title,
    lrw.id AS recording_work_relationship_row_id,
    lrw.link AS recording_work_link_id,
    lrw_type.gid AS recording_work_relationship_type_mbid,
    lrw_type.name AS recording_work_relationship_type,
    w.gid AS work_mbid,
    w.name AS work_title,
    w.comment AS work_disambiguation,
    aw.id AS artist_work_relationship_row_id,
    aw.link AS artist_work_link_id,
    aw_type.gid AS artist_work_relationship_type_mbid,
    aw_type.name AS artist_work_role,
    a.gid AS credited_artist_mbid,
    a.name AS credited_artist_name,
    a.comment AS artist_disambiguation,
    a.begin_date_year AS birth_year,
    a.begin_date_month AS birth_month,
    a.begin_date_day AS birth_day,
    a.end_date_year AS death_year,
    a.end_date_month AS death_month,
    a.end_date_day AS death_day,
    NULLIF(aw.entity0_credit, '') AS credited_as,
    'https://musicbrainz.org/recording/' || r.gid::text AS musicbrainz_source_url,
    'https://musicbrainz.org/work/' || w.gid::text AS work_source_url
FROM archive_staging.recording_seed AS seed
JOIN musicbrainz.recording AS r
  ON r.gid = seed.recording_mbid
JOIN musicbrainz.l_recording_work AS lrw
  ON lrw.entity0 = r.id
JOIN musicbrainz.work AS w
  ON w.id = lrw.entity1
JOIN musicbrainz.link AS lrw_link
  ON lrw_link.id = lrw.link
JOIN musicbrainz.link_type AS lrw_type
  ON lrw_type.id = lrw_link.link_type
LEFT JOIN musicbrainz.l_artist_work AS aw
  ON aw.entity1 = w.id
LEFT JOIN musicbrainz.artist AS a
  ON a.id = aw.entity0
LEFT JOIN musicbrainz.link AS aw_link
  ON aw_link.id = aw.link
LEFT JOIN musicbrainz.link_type AS aw_type
  ON aw_type.id = aw_link.link_type
ORDER BY r.gid, w.name, aw_type.name NULLS FIRST, a.name NULLS FIRST, aw.id NULLS FIRST