-- Direct instrument-to-recording relationships.
-- These are distinct from instrument attributes attached to artist-recording
-- relationships; export both sources and retain their separate provenance.
SELECT
    r.gid AS recording_mbid,
    r.name AS recording_title,
    lir.id AS musicbrainz_relationship_row_id,
    l.id AS musicbrainz_link_id,
    lt.gid AS relationship_type_mbid,
    lt.name AS relationship_type,
    i.gid AS instrument_mbid,
    i.name AS instrument_name,
    i.comment AS instrument_disambiguation,
    NULLIF(lir.entity0_credit, '') AS instrument_credited_as,
    l.begin_date_year AS relationship_begin_year,
    l.begin_date_month AS relationship_begin_month,
    l.begin_date_day AS relationship_begin_day,
    l.end_date_year AS relationship_end_year,
    l.end_date_month AS relationship_end_month,
    l.end_date_day AS relationship_end_day,
    'https://musicbrainz.org/recording/' || r.gid::text AS musicbrainz_source_url
FROM archive_staging.recording_seed AS seed
JOIN musicbrainz.recording AS r
  ON r.gid = seed.recording_mbid
JOIN musicbrainz.l_instrument_recording AS lir
  ON lir.entity1 = r.id
JOIN musicbrainz.instrument AS i
  ON i.id = lir.entity0
JOIN musicbrainz.link AS l
  ON l.id = lir.link
JOIN musicbrainz.link_type AS lt
  ON lt.id = l.link_type
ORDER BY r.gid, i.name, lir.id