"""Shared helpers: a fake Downloads folder with invented file names."""

from __future__ import annotations

import hashlib
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

import pytest

# Let the tests import the package straight from the repo, without installing it.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

OLD_2025 = datetime(2025, 6, 15, 12, 0).timestamp()
OLD_2026 = datetime(2026, 3, 10, 12, 0).timestamp()


def make_file(root: Path, name: str, content: str = "x", mtime: Optional[float] = OLD_2025) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def snapshot(root: Path) -> Dict[str, str]:
    """Every file under root (relative path -> content hash), plus empty folders."""
    result: Dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_file():
            result[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        elif path.is_dir() and not any(path.iterdir()):
            result[rel + "/"] = "<empty dir>"
    return result


def contents(root: Path) -> Dict[str, int]:
    """File content hash -> count, ignoring where files are and the move log."""
    counts: Dict[str, int] = {}
    for path in root.rglob("*"):
        if path.is_file() and path.name != "moves_log.csv":
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            counts[digest] = counts.get(digest, 0) + 1
    return counts


@pytest.fixture
def downloads(tmp_path: Path) -> Path:
    root = tmp_path / "Downloads"
    root.mkdir()
    make_file(root, "invoice_march.pdf", "invoice")
    make_file(root, "holiday_photo.JPG", "photo")
    make_file(root, "budget.xlsx", "budget", mtime=OLD_2026)
    make_file(root, "setup_tool.exe", "binary")
    make_file(root, "notes_without_ext", "plain")
    make_file(root, "song.mp3", "music", mtime=OLD_2026)
    return root


@pytest.fixture
def now() -> float:
    return time.time()
