#!/usr/bin/env bash
# Export provenance-preserving MusicBrainz evidence for a supplied MBID seed list.
set -euo pipefail
: "${MB_DATABASE_URL:?Set MB_DATABASE_URL to the PostgreSQL database containing schema musicbrainz}"
SEED_FILE="${1:?Usage: export_musicbrainz_evidence.sh SEED_FILE OUTPUT_DIR}"
OUTPUT_DIR="${2:?Usage: export_musicbrainz_evidence.sh SEED_FILE OUTPUT_DIR}"
for command in psql python3; do
  command -v "$command" >/dev/null 2>&1 || { echo "Missing command: $command" >&2; exit 1; }
done
[[ -f "$SEED_FILE" ]] || { echo "Seed file not found: $SEED_FILE" >&2; exit 1; }
mkdir -p "$OUTPUT_DIR"
NORMALIZED_SEEDS="$(mktemp)"
trap 'rm -f "$NORMALIZED_SEEDS"' EXIT
python3 - "$SEED_FILE" "$NORMALIZED_SEEDS" <<'PY'
import csv, re, sys
src, dst = sys.argv[1:]
uuid = re.compile(r"^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$")
values = []
with open(src, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.reader(f))
for line_number, row in enumerate(rows, start=1):
    if not row or (len(row) == 1 and not row[0].strip()):
        continue
    if len(row) != 1:
        raise SystemExit(f"Expected one MBID column at input line {line_number}.")
    value = row[0].strip()
    if not value or value.lower() in {"recording_mbid", "mbid"}:
        continue
    if not uuid.fullmatch(value):
        raise SystemExit(f"Invalid MusicBrainz recording UUID: {value!r}")
    values.append(value.lower())
values = sorted(set(values))
if not values:
    raise SystemExit("No valid recording MBIDs found in seed file.")
with open(dst, "w", encoding="ascii", newline="") as f:
    for value in values:
        f.write(value + "\n")
print(f"Validated {len(values)} unique recording MBIDs.")
PY
psql "$MB_DATABASE_URL" -X -v ON_ERROR_STOP=1 <<'SQL'
CREATE SCHEMA IF NOT EXISTS archive_staging;
CREATE TABLE IF NOT EXISTS archive_staging.recording_seed (recording_mbid uuid PRIMARY KEY);
TRUNCATE TABLE archive_staging.recording_seed;
SQL
psql "$MB_DATABASE_URL" -X -v ON_ERROR_STOP=1 <<SQL
\\copy archive_staging.recording_seed(recording_mbid) FROM '$NORMALIZED_SEEDS' WITH (FORMAT text)
SQL
queries=(
  musicbrainz_recording_seed_coverage
  musicbrainz_recording_core
  musicbrainz_recording_performers
  musicbrainz_recording_instruments
  musicbrainz_recording_work_credits
  musicbrainz_recording_release_appearances
  musicbrainz_recording_session_context
  musicbrainz_spotify_recording_links
)
for name in "${queries[@]}"; do
  query_file="database/queries/$name.sql"
  [[ -f "$query_file" ]] || { echo "Missing query: $query_file" >&2; exit 1; }
  output_file="$OUTPUT_DIR/$name.csv"
  copy_sql="$(mktemp)"
  {
    printf 'COPY (\n'
    sed '$s/;[[:space:]]*$//' "$query_file"
    printf '\n) TO STDOUT WITH (FORMAT CSV, HEADER TRUE);\n'
  } > "$copy_sql"
  echo "Exporting $name ..."
  if ! psql "$MB_DATABASE_URL" -X -q -v ON_ERROR_STOP=1 -f "$copy_sql" > "$output_file"; then
    rm -f "$copy_sql" "$output_file"
    echo "Export failed for $name; see PostgreSQL error above." >&2
    exit 1
  fi
  rm -f "$copy_sql"
  echo "  wrote $output_file"
done
echo "Evidence export complete: $OUTPUT_DIR"
echo "These are source assertions/candidates, not automatically verified archive credits or dates."
