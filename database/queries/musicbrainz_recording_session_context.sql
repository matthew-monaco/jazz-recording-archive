-- Event, place and area relationships that may provide session context.
-- An event date or venue relationship is evidence, not automatic proof of
-- the recording date. Preserve the source entity and relationship identifiers.
SELECT
    r.gid AS recording_mbid,
    r.name AS recording_title,
    'event'::text AS context_entity_type,
    e.gid AS context_entity_mbid,
    e.name AS context_entity_name,
    e.comment AS context_disambiguation,
    e.begin_date_year AS context_begin_year,
    e.begin_date_month AS context_begin_month,
    e.begin_date_day AS context_begin_day,
    e.end_date_year AS context_end_year,
    e.end_date_month AS context_end_month,
    e.end_date_day AS context_end_day,
    ler.id AS musicbrainz_relationship_row_id,
    l.id AS musicbrainz_link_id,
    lt.gid AS relationship_type_mbid,
    lt.name AS relationship_type,
    'https://musicbrainz.org/event/' || e.gid::text AS context_source_url,
    'https://musicbrainz.org/recording/' || r.gid::text AS recording_source_url
FROM archive_staging.recording_seed AS seed
JOIN musicbrainz.recording AS r ON r.gid = seed.recording_mbid
JOIN musicbrainz.l_event_recording AS ler ON ler.entity1 = r.id
JOIN musicbrainz.event AS e ON e.id = ler.entity0
JOIN musicbrainz.link AS l ON l.id = ler.link
JOIN musicbrainz.link_type AS lt ON lt.id = l.link_type

UNION ALL

SELECT
    r.gid,
    r.name,
    'place'::text,
    p.gid,
    p.name,
    p.comment,
    p.begin_date_year,
    p.begin_date_month,
    p.begin_date_day,
    p.end_date_year,
    p.end_date_month,
    p.end_date_day,
    lpr.id,
    l.id,
    lt.gid,
    lt.name,
    'https://musicbrainz.org/place/' || p.gid::text,
    'https://musicbrainz.org/recording/' || r.gid::text
FROM archive_staging.recording_seed AS seed
JOIN musicbrainz.recording AS r ON r.gid = seed.recording_mbid
JOIN musicbrainz.l_place_recording AS lpr ON lpr.entity1 = r.id
JOIN musicbrainz.place AS p ON p.id = lpr.entity0
JOIN musicbrainz.link AS l ON l.id = lpr.link
JOIN musicbrainz.link_type AS lt ON lt.id = l.link_type

UNION ALL

SELECT
    r.gid,
    r.name,
    'area'::text,
    ar.gid,
    ar.name,
    ar.comment,
    ar.begin_date_year,
    ar.begin_date_month,
    ar.begin_date_day,
    ar.end_date_year,
    ar.end_date_month,
    ar.end_date_day,
    lar.id,
    l.id,
    lt.gid,
    lt.name,
    'https://musicbrainz.org/area/' || ar.gid::text,
    'https://musicbrainz.org/recording/' || r.gid::text
FROM archive_staging.recording_seed AS seed
JOIN musicbrainz.recording AS r ON r.gid = seed.recording_mbid
JOIN musicbrainz.l_area_recording AS lar ON lar.entity1 = r.id
JOIN musicbrainz.area AS ar ON ar.id = lar.entity0
JOIN musicbrainz.link AS l ON l.id = lar.link
JOIN musicbrainz.link_type AS lt ON lt.id = l.link_type
ORDER BY 1, 3, 5, 13