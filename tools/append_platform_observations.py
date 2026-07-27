#!/usr/bin/env python3
"""Append private platform observations to a sanitized dataset manifest."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from repostshield.dataset import (  # noqa: E402
    DatasetIntakeError,
    build_roundtrip_manifest,
    validate_manifest,
    write_manifest,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest")
    parser.add_argument("observations")
    parser.add_argument("output")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    paths = [Path(args.manifest), Path(args.observations), Path(args.output)]
    if len({path.resolve() for path in paths}) != len(paths):
        parser.error("manifest, observations, and output paths must be distinct")
    try:
        records = build_roundtrip_manifest(
            args.manifest,
            args.observations,
            reserved_paths=paths,
        )
        write_manifest(records, args.output, force=args.force)
    except DatasetIntakeError as exc:
        parser.error(str(exc))
    summary, errors = validate_manifest(args.output)
    print(json.dumps({**summary, "errors": errors}, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
