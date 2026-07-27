#!/usr/bin/env python3
"""Validate a RepostShield dataset manifest from a source checkout."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from repostshield.dataset import validate_manifest  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a RepostShield dataset JSONL manifest.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--max-errors", type=int, default=50)
    args = parser.parse_args(argv)
    if args.max_errors < 1:
        parser.error("--max-errors must be at least 1")

    summary, errors = validate_manifest(args.manifest)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for message in errors[:args.max_errors]:
        print(message, file=sys.stderr)
    if len(errors) > args.max_errors:
        print(
            f"... {len(errors) - args.max_errors} additional errors omitted",
            file=sys.stderr,
        )
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
