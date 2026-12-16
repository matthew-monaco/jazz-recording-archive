from __future__ import annotations

import bz2
import io
import tarfile
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.check_musicbrainz_dump_schema import read_schema_sequence


def make_dump(path: Path, sequence: str | None) -> None:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as archive:
        if sequence is not None:
            payload = sequence.encode("ascii")
            info = tarfile.TarInfo("SCHEMA_SEQUENCE")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    path.write_bytes(bz2.compress(raw.getvalue()))


class MusicBrainzDumpSchemaTests(unittest.TestCase):
    def test_reads_schema_sequence(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "mbdump.tar.bz2"
            make_dump(path, "31\n")
            self.assertEqual(read_schema_sequence(path), 31)

    def test_rejects_missing_sequence(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "mbdump.tar.bz2"
            make_dump(path, None)
            with self.assertRaisesRegex(ValueError, "missing"):
                read_schema_sequence(path)

    def test_rejects_non_numeric_sequence(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "mbdump.tar.bz2"
            make_dump(path, "thirty-one")
            with self.assertRaisesRegex(ValueError, "Invalid"):
                read_schema_sequence(path)


if __name__ == "__main__":
    unittest.main()
