import importlib.util, io, json, subprocess, sys, tarfile
from pathlib import Path
SCRIPT = Path(__file__).parents[1] / "scripts" / "extract_musicbrainz_subset.py"
spec = importlib.util.spec_from_file_location("extract_mb", SCRIPT)
extract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(extract)
TARGET = "11111111-1111-4111-8111-111111111111"

def tsv_row(table, values):
    assert len(values) == len(extract.C[table])
    return ("\t".join("\\N" if v is None else str(v) for v in values) + "\n").encode()

def archive_fixture(path, table_rows):
    with tarfile.open(path, "w:bz2") as tar:
        for name, text in (("SCHEMA_SEQUENCE", "31\n"), ("REPLICATION_SEQUENCE", "191282\n")):
            data = text.encode(); info = tarfile.TarInfo(name); info.size = len(data); tar.addfile(info, io.BytesIO(data))
        for table in sorted(extract.C):
            data = b"".join(table_rows.get(table, []))
            info = tarfile.TarInfo("mbdump/" + table); info.size = len(data); tar.addfile(info, io.BytesIO(data))

def test_end_to_end_minimal_recording_extract(tmp_path, monkeypatch):
    snapshot_dir = tmp_path / "20261216-002810"
    snapshot_dir.mkdir()
    archive = snapshot_dir / "mbdump.tar.bz2"
    table_rows = {
        "recording": [tsv_row("recording", [42, TARGET, "Test recording", 9, 182000, "", 0, "2026-12-16 00:00:00+00", "false"])],
        "track": [tsv_row("track", [700, "77777777-7777-4777-8777-777777777777", 42, 800, 1, "1", "Test recording", 9, 182000, 0, "2026-12-16 00:00:00+00", "false"])],
        "medium": [tsv_row("medium", [800, 900, 1, None, None, 0, "2026-12-16 00:00:00+00", 1, "88888888-8888-4888-8888-888888888888"])],
        "release": [tsv_row("release", [900, "99999999-9999-4999-8999-999999999999", "Test release", 9, 1000, None, None, None, None, None, None, 0, 1, "2026-12-16 00:00:00+00"])],
        "release_group": [tsv_row("release_group", [1000, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "Test release", 9, 1, None, 0, "2026-12-16 00:00:00+00"])],
        "release_unknown_country": [tsv_row("release_unknown_country", [900, 1957, 9, 15])],
        "l_artist_recording": [tsv_row("l_artist_recording", [101, 500, 7, 42, 0, "2026-12-16 00:00:00+00", 0, "", ""])],
        "l_event_recording": [tsv_row("l_event_recording", [201, 600, 1100, 42, 0, "2026-12-16 00:00:00+00", 0, "", ""])],
        "l_event_place": [tsv_row("l_event_place", [202, 601, 1100, 1200, 0, "2026-12-16 00:00:00+00", 0, "", ""])],
        "event": [tsv_row("event", [1100, "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "Jazz Concert", 1961, 11, 23, None, None, None, None, None, "false", None, "", 0, "2026-12-16 00:00:00+00", "false"])],
        "place": [tsv_row("place", [1200, "cccccccc-cccc-4ccc-8ccc-cccccccccccc", "Concert Hall", None, "Stockholm", None, None, "", 0, "2026-12-16 00:00:00+00", None, None, None, None, None, None, "false"])],
        "artist": [tsv_row("artist", [7, "22222222-2222-4222-8222-222222222222", "Test Artist", "Test Artist", None, None, None, None, None, None, None, None, None, "", 0, "2026-12-16 00:00:00+00", "false", None, None])],
        "link": [
            tsv_row("link", [500, 3, None, None, None, None, None, None, 1, "2026-12-16 00:00:00+00", "false"]),
            tsv_row("link", [600, 5, None, None, None, None, None, None, 0, "2026-12-16 00:00:00+00", "false"]),
            tsv_row("link", [601, 6, None, None, None, None, None, None, 0, "2026-12-16 00:00:00+00", "false"]),
        ],
        "link_type": [
            tsv_row("link_type", [3, None, 0, "33333333-3333-4333-8333-333333333333", "artist", "recording", "instrument performance", None, "performed", "performed by", "instrument performance", "2026-12-16 00:00:00+00", "false", "false", 0, 0]),
            tsv_row("link_type", [5, None, 0, "55555555-5555-4555-8555-555555555555", "event", "recording", "recorded at", None, "recorded at", "recorded at", "recorded at", "2026-12-16 00:00:00+00", "false", "false", 0, 0]),
            tsv_row("link_type", [6, None, 0, "66666666-6666-4666-8666-666666666666", "event", "place", "held at", None, "held at", "held at", "held at", "2026-12-16 00:00:00+00", "false", "false", 0, 0]),
        ],
        "link_attribute": [tsv_row("link_attribute", [500, 4, "2026-12-16 00:00:00+00"])],
        "link_attribute_type": [tsv_row("link_attribute_type", [4, None, 4, 0, "44444444-4444-4444-8444-444444444444", "instrument", None, "2026-12-16 00:00:00+00"])],
        "link_attribute_credit": [tsv_row("link_attribute_credit", [500, 4, "Piano"])],
        "link_attribute_text_value": [tsv_row("link_attribute_text_value", [500, 4, "text value"])],
        "link_creditable_attribute_type": [tsv_row("link_creditable_attribute_type", [4])],
        "link_text_attribute_type": [tsv_row("link_text_attribute_type", [4])],
    }
    archive_fixture(archive, table_rows)
    archive_json = tmp_path / "archive.json"
    archive_json.write_text(json.dumps({"recordings": [{"id": TARGET}]}), encoding="utf-8")
    output = tmp_path / "extract"
    monkeypatch.setattr(sys, "argv", ["extract_musicbrainz_subset.py", "--archive", str(archive), "--archive-json", str(archive_json), "--output", str(output)])
    extract.main()
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_sequence"] == 31
    assert manifest["extraction_status"] == "complete"
    assert manifest["missing_source_tables"] == []
    assert manifest["replication_sequence"] == "191282"
    assert manifest["snapshot_id"] == "20261216-002810"
    assert manifest["requested_mbid_count"] == 1
    assert manifest["matched_requested_mbid_count"] == 1
    assert manifest["missing_requested_mbid_count"] == 0
    assert manifest["recording_count_in_extract"] == 1
    assert manifest["output_table_row_counts"]["recording"] == 1
    assert manifest["output_table_row_counts"]["l_artist_recording"] == 1
    assert manifest["output_table_row_counts"]["link_attribute_credit"] == 1
    assert manifest["output_table_row_counts"]["link_attribute_text_value"] == 1
    assert manifest["output_table_row_counts"]["link_creditable_attribute_type"] == 1
    assert manifest["output_table_row_counts"]["link_text_attribute_type"] == 1
    assert manifest["output_table_row_counts"]["track"] == 1
    assert manifest["output_table_row_counts"]["medium"] == 1
    assert manifest["output_table_row_counts"]["release"] == 1
    assert manifest["output_table_row_counts"]["release_group"] == 1
    assert manifest["output_table_row_counts"]["release_unknown_country"] == 1
    assert manifest["output_table_row_counts"]["l_event_place"] == 1
    assert manifest["output_table_row_counts"]["event"] == 1
    assert manifest["output_table_row_counts"]["place"] == 1
    assert (output / "release_unknown_country.tsv").read_text().strip() == "900\t1957\t9\t15"
    assert (output / "link_attribute_credit.tsv").read_text().strip() == "500\t4\tPiano"
    assert (output / "link_attribute_text_value.tsv").read_text().strip() == "500\t4\ttext value"
    assert (output / "recording.tsv").read_bytes().endswith(b"\tfalse\n")
    assert 'CREATE TABLE musicbrainz_extract."recording"' in (output / "schema.sql").read_text()
    assert 'CREATE INDEX ON musicbrainz_extract."recording" ("gid")' in (output / "indexes.sql").read_text()
    assert subprocess.run(["bash", "-n", str(output / "load.sh")], check=False).returncode == 0
    assert not list(output.glob(".mb-stage-*"))

def test_utf8_source_values_are_decoded_without_loss():
    row = [b"42", TARGET.encode(), "Café del Mar".encode("utf-8"), b"9", b"182000", b"", b"0", b"2026-12-16 00:00:00+00", b"false"]
    assert extract.val(row, "recording", "name") == "Café del Mar"

def test_rejects_wrong_schema_sequence(tmp_path):
    import pytest
    archive = tmp_path / "wrong.tar.bz2"
    with tarfile.open(archive, "w:bz2") as tar:
        data=b"30\n"; info=tarfile.TarInfo("SCHEMA_SEQUENCE"); info.size=len(data); tar.addfile(info,io.BytesIO(data))
    stage=tmp_path/"stage"; stage.mkdir()
    with pytest.raises(ValueError, match="Expected schema 31"): extract.stage(archive,stage,31)

def test_rejects_malformed_copy_row(tmp_path):
    import pytest
    p=tmp_path/"bad.tsv"; p.write_bytes(b"1\t2\n")
    with pytest.raises(ValueError, match="expected 9 columns"): list(extract.rows(p,"recording"))

def test_target_mbids_are_validated(tmp_path):
    import pytest
    p=tmp_path/"targets.txt"; p.write_text("not-an-mbid\n",encoding="utf-8")
    args=type("Args",(),{"archive_json":None,"mbid_list":[p],"jazz_search_json_gz":None})()
    with pytest.raises(ValueError,match="Invalid MBID"): extract.targets_from(args)

def test_source_column_map_matches_pinned_recording_layout():
    assert len(extract.C) == 52
    assert "recording_first_release_date" not in extract.C
    assert "release_first_release_date" not in extract.C
    assert "l_instrument_recording" not in extract.C
    assert "l_recording_release_group" not in extract.C
    assert extract.C["recording"] == ["id","gid","name","artist_credit","length","comment","edits_pending","last_updated","video"]
    assert extract.C["release_unknown_country"] == ["release","date_year","date_month","date_day"]
    assert extract.C["l_event_place"] == ["id","link","entity0","entity1","edits_pending","last_updated","link_order","entity0_credit","entity1_credit"]
    assert extract.C["l_recording_url"][1:4] == ["link","entity0","entity1"]
    assert "artist_alias" in extract.C
    assert "release_status" in extract.C
    assert "medium_format" in extract.C
    assert extract.C["link_attribute_credit"] == ["link","attribute_type","credited_as"]
    assert extract.C["link_attribute_text_value"] == ["link","attribute_type","text_value"]
    assert extract.C["link_creditable_attribute_type"] == ["attribute_type"]
    assert extract.C["link_text_attribute_type"] == ["attribute_type"]

def test_accepts_sparse_dump_with_required_recording_table(tmp_path):
    import pytest
    archive = tmp_path / "incomplete.tar.bz2"
    with tarfile.open(archive, "w:bz2") as tar:
        for name, value in (("SCHEMA_SEQUENCE", b"31\n"), ("REPLICATION_SEQUENCE", b"191282\n")):
            info = tarfile.TarInfo(name); info.size = len(value); tar.addfile(info, io.BytesIO(value))
        data = tsv_row("recording", [42, TARGET, "Test", None, 1000, "", 0, "2026-12-16 00:00:00+00", "false"])
        info = tarfile.TarInfo("mbdump/recording"); info.size = len(data); tar.addfile(info, io.BytesIO(data))
    stage = tmp_path / "stage"; stage.mkdir()
    schema, replication, staged = extract.stage(archive, stage, 31)
    assert schema == 31 and replication == "191282"
    assert staged == {"recording"}
    metadata = json.loads((stage / "stage_metadata.json").read_text(encoding="utf-8"))
    assert metadata["replication_sequence"] == "191282"
    assert metadata["staged_tables"] == ["recording"]

def test_reuses_retained_staging_without_rescanning_archive(tmp_path, monkeypatch):
    snapshot_dir = tmp_path / "20261216-002810"
    snapshot_dir.mkdir()
    archive = snapshot_dir / "mbdump.tar.bz2"
    archive.write_bytes(b"placeholder: staging reuse must not read or decompress this file")
    archive_json = tmp_path / "archive.json"
    archive_json.write_text(json.dumps({"recordings": [{"id": TARGET}]}), encoding="utf-8")
    output = snapshot_dir / "archive-extract"
    stage = output / ".mb-stage-retained"
    stage.mkdir(parents=True)
    (output / "manifest.json").write_text("stale partial output", encoding="utf-8")
    (stage / "recording.tsv").write_bytes(tsv_row("recording", [42, TARGET, "Retained test", None, 1000, "", 0, "2026-12-16 00:00:00+00", "false"]))
    (stage / "stage_metadata.json").write_text(json.dumps({"schema_sequence":31,"replication_sequence":"191282","staged_tables":["recording"],"archive_name":archive.name,"archive_size_bytes":archive.stat().st_size}),encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["extract_musicbrainz_subset.py", "--archive", str(archive), "--archive-json", str(archive_json), "--output", str(output), "--reuse-staging"])
    extract.main()
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["replication_sequence"] == "191282"
    assert manifest["matched_requested_mbid_count"] == 1
    assert manifest["output_table_row_counts"]["recording"] == 1
    assert manifest["extraction_status"] == "partial"
    assert not stage.exists()

def test_all_selected_column_maps_match_pinned_schema31_ddl():
    fixture_path = Path(__file__).parent / "fixtures" / "musicbrainz_schema31_selected_columns.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    assert fixture["schema_sequence"] == 31
    assert fixture["upstream_tag"] == "v-2026-09-21.0"
    assert extract.C == fixture["tables"]

def test_reuses_legacy_retained_staging_with_explicit_replication_sequence(tmp_path, monkeypatch):
    snapshot_dir = tmp_path / "20261216-002810"
    snapshot_dir.mkdir()
    archive = snapshot_dir / "mbdump.tar.bz2"
    archive.write_bytes(b"placeholder: legacy staging reuse must not decompress")
    archive_json = tmp_path / "archive.json"
    archive_json.write_text(json.dumps({"recordings": [{"id": TARGET}]}), encoding="utf-8")
    output = snapshot_dir / "archive-extract"
    stage = output / ".mb-stage-legacy"
    stage.mkdir(parents=True)
    (stage / "recording.tsv").write_bytes(tsv_row("recording", [42, TARGET, "Legacy staged test", None, 1000, "", 0, "2026-12-16 00:00:00+00", "false"]))
    monkeypatch.setattr(sys, "argv", ["extract_musicbrainz_subset.py", "--archive", str(archive), "--archive-json", str(archive_json), "--output", str(output), "--reuse-staging", "--replication-sequence", "191282"])
    extract.main()
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["replication_sequence"] == "191282"
    assert manifest["matched_requested_mbid_count"] == 1
    assert not stage.exists()

def test_rejects_dump_without_required_recording_table(tmp_path):
    import pytest
    archive = tmp_path / "no-recordings.tar.bz2"
    with tarfile.open(archive, "w:bz2") as tar:
        for name, value in (("SCHEMA_SEQUENCE", b"31\\n"), ("REPLICATION_SEQUENCE", b"191282\\n")):
            info = tarfile.TarInfo(name); info.size = len(value); tar.addfile(info, io.BytesIO(value))
    stage = tmp_path / "stage"; stage.mkdir()
    with pytest.raises(ValueError, match="Missing required core dump tables: recording"):
        extract.stage(archive, stage, 31)
