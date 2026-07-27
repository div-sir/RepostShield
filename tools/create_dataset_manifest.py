#!/usr/bin/env python3
"""Create a sanitized RepostShield manifest from a private source inventory."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from repostshield.dataset import (  # noqa: E402
    DatasetIntakeError,
    build_intake_manifest,
    validate_manifest,
    write_manifest,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Create a sanitized dataset manifest from a private JSONL inventory.")
    parser.add_argument("inventory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--split-seed", required=True)
    parser.add_argument("--train-ratio", type=float, default=0.70)
    parser.add_argument("--calibration-ratio", type=float, default=0.15)
    parser.add_argument("--holdout-ratio", type=float, default=0.15)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    try:
        records = build_intake_manifest(
            args.inventory,
            split_seed=args.split_seed,
            ratios={
                "train": args.train_ratio,
                "calibration": args.calibration_ratio,
                "holdout": args.holdout_ratio,
            },
            reserved_paths=(args.output,),
        )
        write_manifest(records, args.output, force=args.force)
    except DatasetIntakeError as exc:
        parser.error(str(exc))
    summary, errors = validate_manifest(args.output)
    if errors:
        for message in errors:
            print(message, file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
