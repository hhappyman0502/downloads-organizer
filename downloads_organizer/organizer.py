"""The core: look at a folder, plan the moves, carry them out, and undo them.

The steps are kept apart on purpose. ``build_plan`` only reads the disk, so a
dry run is the same code path as a real run minus ``apply_plan``. That is the
main safety argument: what you see in the dry run is exactly what --apply does.
"""

from __future__ import annotations

import csv
import os
import stat
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

from .config import Config

LOG_FIELDS = ["run_id", "time", "action", "source", "destination"]


# --------------------------------------------------------------------------
# Plan
# --------------------------------------------------------------------------


@dataclass
class Move:
    """One planned move. Paths are relative to the target folder."""

    source: Path
    destination: Path
    category: str
    size: int


@dataclass
class Skipped:
    name: str
    reason: str


@dataclass
class Plan:
    root: Path
    moves: List[Move] = field(default_factory=list)
    skipped: List[Skipped] = field(default_factory=list)
    subfolders: List[str] = field(default_factory=list)

    def by_category(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for move in self.moves:
            counts[move.category] = counts.get(move.category, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))

    def skip_reasons(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for item in self.skipped:
            counts[item.reason] = counts.get(item.reason, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def build_plan(root: Path, config: Config, now: Optional[float] = None) -> Plan:
    """Read ``root`` (top level only) and decide where each file should go.

    Nothing on disk changes here. Subfolders are never entered or moved: they
    may be folders the user made on purpose, or ones an earlier run created.
    """
    now = time.time() if now is None else now
    plan = Plan(root=root)
    ext_map = config.extension_map()
    skip_exts = {e.lower() for e in config.skip_extensions}
    skip_names = {n.lower() for n in config.skip_names} | {config.log_name.lower()}
    min_age_seconds = config.min_age_hours * 3600
    taken: Set[str] = set()  # destinations already promised in this plan

    for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        name = entry.name
        if entry.is_symlink():
            plan.skipped.append(Skipped(name, "link or shortcut"))
            continue
        if entry.is_dir():
            plan.subfolders.append(name)
            continue
        if not entry.is_file():
            plan.skipped.append(Skipped(name, "not a regular file"))
            continue
        info = entry.stat()
        if name.lower() in skip_names:
            plan.skipped.append(Skipped(name, "system or log file"))
            continue
        if config.skip_hidden and _is_hidden(entry, info):
            plan.skipped.append(Skipped(name, "hidden file"))
            continue
        if entry.suffix.lower() in skip_exts:
            plan.skipped.append(Skipped(name, "download still in progress"))
            continue
        if now - info.st_mtime < min_age_seconds:
            plan.skipped.append(Skipped(name, "changed recently"))
            continue

        category = ext_map.get(entry.suffix.lower(), config.other_folder)
        folder = Path(category)
        if config.group_by_year:
            folder = folder / str(datetime.fromtimestamp(info.st_mtime).year)
        destination = unique_destination(root, folder, name, taken)
        taken.add(_key(destination))
        plan.moves.append(Move(Path(name), destination, category, info.st_size))
    return plan


def _is_hidden(path: Path, info: os.stat_result) -> bool:
    if path.name.startswith("."):
        return True
    # On Windows "hidden" and "system" are file attributes, not a dot prefix.
    attrs = getattr(info, "st_file_attributes", 0)
    hidden = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0x2)
    system = getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 0x4)
    return bool(attrs & (hidden | system))


def _key(relative: Path) -> str:
    # Windows and macOS treat "Report.pdf" and "report.pdf" as the same file,
    # so compare names without case to be safe on every system.
    return relative.as_posix().casefold()


def numbered_name(name: str, n: int) -> str:
    """'report.pdf', 2 -> 'report (2).pdf' (the style browsers use)."""
    path = Path(name)
    return f"{path.stem} ({n}){path.suffix}"


def unique_destination(
    root: Path, folder: Path, name: str, taken: Optional[Set[str]] = None
) -> Path:
    """Return folder/name, or folder/'name (1)', (2)... if that is already used."""
    taken = taken if taken is not None else set()
    candidate = folder / name
    n = 0
    while os.path.lexists(root / candidate) or _key(candidate) in taken:
        n += 1
        candidate = folder / numbered_name(name, n)
    return candidate


# --------------------------------------------------------------------------
# Log
# --------------------------------------------------------------------------


class MoveLog:
    """Append-only CSV of everything the tool did, written as it happens.

    Each row is written and flushed straight after its move, so if the run is
    interrupted the log still matches the disk and --undo still works.
    """

    def __init__(self, path: Path, run_id: str) -> None:
        self.path = path
        self.run_id = run_id
        new_file = not path.exists() or path.stat().st_size == 0
        self._handle = path.open("a", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._handle, fieldnames=LOG_FIELDS)
        if new_file:
            self._writer.writeheader()

    def write(self, action: str, source: str, destination: str) -> None:
        self._writer.writerow(
            {
                "run_id": self.run_id,
                "time": datetime.now().isoformat(timespec="seconds"),
                "action": action,
                "source": source,
                "destination": destination,
            }
        )
        self._handle.flush()

    def close(self) -> None:
        self._handle.close()


def read_log(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def new_run_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


# --------------------------------------------------------------------------
# Apply
# --------------------------------------------------------------------------


@dataclass
class Result:
    done: List[Tuple[str, str]] = field(default_factory=list)  # (from, to)
    problems: List[str] = field(default_factory=list)
    run_id: str = ""


def _safe_rename(src: Path, dst: Path) -> None:
    # os.rename silently replaces an existing file on macOS and Linux. We
    # refuse instead, so a move can never overwrite (and so delete) a file.
    if os.path.lexists(dst):
        raise FileExistsError(f"{dst} already exists")
    os.rename(src, dst)


def apply_plan(
    plan: Plan, config: Config, on_move: Optional[Callable[[Move, Path], None]] = None
) -> Result:
    """Carry out the plan and log every folder made and every file moved."""
    root = plan.root
    result = Result(run_id=new_run_id())
    if not plan.moves:
        return result
    log = MoveLog(root / config.log_name, result.run_id)
    try:
        for move in plan.moves:
            src = root / move.source
            if not src.is_file():
                result.problems.append(f"{move.source.as_posix()}: no longer there, skipped")
                continue
            # Something may have appeared since the dry run; pick a free name again.
            destination = unique_destination(root, move.destination.parent, move.source.name)
            _make_folders(root, destination.parent, log)
            try:
                _safe_rename(src, root / destination)
            except OSError as exc:
                result.problems.append(f"{move.source.as_posix()}: not moved ({exc})")
                continue
            log.write("move", move.source.as_posix(), destination.as_posix())
            result.done.append((move.source.as_posix(), destination.as_posix()))
            if on_move:
                on_move(move, destination)
    finally:
        log.close()
    return result


def _make_folders(root: Path, folder: Path, log: MoveLog) -> None:
    """Create folder level by level, logging only the levels we created.

    Undo removes exactly those levels (and only if empty), never a folder
    that existed before the run.
    """
    current = Path()
    for part in folder.parts:
        current = current / part
        target = root / current
        if not target.exists():
            target.mkdir()
            log.write("mkdir", "", current.as_posix())


# --------------------------------------------------------------------------
# Undo
# --------------------------------------------------------------------------


def runs_in_log(rows: List[Dict[str, str]]) -> List[str]:
    """Run ids that moved files and have not been undone yet, oldest first."""
    seen: List[str] = []
    undone: Set[str] = set()
    for row in rows:
        run = row.get("run_id", "")
        action = row.get("action", "")
        if action.startswith("undo"):
            undone.add(run)
        elif action in ("move", "mkdir") and run not in seen:
            seen.append(run)
    return [run for run in seen if run not in undone]


def undo(root: Path, config: Config, all_runs: bool = False) -> Result:
    """Put files back where the log says they came from.

    By default only the most recent run that has not been undone is reversed;
    ``all_runs`` reverses every one, newest first.
    """
    log_path = root / config.log_name
    rows = read_log(log_path)
    pending = runs_in_log(rows)
    result = Result()
    if not pending:
        result.problems.append(f"Nothing to undo in {log_path}")
        return result
    targets = list(reversed(pending)) if all_runs else [pending[-1]]
    for run in targets:
        run_rows = [r for r in rows if r.get("run_id") == run]
        log = MoveLog(log_path, run)
        try:
            for row in reversed(run_rows):
                if row["action"] == "move":
                    _undo_move(root, row, log, result)
                elif row["action"] == "mkdir":
                    _undo_mkdir(root, row, log)
        finally:
            log.close()
        result.run_id = run
    return result


def _undo_move(root: Path, row: Dict[str, str], log: MoveLog, result: Result) -> None:
    moved_to = Path(row["destination"])
    original = Path(row["source"])
    if not (root / moved_to).is_file():
        result.problems.append(f"{moved_to.as_posix()}: not found, left as is")
        return
    # If a new file now has the old name, return ours as "name (1)" instead.
    back = unique_destination(root, original.parent, original.name)
    try:
        _safe_rename(root / moved_to, root / back)
    except OSError as exc:
        result.problems.append(f"{moved_to.as_posix()}: not moved back ({exc})")
        return
    log.write("undo-move", moved_to.as_posix(), back.as_posix())
    result.done.append((moved_to.as_posix(), back.as_posix()))


def _undo_mkdir(root: Path, row: Dict[str, str], log: MoveLog) -> None:
    folder = root / row["destination"]
    try:
        # rmdir only ever removes an empty folder; if anything is inside
        # (a file the user added later, say) it fails and we keep the folder.
        folder.rmdir()
    except OSError:
        return
    log.write("undo-rmdir", "", row["destination"])
