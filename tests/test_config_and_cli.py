"""Config files, finding the Downloads folder, and the command line."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from conftest import make_file, snapshot

from downloads_organizer.cli import format_size, main
from downloads_organizer.config import ConfigError, load_config
from downloads_organizer.locate import _xdg_downloads, find_downloads_dir
from downloads_organizer.organizer import build_plan


def write_json(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# ---- config -------------------------------------------------------------


def test_defaults_without_a_file() -> None:
    config = load_config(None)
    assert config.min_age_hours == 24
    assert config.extension_map()[".pdf"] == "Documents"


def test_json_config_overrides_and_merges(tmp_path: Path) -> None:
    path = write_json(
        tmp_path / "rules.json",
        {
            "categories": {"Invoices": [".pdf"], "CAD": ["dwg", ".STEP"]},
            "other_folder": "Misc",
            "min_age_hours": 2,
            "extra_skip_extensions": [".lock"],
        },
    )
    config = load_config(path)
    ext = config.extension_map()
    assert ext[".pdf"] == "Invoices"  # moved out of Documents
    assert ext[".dwg"] == "CAD" and ext[".step"] == "CAD"
    assert ext[".docx"] == "Documents"  # rest of the defaults kept
    assert config.other_folder == "Misc"
    assert config.min_age_hours == 2
    assert ".lock" in config.skip_extensions and ".crdownload" in config.skip_extensions


def test_replace_categories(tmp_path: Path) -> None:
    path = write_json(
        tmp_path / "rules.json",
        {"replace_categories": True, "categories": {"Docs": [".pdf"]}},
    )
    assert load_config(path).extension_map() == {".pdf": "Docs"}


@pytest.mark.skipif(sys.version_info < (3, 11), reason="TOML needs Python 3.11+")
def test_toml_config(tmp_path: Path) -> None:
    path = tmp_path / "rules.toml"
    path.write_text(
        'group_by_year = false\n[categories]\n"3D models" = [".stl", ".3mf"]\n',
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.group_by_year is False
    assert config.extension_map()[".stl"] == "3D models"


@pytest.mark.parametrize(
    "data",
    [
        {"min_age_hour": 5},  # typo
        {"min_age_hours": -1},
        {"min_age_hours": "soon"},
        {"group_by_year": "yes"},
        {"categories": {"../outside": [".pdf"]}},
        {"categories": {"Docs": ".pdf"}},
        {"other_folder": "a/b"},
    ],
)
def test_bad_config_is_refused(tmp_path: Path, data: dict) -> None:
    with pytest.raises(ConfigError):
        load_config(write_json(tmp_path / "rules.json", data))


def test_config_wrong_type_or_missing(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_config(tmp_path / "nope.json")
    bad = tmp_path / "rules.yaml"
    bad.write_text("x: 1", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(bad)
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(broken)


def test_config_changes_the_plan(tmp_path: Path) -> None:
    root = tmp_path / "Downloads"
    root.mkdir()
    make_file(root, "drawing.dwg")
    config = load_config(write_json(tmp_path / "rules.json", {"categories": {"CAD": [".dwg"]}}))
    assert build_plan(root, config).moves[0].destination.as_posix() == "CAD/2025/drawing.dwg"


# ---- finding Downloads ---------------------------------------------------


def test_xdg_user_dirs_is_read(tmp_path: Path) -> None:
    config_dir = tmp_path / "cfg"
    config_dir.mkdir()
    (config_dir / "user-dirs.dirs").write_text(
        '# comment\nXDG_DESKTOP_DIR="$HOME/Desktop"\nXDG_DOWNLOAD_DIR="$HOME/Загрузки"\n',
        encoding="utf-8",
    )
    assert _xdg_downloads(tmp_path, str(config_dir)) == tmp_path / "Загрузки"


def test_xdg_missing_or_disabled(tmp_path: Path) -> None:
    assert _xdg_downloads(tmp_path, str(tmp_path / "none")) is None
    config_dir = tmp_path / "cfg"
    config_dir.mkdir()
    (config_dir / "user-dirs.dirs").write_text('XDG_DOWNLOAD_DIR="$HOME"\n', encoding="utf-8")
    assert _xdg_downloads(tmp_path, str(config_dir)) is None


def test_find_downloads_dir_returns_a_path() -> None:
    found = find_downloads_dir()
    assert isinstance(found, Path) and found.is_absolute()


# ---- command line --------------------------------------------------------


def test_cli_dry_run_is_default(downloads: Path, capsys: pytest.CaptureFixture) -> None:
    before = snapshot(downloads)
    assert main(["--path", str(downloads)]) == 0
    out = capsys.readouterr().out
    assert "Files to sort: 6" in out
    assert "invoice_march.pdf" in out and "Documents/2025/invoice_march.pdf" in out
    assert "dry run" in out
    assert snapshot(downloads) == before


def test_cli_apply_and_undo(downloads: Path, capsys: pytest.CaptureFixture) -> None:
    before = snapshot(downloads)
    assert main(["--path", str(downloads), "--apply"]) == 0
    assert "Done: 6 file(s) moved" in capsys.readouterr().out
    assert (downloads / "Images" / "2025" / "holiday_photo.JPG").exists()

    assert main(["--path", str(downloads), "--undo"]) == 0
    assert "Undo finished: 6 file(s) moved back" in capsys.readouterr().out
    after = snapshot(downloads)
    after.pop("moves_log.csv")
    assert after == before


def test_cli_options(downloads: Path, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert main(["--path", str(downloads), "--no-year", "--summary-only"]) == 0
    out = capsys.readouterr().out
    assert "By type:" in out and "Planned moves" not in out
    make_file(downloads, "recent.pdf", mtime=None)
    assert main(["--path", str(downloads), "--min-age-hours", "0"]) == 0
    assert "Files to sort: 7" in capsys.readouterr().out


def test_cli_errors(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert main(["--path", str(tmp_path / "missing")]) == 2
    bad = write_json(tmp_path / "bad.json", {"min_age_hour": 1})
    assert main(["--path", str(tmp_path), "--config", str(bad)]) == 2
    with pytest.raises(SystemExit):
        main(["--apply", "--undo"])
    with pytest.raises(SystemExit):
        main(["--all-runs"])
    capsys.readouterr()


def test_cli_empty_folder(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert main(["--path", str(tmp_path)]) == 0
    assert "Nothing to move" in capsys.readouterr().out
    assert main(["--path", str(tmp_path), "--undo"]) == 0
    assert "Nothing to undo" in capsys.readouterr().out


def test_format_size() -> None:
    assert format_size(512) == "512 B"
    assert format_size(2048) == "2.0 KB"
    assert format_size(5 * 1024**3) == "5.0 GB"
