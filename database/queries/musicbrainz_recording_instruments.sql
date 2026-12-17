-- Direct instrument-to-recording relationships.
-- These are distinct from instrument attributes attached to artist-recording
-- relationships; export both sources and retain their separate provenance.
-- IMPORTANT: l_instrument_recording is not included in the official core dump.
-- A core-only import therefore leaves this schema table empty. An empty export
-- is missing source coverage, not evidence that the recording has no instruments.
-- Instrument attributes on l_artist_recording remain available in the core dump.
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
    COALESCE((
        SELECT jsonb_agg(
            jsonb_build_object(
                'attribute_type_mbid', lat.gid,
                'attribute_name', lat.name,
                'credited_as', lac.credited_as,
                'text_value', lav.text_value
            ) ORDER BY lat.name
        )
        FROM musicbrainz.link_attribute AS la
        JOIN musicbrainz.link_attribute_type AS lat
          ON lat.id = la.attribute_type
        LEFT JOIN musicbrainz.link_attribute_credit AS lac
          ON lac.link = la.link AND lac.attribute_type = la.attribute_type
        LEFT JOIN musicbrainz.link_attribute_text_value AS lav
          ON lav.link = la.link AND lav.attribute_type = la.attribute_type
        WHERE la.link = l.id
    ), '[]'::jsonb) AS relationship_attributes,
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