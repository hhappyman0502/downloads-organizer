"""Planning, applying and undoing: the safety guarantees the README promises."""

from __future__ import annotations

import csv
import time
from pathlib import Path

from conftest import OLD_2025, contents, make_file, snapshot

from downloads_organizer.config import Config
from downloads_organizer.organizer import (
    apply_plan,
    build_plan,
    numbered_name,
    read_log,
    runs_in_log,
    undo,
)


def destinations(root: Path) -> dict:
    return {m.source.as_posix(): m.destination.as_posix() for m in build_plan(root, Config()).moves}


def test_plan_sorts_by_type_and_year(downloads: Path) -> None:
    assert destinations(downloads) == {
        "budget.xlsx": "Spreadsheets/2026/budget.xlsx",
        "holiday_photo.JPG": "Images/2025/holiday_photo.JPG",  # extension case ignored
        "invoice_march.pdf": "Documents/2025/invoice_march.pdf",
        "notes_without_ext": "Other/2025/notes_without_ext",
        "setup_tool.exe": "Installers/2025/setup_tool.exe",
        "song.mp3": "Audio/2026/song.mp3",
    }


def test_dry_run_changes_nothing(downloads: Path) -> None:
    before = snapshot(downloads)
    plan = build_plan(downloads, Config())
    assert len(plan.moves) == 6
    assert snapshot(downloads) == before
    assert not (downloads / "moves_log.csv").exists()


def test_apply_then_undo_round_trip(downloads: Path) -> None:
    before = snapshot(downloads)
    result = apply_plan(build_plan(downloads, Config()), Config())

    assert len(result.done) == 6 and not result.problems
    assert (downloads / "Documents" / "2025" / "invoice_march.pdf").read_text() == "invoice"
    assert not (downloads / "invoice_march.pdf").exists()
    rows = read_log(downloads / "moves_log.csv")
    assert sum(r["action"] == "move" for r in rows) == 6
    # Paths in the log are relative, so the log has no personal folder names.
    assert all(not Path(r["destination"]).is_absolute() for r in rows)

    back = undo(downloads, Config())
    assert len(back.done) == 6 and not back.problems
    after = snapshot(downloads)
    after.pop("moves_log.csv")
    assert after == before  # same files, same contents, created folders removed


def test_undo_twice_does_nothing_more(downloads: Path) -> None:
    apply_plan(build_plan(downloads, Config()), Config())
    undo(downloads, Config())
    again = undo(downloads, Config())
    assert again.done == [] and "Nothing to undo" in again.problems[0]


def test_undo_reverses_only_the_last_run_by_default(downloads: Path) -> None:
    apply_plan(build_plan(downloads, Config()), Config())
    make_file(downloads, "late_report.pdf", "late")
    time.sleep(0.01)  # run ids are timestamps; keep them distinct
    apply_plan(build_plan(downloads, Config()), Config())

    result = undo(downloads, Config())
    assert [d for d, _ in result.done] == ["Documents/2025/late_report.pdf"]
    assert (downloads / "late_report.pdf").exists()
    assert (downloads / "Documents" / "2025" / "invoice_march.pdf").exists()

    result = undo(downloads, Config(), all_runs=True)
    assert len(result.done) == 6
    assert runs_in_log(read_log(downloads / "moves_log.csv")) == []


def test_collision_with_existing_file_gets_numbered_name(downloads: Path) -> None:
    make_file(downloads, "Documents/2025/invoice_march.pdf", "older invoice")
    make_file(downloads, "Documents/2025/invoice_march (1).pdf", "another")

    plan = build_plan(downloads, Config())
    dest = {m.source.name: m.destination.as_posix() for m in plan.moves}
    assert dest["invoice_march.pdf"] == "Documents/2025/invoice_march (2).pdf"

    apply_plan(plan, Config())
    folder = downloads / "Documents" / "2025"
    assert (folder / "invoice_march.pdf").read_text() == "older invoice"
    assert (folder / "invoice_march (1).pdf").read_text() == "another"
    assert (folder / "invoice_march (2).pdf").read_text() == "invoice"


def test_collision_appearing_after_dry_run_is_still_safe(downloads: Path) -> None:
    plan = build_plan(downloads, Config())
    # A file with the planned name shows up between the dry run and --apply.
    make_file(downloads, "Documents/2025/invoice_march.pdf", "surprise")
    apply_plan(plan, Config())
    folder = downloads / "Documents" / "2025"
    assert (folder / "invoice_march.pdf").read_text() == "surprise"
    assert (folder / "invoice_march (1).pdf").read_text() == "invoice"


def test_undo_does_not_overwrite_a_new_file_with_the_old_name(downloads: Path) -> None:
    apply_plan(build_plan(downloads, Config()), Config())
    make_file(downloads, "invoice_march.pdf", "new download, same name")
    undo(downloads, Config())
    assert (downloads / "invoice_march.pdf").read_text() == "new download, same name"
    assert (downloads / "invoice_march (1).pdf").read_text() == "invoice"


def test_numbered_name() -> None:
    assert numbered_name("report.pdf", 1) == "report (1).pdf"
    assert numbered_name("README", 3) == "README (3)"


def test_skip_rules(tmp_path: Path) -> None:
    root = tmp_path / "Downloads"
    root.mkdir()
    make_file(root, "movie.mp4.crdownload")
    make_file(root, "big_file.iso.part")
    make_file(root, "something.tmp")
    make_file(root, "fresh_download.pdf", mtime=None)  # modified just now
    make_file(root, ".hidden_config")
    make_file(root, "desktop.ini")
    make_file(root, "moves_log.csv")
    make_file(root, "My Projects/plan.docx")  # inside a subfolder: never touched
    make_file(root, "old_letter.pdf")

    plan = build_plan(root, Config())
    assert [m.source.name for m in plan.moves] == ["old_letter.pdf"]
    reasons = {s.name: s.reason for s in plan.skipped}
    assert reasons == {
        ".hidden_config": "hidden file",
        "big_file.iso.part": "download still in progress",
        "desktop.ini": "system or log file",
        "fresh_download.pdf": "changed recently",
        "movie.mp4.crdownload": "download still in progress",
        "moves_log.csv": "system or log file",
        "something.tmp": "download still in progress",
    }
    assert plan.subfolders == ["My Projects"]


def test_min_age_can_be_changed(tmp_path: Path) -> None:
    root = tmp_path / "d"
    root.mkdir()
    make_file(root, "two_hours_old.pdf", mtime=time.time() - 2 * 3600)
    config = Config()
    assert build_plan(root, config).moves == []
    config.min_age_hours = 1
    assert len(build_plan(root, config).moves) == 1


def test_never_deletes_anything(downloads: Path) -> None:
    make_file(downloads, "Documents/2025/invoice_march.pdf", "different content")
    before = contents(downloads)
    apply_plan(build_plan(downloads, Config()), Config())
    assert contents(downloads) == before
    undo(downloads, Config())
    assert contents(downloads) == before


def test_undo_keeps_folder_that_is_no_longer_empty(downloads: Path) -> None:
    apply_plan(build_plan(downloads, Config()), Config())
    make_file(downloads, "Documents/2025/my_own_note.txt", "keep me")
    undo(downloads, Config())
    assert (downloads / "Documents" / "2025" / "my_own_note.txt").read_text() == "keep me"
    assert not (downloads / "Images").exists()  # empty folders we made are gone


def test_undo_skips_file_the_user_moved_away(downloads: Path) -> None:
    apply_plan(build_plan(downloads, Config()), Config())
    moved = downloads / "Audio" / "2026" / "song.mp3"
    moved.rename(downloads / "song_renamed_by_user.mp3")
    result = undo(downloads, Config())
    assert len(result.done) == 5
    assert any("not found" in p for p in result.problems)
    assert (downloads / "song_renamed_by_user.mp3").exists()


def test_existing_folders_are_not_logged_or_removed(downloads: Path) -> None:
    (downloads / "Documents").mkdir()
    apply_plan(build_plan(downloads, Config()), Config())
    with (downloads / "moves_log.csv").open(newline="", encoding="utf-8") as handle:
        made = [r["destination"] for r in csv.DictReader(handle) if r["action"] == "mkdir"]
    assert "Documents" not in made and "Documents/2025" in made
    undo(downloads, Config())
    assert (downloads / "Documents").is_dir()  # it was there before, so it stays


def test_no_year_option(downloads: Path) -> None:
    config = Config()
    config.group_by_year = False
    dest = {m.source.name: m.destination.as_posix() for m in build_plan(downloads, config).moves}
    assert dest["invoice_march.pdf"] == "Documents/invoice_march.pdf"


def test_year_comes_from_modification_date(tmp_path: Path) -> None:
    root = tmp_path / "d"
    root.mkdir()
    make_file(root, "a.pdf", mtime=OLD_2025)
    assert build_plan(root, Config()).moves[0].destination.as_posix() == "Documents/2025/a.pdf"
