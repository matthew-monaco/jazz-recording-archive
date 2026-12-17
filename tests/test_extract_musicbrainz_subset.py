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

def archive_fixture(path, recording_rows):
    with tarfile.open(path, "w:bz2") as tar:
        for name, text in (("SCHEMA_SEQUENCE", "31\n"), ("REPLICATION_SEQUENCE", "191282\n")):
            data = text.encode(); info = tarfile.TarInfo(name); info.size = len(data); tar.addfile(info, io.BytesIO(data))
        for table in sorted(extract.REQUIRED):
            data = b"".join(recording_rows) if table == "recording" else b""
            info = tarfile.TarInfo("mbdump/" + table); info.size = len(data); tar.addfile(info, io.BytesIO(data))

def test_end_to_end_minimal_recording_extract(tmp_path, monkeypatch):
    archive = tmp_path / "mbdump.tar.bz2"
    archive_fixture(archive, [tsv_row("recording", [42, TARGET, "Test recording", 9, 182000, "", 0, "2026-12-16 00:00:00+00", "false"])])
    archive_json = tmp_path / "archive.json"
    archive_json.write_text(json.dumps({"recordings": [{"id": TARGET}]}), encoding="utf-8")
    output = tmp_path / "extract"
    monkeypatch.setattr(sys, "argv", ["extract_musicbrainz_subset.py", "--archive", str(archive), "--archive-json", str(archive_json), "--output", str(output)])
    extract.main()
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_sequence"] == 31
    assert manifest["replication_sequence"] == "191282"
    assert manifest["requested_mbid_count"] == 1
    assert manifest["matched_requested_mbid_count"] == 1
    assert manifest["missing_requested_mbid_count"] == 0
    assert manifest["recording_count_in_extract"] == 1
    assert manifest["output_table_row_counts"]["recording"] == 1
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
    assert len(extract.C) == 54
    assert extract.C["recording"] == ["id","gid","name","artist_credit","length","comment","edits_pending","last_updated","video"]
    assert extract.C["l_recording_url"][1:4] == ["link","entity0","entity1"]
    assert "artist_alias" in extract.C
    assert "release_status" in extract.C
    assert "medium_format" in extract.C
    assert extract.C["link_attribute_credit"] == ["link","attribute_type","credited_as"]
    assert extract.C["link_attribute_text_value"] == ["link","attribute_type","text_value"]
    assert extract.C["link_creditable_attribute_type"] == ["attribute_type"]
    assert extract.C["link_text_attribute_type"] == ["attribute_type"]
