"""Settings for the organizer: built-in defaults plus an optional JSON or TOML file.

Everything a user might want to change lives here as data, so the sorting
logic in ``organizer.py`` never hard-codes an extension or a folder name.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

# Category name -> extensions. The category name becomes the top folder.
DEFAULT_CATEGORIES: Dict[str, List[str]] = {
    "Documents": [
        ".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".pages",
        ".epub", ".mobi",
    ],
    "Spreadsheets": [".xls", ".xlsx", ".xlsm", ".ods", ".csv", ".tsv", ".numbers"],
    "Presentations": [".ppt", ".pptx", ".odp", ".key"],
    "Images": [
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp",
        ".heic", ".heif", ".svg", ".ico", ".raw", ".cr2", ".nef", ".psd",
    ],
    "Video": [".mp4", ".mov", ".avi", ".mkv", ".wmv", ".webm", ".m4v", ".flv"],
    "Audio": [".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma", ".opus"],
    "Archives": [".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz"],
    "Installers": [
        ".exe", ".msi", ".msix", ".dmg", ".pkg", ".deb", ".rpm", ".appimage",
        ".apk",
    ],
    "Code": [
        ".py", ".ipynb", ".js", ".ts", ".html", ".css", ".json", ".xml",
        ".yaml", ".yml", ".toml", ".sql", ".sh", ".ps1", ".bat",
    ],
    "Fonts": [".ttf", ".otf", ".woff", ".woff2"],
    "Ebooks": [".azw", ".azw3", ".fb2", ".djvu"],
}

# Browsers write these while a download is still running. Moving one would
# break the download, so they are always left alone.
DEFAULT_SKIP_EXTENSIONS: List[str] = [
    ".crdownload",  # Chrome, Edge
    ".part",  # Firefox
    ".partial",  # Edge (older)
    ".download",  # Safari
    ".tmp",
    ".opdownload",  # Opera
]

# Files the operating system keeps in every folder; they are not "downloads".
DEFAULT_SKIP_NAMES: List[str] = ["desktop.ini", "thumbs.db", ".ds_store"]

DEFAULT_LOG_NAME = "moves_log.csv"


class ConfigError(ValueError):
    """The config file is missing, unreadable or has a wrong value."""


@dataclass
class Config:
    categories: Dict[str, List[str]] = field(
        default_factory=lambda: {k: list(v) for k, v in DEFAULT_CATEGORIES.items()}
    )
    other_folder: str = "Other"
    group_by_year: bool = True
    min_age_hours: float = 24.0
    skip_extensions: List[str] = field(default_factory=lambda: list(DEFAULT_SKIP_EXTENSIONS))
    skip_names: List[str] = field(default_factory=lambda: list(DEFAULT_SKIP_NAMES))
    skip_hidden: bool = True
    log_name: str = DEFAULT_LOG_NAME

    def extension_map(self) -> Dict[str, str]:
        """Return extension -> category, the lookup the planner actually uses."""
        mapping: Dict[str, str] = {}
        for category, extensions in self.categories.items():
            for ext in extensions:
                mapping[_normalise_ext(ext)] = category
        return mapping


def _normalise_ext(ext: str) -> str:
    ext = ext.strip().lower()
    return ext if ext.startswith(".") else "." + ext


def _read_file(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        raise ConfigError(f"Config file not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"{path} is not valid JSON: {exc}") from exc
    elif suffix == ".toml":
        try:
            import tomllib  # Python 3.11+
        except ImportError as exc:  # pragma: no cover - depends on Python version
            # Keeping the tool standard-library only means no TOML before 3.11.
            raise ConfigError(
                "TOML config needs Python 3.11 or newer; use a .json config instead."
            ) from exc
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{path} is not valid TOML: {exc}") from exc
    else:
        raise ConfigError(f"Config must be a .json or .toml file, got: {path.name}")
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a table/object at the top level")
    return data


def load_config(path: Path | None = None) -> Config:
    """Build a Config from the defaults, overlaid with the file at ``path`` if given.

    Categories merge by name: a category in the file replaces the built-in one
    with the same name, and any extension it claims is removed from the other
    categories, so one extension never lands in two folders. Set
    ``replace_categories = true`` to drop the built-in categories entirely.
    """
    config = Config()
    if path is None:
        return config
    data = _read_file(path)

    known = {
        "categories", "replace_categories", "other_folder", "group_by_year",
        "min_age_hours", "skip_extensions", "extra_skip_extensions", "skip_names",
        "skip_hidden", "log_name",
    }
    unknown = sorted(set(data) - known)
    if unknown:
        # A typo such as "min_age_hour" would otherwise be ignored silently.
        raise ConfigError(f"Unknown setting(s) in {path.name}: {', '.join(unknown)}")

    if "categories" in data:
        user_categories = data["categories"]
        if not isinstance(user_categories, dict) or not all(
            isinstance(v, list) and all(isinstance(e, str) for e in v)
            for v in user_categories.values()
        ):
            raise ConfigError("'categories' must map folder names to lists of extensions")
        if data.get("replace_categories", False):
            config.categories = {}
        claimed = {_normalise_ext(e) for exts in user_categories.values() for e in exts}
        for name in list(config.categories):
            config.categories[name] = [
                e for e in config.categories[name] if _normalise_ext(e) not in claimed
            ]
        for name, exts in user_categories.items():
            _check_folder_name(name)
            config.categories[name] = [_normalise_ext(e) for e in exts]

    if "other_folder" in data:
        config.other_folder = _check_folder_name(data["other_folder"])
    if "group_by_year" in data:
        config.group_by_year = _as_bool(data["group_by_year"], "group_by_year")
    if "min_age_hours" in data:
        value = data["min_age_hours"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ConfigError("'min_age_hours' must be a number of hours, 0 or more")
        config.min_age_hours = float(value)
    if "skip_extensions" in data:
        config.skip_extensions = [_normalise_ext(e) for e in _as_str_list(data, "skip_extensions")]
    if "extra_skip_extensions" in data:
        config.skip_extensions += [
            _normalise_ext(e) for e in _as_str_list(data, "extra_skip_extensions")
        ]
    if "skip_names" in data:
        config.skip_names = [n.lower() for n in _as_str_list(data, "skip_names")]
    if "skip_hidden" in data:
        config.skip_hidden = _as_bool(data["skip_hidden"], "skip_hidden")
    if "log_name" in data:
        config.log_name = _check_folder_name(data["log_name"])
    return config


def _check_folder_name(name: Any) -> str:
    # Folder names come from a user file; refuse anything that could point
    # outside the target folder ("../x", "C:\\x", "a/b").
    if (
        not isinstance(name, str)
        or not name.strip()
        or name in (".", "..")
        or any(sep in name for sep in ("/", "\\", ":"))
    ):
        raise ConfigError(f"Not a plain folder or file name: {name!r}")
    return name


def _as_bool(value: Any, key: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"'{key}' must be true or false")
    return value


def _as_str_list(data: Dict[str, Any], key: str) -> List[str]:
    value = data[key]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"'{key}' must be a list of strings")
    return value
