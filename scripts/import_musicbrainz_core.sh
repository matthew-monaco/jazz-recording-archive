#!/usr/bin/env bash
# Import the official MusicBrainz core dump into an EMPTY PostgreSQL database.
# Uses the MIT-licensed musicbrainz-database-setup CLI. Run from repo root.
set -euo pipefail

: "\${MB_DATABASE_URL:?Set MB_DATABASE_URL to an empty PostgreSQL database}"
MB_WORKDIR="\${MB_WORKDIR:-$HOME/musicbrainz-dumps}"
MB_EXPECTED_SCHEMA_SEQUENCE="\${MB_EXPECTED_SCHEMA_SEQUENCE:-31}"
MB_SCHEMA_REF="\${MB_SCHEMA_REF:-v-2026-05-11.1-schema-change}"
MB_SETUP_REF="2feec60638f371f1a2fbcd544df5a4db02c5f2f2"
MB_MIRROR="https://data.metabrainz.org/pub/musicbrainz/data/fullexport"

for command in curl psql python3 uvx; do
  command -v "$command" >/dev/null 2>&1 || {
    echo "Missing required command: $command" >&2
    exit 1
  }
done

# Schema 31 is paired with the May 2026 MusicBrainz Server release, which
# requires PostgreSQL 18. Fail before download/import if the target is older.
server_version_num="$(psql "$MB_DATABASE_URL" -X -A -t -c "SHOW server_version_num")"
if [[ ! "$server_version_num" =~ ^[0-9]+$ ]] || (( server_version_num < 180000 )); then
  echo "PostgreSQL 18 or later is required for the pinned MusicBrainz schema; found: $server_version_num" >&2
  exit 1
fi

# Never attempt to import over an existing MusicBrainz schema.
existing_schema="$(psql "$MB_DATABASE_URL" -X -A -t -c \
  "SELECT EXISTS (SELECT 1 FROM information_schema.schemata WHERE schema_name = 'musicbrainz')")"
if [[ "$existing_schema" != "f" ]]; then
  echo "Refusing to import: schema 'musicbrainz' already exists in the target database." >&2
  echo "Use a fresh database; this script never drops or overwrites data." >&2
  exit 1
fi

dump_date="$(curl -fsSL "$MB_MIRROR/LATEST" | tr -d '[:space:]')"
dump_date="\${dump_date%/}"
if [[ ! "$dump_date" =~ ^[0-9]{8}-[0-9]{6}$ ]]; then
  echo "Unexpected MusicBrainz LATEST value: $dump_date" >&2
  exit 1
fi

mkdir -p "$MB_WORKDIR"
dump_dir="$MB_WORKDIR/$dump_date"
echo "Downloading MusicBrainz core snapshot: $dump_date"
uvx --from "git+https://github.com/rafacm/musicbrainz-database-setup@$MB_SETUP_REF" \
  musicbrainz-database-setup download \
  --date "$dump_date" --workdir "$MB_WORKDIR" --modules core

echo "Checking dump/schema compatibility before touching PostgreSQL"
python3 scripts/check_musicbrainz_dump_schema.py \
  "$dump_dir/mbdump.tar.bz2" --expected "$MB_EXPECTED_SCHEMA_SEQUENCE"

echo "Importing core tables into the empty database"
uvx --from "git+https://github.com/rafacm/musicbrainz-database-setup@$MB_SETUP_REF" \
  musicbrainz-database-setup run \
  --db "$MB_DATABASE_URL" \
  --dump-dir "$dump_dir" \
  --modules core \
  --ref "$MB_SCHEMA_REF"

echo "MusicBrainz core import completed. Snapshot: $dump_date"
echo "Dump retained at: $dump_dir"
