-- Recording-to-artist relationship assertions, including typed attributes.
-- A relationship row is not proof that the person is audible on every release
-- appearance; retain its relationship type, attributes and source identifiers.
SELECT
    r.gid AS recording_mbid,
    r.name AS recording_title,
    lar.id AS musicbrainz_relationship_row_id,
    l.id AS musicbrainz_link_id,
    lt.gid AS relationship_type_mbid,
    lt.name AS relationship_type,
    a.gid AS artist_mbid,
    a.name AS artist_name,
    a.comment AS artist_disambiguation,
    a.begin_date_year AS birth_year,
    a.begin_date_month AS birth_month,
    a.begin_date_day AS birth_day,
    a.end_date_year AS death_year,
    a.end_date_month AS death_month,
    a.end_date_day AS death_day,
    NULLIF(lar.entity0_credit, '') AS credited_as,
    l.begin_date_year AS relationship_begin_year,
    l.begin_date_month AS relationship_begin_month,
    l.begin_date_day AS relationship_begin_day,
    l.end_date_year AS relationship_end_year,
    l.end_date_month AS relationship_end_month,
    l.end_date_day AS relationship_end_day,
    COALESCE(
        jsonb_agg(
            jsonb_build_object(
                'attribute_type_mbid', lat.gid,
                'attribute_name', lat.name,
                'credited_as', lac.credited_as,
                'text_value', (
                    SELECT lav.text_value
                    FROM musicbrainz.link_attribute_text_value AS lav
                    WHERE lav.link = la.link
                      AND lav.attribute_type = la.attribute_type
                )
            ) ORDER BY lat.name
        ) FILTER (WHERE lat.id IS NOT NULL),
        '[]'::jsonb
    ) AS relationship_attributes,
    'https://musicbrainz.org/recording/' || r.gid::text AS musicbrainz_source_url
FROM archive_staging.recording_seed AS seed
JOIN musicbrainz.recording AS r
  ON r.gid = seed.recording_mbid
JOIN musicbrainz.l_artist_recording AS lar
  ON lar.entity1 = r.id
JOIN musicbrainz.artist AS a
  ON a.id = lar.entity0
JOIN musicbrainz.link AS l
  ON l.id = lar.link
JOIN musicbrainz.link_type AS lt
  ON lt.id = l.link_type
LEFT JOIN musicbrainz.link_attribute AS la
  ON la.link = l.id
LEFT JOIN musicbrainz.link_attribute_type AS lat
  ON lat.id = la.attribute_type
LEFT JOIN musicbrainz.link_attribute_credit AS lac
  ON lac.link = la.link
 AND lac.attribute_type = la.attribute_type
GROUP BY
    r.gid, r.name, lar.id, l.id, lt.gid, lt.name, a.gid, a.name, a.comment,
    a.begin_date_year, a.begin_date_month, a.begin_date_day,
    a.end_date_year, a.end_date_month, a.end_date_day, lar.entity0_credit,
    l.begin_date_year, l.begin_date_month, l.begin_date_day,
    l.end_date_year, l.end_date_month, l.end_date_day
ORDER BY r.gid, a.name, lt.name, lar.id