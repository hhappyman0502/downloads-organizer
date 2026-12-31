"""Command line: ``downloads-organizer`` / ``python -m downloads_organizer``.

Three modes, one at a time:
  (default) dry run  - show the summary and the planned moves, change nothing
  --apply            - do the moves and append them to moves_log.csv
  --undo             - reverse the most recent run from that log
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import __version__
from .config import ConfigError, load_config
from .locate import find_downloads_dir
from .organizer import Plan, apply_plan, build_plan, undo


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="downloads-organizer",
        description=(
            "Sort the files in your Downloads folder (or any folder) into "
            "folders by type and year, e.g. Documents/2026. Shows a dry run "
            "unless you pass --apply. Never deletes anything."
        ),
    )
    parser.add_argument(
        "--path", type=Path, help="folder to organize (default: your Downloads folder)"
    )
    parser.add_argument(
        "--config", type=Path, help="optional .json or .toml file with your own rules"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run", action="store_true", help="show what would happen (the default)"
    )
    mode.add_argument("--apply", action="store_true", help="move the files and log every move")
    mode.add_argument("--undo", action="store_true", help="reverse the last --apply run")
    parser.add_argument(
        "--all-runs", action="store_true", help="with --undo: reverse every run in the log"
    )
    parser.add_argument(
        "--min-age-hours",
        type=float,
        metavar="H",
        help="skip files changed in the last H hours (default 24, or the config value)",
    )
    parser.add_argument(
        "--no-year", action="store_true", help="sort by type only, without year subfolders"
    )
    parser.add_argument(
        "--summary-only", action="store_true", help="print the summary without the move list"
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _make_output_safe()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.all_runs and not args.undo:
        parser.error("--all-runs only works together with --undo")
    if args.min_age_hours is not None and args.min_age_hours < 0:
        parser.error("--min-age-hours must be 0 or more")

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2
    if args.min_age_hours is not None:
        config.min_age_hours = args.min_age_hours
    if args.no_year:
        config.group_by_year = False

    root = (args.path or find_downloads_dir()).expanduser()
    if not root.is_dir():
        print(f"Folder not found: {root}", file=sys.stderr)
        return 2
    root = root.resolve()

    if args.undo:
        result = undo(root, config, all_runs=args.all_runs)
        if result.done:
            print("Moved back:")
            _print_moves(result.done)
        for line in result.problems:
            print(f"  note: {line}")
        print(f"Undo finished: {len(result.done)} file(s) moved back.")
        return 0

    plan = build_plan(root, config)
    print_summary(plan, config.min_age_hours)

    if not plan.moves:
        print("\nNothing to move.")
        return 0

    if not args.apply:
        if not args.summary_only:
            print("\nPlanned moves (dry run, nothing has changed):")
            _print_moves([(m.source.as_posix(), m.destination.as_posix()) for m in plan.moves])
        print(
            f"\nRun again with --apply to move these {len(plan.moves)} file(s). "
            f"Every move is written to {config.log_name}, and --undo puts them back."
        )
        return 0

    result = apply_plan(plan, config)
    if not args.summary_only:
        print("\nMoved:")
        _print_moves(result.done)
    for line in result.problems:
        print(f"  note: {line}")
    print(
        f"\nDone: {len(result.done)} file(s) moved. Log: {root / config.log_name}\n"
        f"Changed your mind? Run the same command with --undo."
    )
    return 0


def print_summary(plan: Plan, min_age_hours: float) -> None:
    total = sum(m.size for m in plan.moves)
    print(f"Folder: {plan.root}")
    print(
        f"Files to sort: {len(plan.moves)} ({format_size(total)}), "
        f"skipped: {len(plan.skipped)}, "
        f"subfolders left as they are: {len(plan.subfolders)}"
    )
    if plan.moves:
        print("\nBy type:")
        _print_counts(plan.by_category())
    if plan.skipped:
        print("\nSkipped:")
        # Say which age limit was used, so "changed recently" isn't a mystery.
        label = f"changed in the last {min_age_hours:g} h"
        reasons = {
            (label if reason == "changed recently" else reason): count
            for reason, count in plan.skip_reasons().items()
        }
        _print_counts(reasons)


def _print_counts(counts: Dict[str, int]) -> None:
    width = max(len(k) for k in counts)
    for key, value in counts.items():
        print(f"  {key:<{width}}  {value:>5}")


def _print_moves(pairs: List[Tuple[str, str]]) -> None:
    width = min(max((len(a) for a, _ in pairs), default=0), 48)
    for source, destination in pairs:
        print(f"  {source:<{width}}  ->  {destination}")


def format_size(size: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"  # pragma: no cover - unreachable, keeps type checkers happy


def _make_output_safe() -> None:
    # A Windows console may not be able to print every file name (Cyrillic,
    # emoji). Replace what it can't show instead of crashing mid-run.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(errors="replace")
            except (ValueError, OSError):  # pragma: no cover
                pass


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
