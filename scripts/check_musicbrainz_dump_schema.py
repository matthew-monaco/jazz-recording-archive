#!/usr/bin/env python3
"""Check a MusicBrainz core dump's schema sequence before importing it."""
from __future__ import annotations

import argparse
import tarfile
from pathlib import Path


def read_schema_sequence(archive_path: Path) -> int:
    """Read the root SCHEMA_SEQUENCE member without extracting the archive."""
    try:
        with tarfile.open(archive_path, mode="r|bz2") as archive:
            for member in archive:
                if member.name == "SCHEMA_SEQUENCE" and member.isfile():
                    stream = archive.extractfile(member)
                    if stream is None:
                        break
                    raw = stream.read().decode("ascii").strip()
                    if not raw.isdigit():
                        raise ValueError(f"Invalid SCHEMA_SEQUENCE value: {raw!r}")
                    return int(raw)
    except (OSError, tarfile.TarError) as exc:
        raise ValueError(f"Cannot read MusicBrainz dump {archive_path}: {exc}") from exc
    raise ValueError(f"SCHEMA_SEQUENCE is missing from {archive_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Path to mbdump.tar.bz2")
    parser.add_argument("--expected", type=int, default=31, help="Expected schema sequence (default: 31)")
    args = parser.parse_args()

    actual = read_schema_sequence(args.archive)
    if actual != args.expected:
        parser.exit(
            2,
            f"ERROR: dump schema sequence is {actual}; expected {args.expected}. "
            "Do not import with the pinned SQL ref.\n",
        )
    print(f"OK: MusicBrainz dump schema sequence {actual}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
