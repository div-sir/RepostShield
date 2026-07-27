#!/usr/bin/env python3
"""Normalize a .tar.gz sdist gzip header for reproducible release bytes."""
from __future__ import annotations

import argparse
import gzip
import io
import os
import tarfile
from pathlib import Path


def normalize_sdist(path: Path, epoch: int) -> None:
    if epoch < 0:
        raise ValueError("epoch must not be negative")
    if not path.name.endswith(".tar.gz"):
        raise ValueError("sdist path must end in .tar.gz")
    payload = gzip.decompress(path.read_bytes())
    source_buffer = io.BytesIO(payload)
    output_buffer = io.BytesIO()
    with tarfile.open(fileobj=source_buffer, mode="r:") as source:
        members = source.getmembers()
        with tarfile.open(
                fileobj=output_buffer, mode="w", format=tarfile.PAX_FORMAT) as output:
            for member in sorted(members, key=lambda item: item.name):
                member.mtime = epoch
                member.uid = 0
                member.gid = 0
                member.uname = ""
                member.gname = ""
                member.pax_headers = {}
                file_data = source.extractfile(member) if member.isfile() else None
                output.addfile(member, file_data)
    normalized = gzip.compress(
        output_buffer.getvalue(), compresslevel=9, mtime=epoch)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_bytes(normalized)
    os.replace(temporary, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Normalize an sdist gzip timestamp for reproducible bytes.")
    parser.add_argument("sdist", type=Path)
    parser.add_argument(
        "--epoch",
        type=int,
        default=None,
        help="Unix epoch; defaults to SOURCE_DATE_EPOCH",
    )
    args = parser.parse_args(argv)
    epoch = args.epoch
    if epoch is None:
        raw_epoch = os.environ.get("SOURCE_DATE_EPOCH")
        if raw_epoch is None:
            parser.error("--epoch or SOURCE_DATE_EPOCH is required")
        try:
            epoch = int(raw_epoch)
        except ValueError:
            parser.error("SOURCE_DATE_EPOCH must be an integer")
    normalize_sdist(args.sdist, epoch)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
