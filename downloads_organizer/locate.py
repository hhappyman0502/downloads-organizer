"""Find the user's Downloads folder on Windows, macOS and Linux.

"~/Downloads" is right most of the time, but not always: Windows lets people
move Downloads to another drive, and Linux desktops can rename it (for example
to "Загрузки" on a Russian system). So we ask the system first and fall back
to ~/Downloads only when it has no answer.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Optional

# Windows' fixed id for the Downloads "known folder".
_WINDOWS_DOWNLOADS_GUID = "{374DE290-123F-4565-9164-39C4925E467B}"


def find_downloads_dir() -> Path:
    """Return the current user's Downloads folder (it may not exist yet)."""
    found: Optional[Path] = None
    if sys.platform.startswith("win"):
        found = _windows_downloads()
    elif sys.platform != "darwin":
        found = _xdg_downloads(Path.home(), os.environ.get("XDG_CONFIG_HOME"))
    return found or Path.home() / "Downloads"


def _windows_downloads() -> Optional[Path]:  # pragma: no cover - Windows only
    try:
        import winreg
    except ImportError:
        return None
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:  # type: ignore[attr-defined]
            value, _ = winreg.QueryValueEx(key, _WINDOWS_DOWNLOADS_GUID)  # type: ignore[attr-defined]
    except OSError:
        return None
    # The registry stores e.g. "%USERPROFILE%\Downloads"; expand it.
    return Path(os.path.expandvars(value)) if value else None


def _xdg_downloads(home: Path, xdg_config_home: Optional[str]) -> Optional[Path]:
    """Read XDG_DOWNLOAD_DIR from user-dirs.dirs, the file Linux desktops keep."""
    config_dir = Path(xdg_config_home) if xdg_config_home else home / ".config"
    dirs_file = config_dir / "user-dirs.dirs"
    try:
        text = dirs_file.read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(r'^\s*XDG_DOWNLOAD_DIR\s*=\s*"([^"]*)"', text, re.MULTILINE)
    if not match:
        return None
    raw = match.group(1).replace("$HOME", str(home))
    path = Path(raw)
    # The spec says a value of just "$HOME" means the feature is turned off.
    if not raw or path == home:
        return None
    return path if path.is_absolute() else home / path
