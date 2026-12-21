"""Standalone FIRELINE command line workflows."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from fireline.data import prepare_dataset


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fireline")
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="validate and preprocess the official archive")
    prepare.add_argument("--archive", type=Path, required=True)
    prepare.add_argument("--project-root", type=Path, default=Path.cwd())
    return parser


def main() -> None:
    args = _parser().parse_args()
    if args.command == "prepare":
        result = prepare_dataset(args.archive, args.project_root)
        print(json.dumps({"status": "ok", **result.__dict__}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
