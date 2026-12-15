-- Provenance-aware, recording-centric PostgreSQL schema.
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE TABLE source (
  source_id text PRIMARY KEY, name text NOT NULL, source_type text NOT NULL,
  source_url text, licence_notes text, accessed_at timestamptz
);
CREATE TABLE person (
  person_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  canonical_name text NOT NULL, sort_name text, disambiguation text,
  birth_date date, birth_date_text text, birth_date_precision text NOT NULL DEFAULT 'unknown',
  death_date date, death_date_text text, death_date_precision text NOT NULL DEFAULT 'unknown',
  nationality text[], created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE person_alias (
  person_alias_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  person_id uuid NOT NULL REFERENCES person(person_id) ON DELETE CASCADE,
  alias text NOT NULL, alias_type text
);
CREATE TABLE external_identifier (
  identifier_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  entity_type text NOT NULL CHECK (entity_type IN ('person','recording','work','release')),
  entity_id uuid NOT NULL, source_id text NOT NULL REFERENCES source(source_id),
  external_id text NOT NULL, UNIQUE(entity_type, source_id, external_id)
);
CREATE TABLE musical_work (work_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), title text NOT NULL, disambiguation text);
CREATE TABLE work_credit (
  work_id uuid NOT NULL REFERENCES musical_work(work_id) ON DELETE CASCADE,
  person_id uuid NOT NULL REFERENCES person(person_id),
  role text NOT NULL CHECK (role IN ('composer','lyricist','arranger','other')),
  credited_as text, PRIMARY KEY(work_id, person_id, role)
);
CREATE TABLE recording (
  recording_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  canonical_title text NOT NULL, disambiguation text,
  duration_ms integer CHECK(duration_ms IS NULL OR duration_ms > 0),
  recording_date_start date, recording_date_end date, recording_date_display text,
  recording_date_precision text NOT NULL DEFAULT 'unknown',
  recording_date_status text NOT NULL DEFAULT 'unknown',
  recording_date_confidence text NOT NULL DEFAULT 'unknown',
  earliest_release_start date, earliest_release_end date, earliest_release_display text,
  earliest_release_precision text NOT NULL DEFAULT 'unknown',
  earliest_release_status text NOT NULL DEFAULT 'unknown',
  earliest_release_confidence text NOT NULL DEFAULT 'unknown',
  review_status text NOT NULL DEFAULT 'unreviewed',
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE recording_work (
  recording_id uuid NOT NULL REFERENCES recording(recording_id) ON DELETE CASCADE,
  work_id uuid NOT NULL REFERENCES musical_work(work_id), PRIMARY KEY(recording_id, work_id)
);
CREATE TABLE recording_credit (
  recording_credit_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  recording_id uuid NOT NULL REFERENCES recording(recording_id) ON DELETE CASCADE,
  person_id uuid NOT NULL REFERENCES person(person_id),
  role text NOT NULL CHECK(role IN ('performer','composer','lyricist','conductor','arranger','other')),
  credited_as text, note text
);
CREATE TABLE instrument (
  instrument_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  canonical_name text NOT NULL UNIQUE, instrument_family text
);
CREATE TABLE recording_credit_instrument (
  recording_credit_id uuid NOT NULL REFERENCES recording_credit(recording_credit_id) ON DELETE CASCADE,
  instrument_id uuid NOT NULL REFERENCES instrument(instrument_id),
  PRIMARY KEY(recording_credit_id, instrument_id)
);
CREATE TABLE release (
  release_id uuid PRIMARY KEY DEFAULT gen_random_uuid(), title text NOT NULL,
  release_date_start date, release_date_end date, release_date_display text,
  release_date_precision text NOT NULL DEFAULT 'unknown',
  country text, label text, catalogue_number text, format text[]
);
CREATE TABLE release_track (
  release_track_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  release_id uuid NOT NULL REFERENCES release(release_id) ON DELETE CASCADE,
  recording_id uuid REFERENCES recording(recording_id),
  track_position text, track_title_as_issued text, duration_ms integer
);
CREATE TABLE recording_genre (
  recording_id uuid NOT NULL REFERENCES recording(recording_id) ON DELETE CASCADE,
  genre_name text NOT NULL, classification_source text,
  PRIMARY KEY(recording_id, genre_name, classification_source)
);
-- Store source assertions separately: source disagreements must remain auditable.
CREATE TABLE source_assertion (
  assertion_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_id text NOT NULL REFERENCES source(source_id),
  entity_type text NOT NULL, entity_id uuid NOT NULL, field_name text NOT NULL,
  asserted_value jsonb NOT NULL, source_record_id text, source_url text,
  retrieved_at timestamptz NOT NULL DEFAULT now(), confidence text NOT NULL DEFAULT 'unknown', note text
);
CREATE TABLE spotify_match (
  recording_id uuid PRIMARY KEY REFERENCES recording(recording_id) ON DELETE CASCADE,
  spotify_track_id text,
  status text NOT NULL DEFAULT 'not_checked'
    CHECK(status IN ('not_checked','matched','ambiguous','not_found','unavailable')),
  match_score numeric, checked_at timestamptz, note text
);
CREATE INDEX recording_title_idx ON recording(lower(canonical_title));
CREATE INDEX person_name_idx ON person(lower(canonical_name));
CREATE INDEX recording_credit_person_idx ON recording_credit(person_id, recording_id);
CREATE INDEX recording_date_idx ON recording(recording_date_start);
CREATE INDEX release_date_idx ON release(release_date_start);
CREATE INDEX source_assertion_entity_idx ON source_assertion(entity_type, entity_id);

-- AND query: recordings featuring BOTH selected people.
-- SELECT r.* FROM recording r
-- WHERE EXISTS (SELECT 1 FROM recording_credit c WHERE c.recording_id=r.recording_id AND c.person_id=:person_a)
-- AND EXISTS (SELECT 1 FROM recording_credit c WHERE c.recording_id=r.recording_id AND c.person_id=:person_b);
