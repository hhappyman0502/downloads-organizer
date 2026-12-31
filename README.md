# downloads-organizer

[![tests](https://github.com/hhappyman0502/downloads-organizer/actions/workflows/tests.yml/badge.svg)](https://github.com/hhappyman0502/downloads-organizer/actions/workflows/tests.yml)

A small, careful command-line tool that sorts a messy Downloads folder (or any folder) into
folders by file type and year, such as `Documents/2026` or `Images/2025`.

It looks first and touches nothing until you say so. Every move is logged, and one command puts
everything back.

- Works on **Windows, macOS and Linux** and finds your Downloads folder by itself
  (including a moved or renamed one).
- **Python 3.9+, standard library only.** Nothing to install except Python.
- Your own sorting rules in an optional JSON or TOML file.

## Safety guarantees

These are the rules the code follows, and each one has tests in [`tests/`](tests):

| Guarantee | How |
|---|---|
| **Dry run by default** | Without `--apply` the tool only reads the folder and prints the plan. |
| **Never deletes a file** | It only moves files. A move never replaces an existing file: if the name is taken, the file gets a numbered name like `report (1).pdf`, the way browsers do it. |
| **Full undo** | `--apply` writes every move to `moves_log.csv` as it happens. `--undo` moves files back and removes only the empty folders the tool itself created. |
| **Leaves unfinished downloads alone** | Skips `.crdownload`, `.part`, `.partial`, `.download`, `.opdownload` and `.tmp` files. |
| **Leaves fresh files alone** | Skips files changed in the last 24 hours (you can change this), so it never grabs something you are still using. |
| **Doesn't dig into your folders** | Only loose files at the top level are sorted. Subfolders, hidden files, system files (`desktop.ini`, `.DS_Store`) and shortcuts are left as they are. |
| **What you see is what you get** | The dry run and `--apply` use the same planning code. If a file appears between the two runs, `--apply` picks a free name again instead of overwriting. |

## Quick start

Download the repo (green **Code** button, then **Download ZIP**, or `git clone`), open a terminal in
its folder, and run:

**Windows (PowerShell or Command Prompt)**

```powershell
py organize_downloads.py                 # dry run: summary + planned moves
py organize_downloads.py --apply         # do it
py organize_downloads.py --undo          # put everything back
```

**macOS / Linux**

```bash
python3 organize_downloads.py
python3 organize_downloads.py --apply
python3 organize_downloads.py --undo
```

To install it as a command instead (`downloads-organizer` from anywhere):

```bash
pip install .
downloads-organizer --help
```

## Usage

```text
downloads-organizer [--path FOLDER] [--config FILE] [--dry-run | --apply | --undo]
                    [--all-runs] [--min-age-hours H] [--no-year] [--summary-only]
```

| Option | What it does |
|---|---|
| `--path FOLDER` | Organize this folder instead of your Downloads folder. |
| `--config FILE` | Use your own rules from a `.json` or `.toml` file (see below). |
| `--dry-run` | Show the summary and planned moves. This is the default. |
| `--apply` | Move the files and append every move to `moves_log.csv` in that folder. |
| `--undo` | Reverse the most recent `--apply` run. Add `--all-runs` to reverse every run in the log. |
| `--min-age-hours H` | Skip files changed in the last H hours (default 24; `0` sorts everything). |
| `--no-year` | Sort by type only (`Documents/`), without year subfolders. |
| `--summary-only` | Print the counts without the list of moves. |

More examples:

```powershell
# Windows: sort a folder on another drive, by type only
py organize_downloads.py --path "D:\Scans" --no-year --apply
```

```bash
# macOS: try your own rules on the Desktop first
python3 organize_downloads.py --path ~/Desktop --config examples/config.json

# Linux: include files from the last day too
python3 -m downloads_organizer --min-age-hours 0
```

### Sample dry run

The file names below are made up.

```text
$ python3 organize_downloads.py
Folder: /home/you/Downloads
Files to sort: 10 (186.4 MB), skipped: 3, subfolders left as they are: 1

By type:
  Images             3
  Documents          2
  Archives           1
  Audio              1
  Installers         1
  Presentations      1
  Spreadsheets       1

Skipped:
  changed in the last 24 h        2
  download still in progress      1

Planned moves (dry run, nothing has changed):
  budget_q1.xlsx             ->  Spreadsheets/2026/budget_q1.xlsx
  IMG_4821.jpg               ->  Images/2025/IMG_4821.jpg
  IMG_4822.jpg               ->  Images/2025/IMG_4822.jpg
  invoice_2026_03.pdf        ->  Documents/2025/invoice_2026_03.pdf
  lease_agreement.docx       ->  Documents/2025/lease_agreement.docx
  podcast_episode_12.mp3     ->  Audio/2025/podcast_episode_12.mp3
  project_backup.zip         ->  Archives/2026/project_backup.zip
  python-3.13-installer.exe  ->  Installers/2026/python-3.13-installer.exe
  screenshot_dashboard.png   ->  Images/2026/screenshot_dashboard.png
  team_offsite.pptx          ->  Presentations/2026/team_offsite.pptx

Run again with --apply to move these 10 file(s). Every move is written to moves_log.csv, and --undo puts them back.
```

## How files are sorted

- **Type** comes from the file extension (case doesn't matter). Built-in folders: Documents,
  Spreadsheets, Presentations, Images, Video, Audio, Archives, Installers, Code, Fonts, Ebooks.
  Anything else goes to `Other`. The full lists are in
  [`downloads_organizer/config.py`](downloads_organizer/config.py).
- **Year** is the year the file was last modified, which for a download is normally the day you
  downloaded it.

## Your own rules (config file)

Pass a JSON file (any Python version) or a TOML file (Python 3.11+) with `--config`. Every setting
is optional; anything you leave out keeps its default. See [`examples/`](examples).

```json
{
  "categories": {
    "Invoices": [".pdf"],
    "CAD": [".dwg", ".dxf", ".step", ".stl"]
  },
  "other_folder": "Misc",
  "group_by_year": true,
  "min_age_hours": 48,
  "extra_skip_extensions": [".lock"]
}
```

| Setting | Default | Meaning |
|---|---|---|
| `categories` | built-in list | Folder name to list of extensions. A category with a built-in name replaces it; an extension you claim moves out of the built-in category it was in. |
| `replace_categories` | `false` | `true` drops all built-in categories and uses only yours. |
| `other_folder` | `"Other"` | Folder for extensions no category claims. |
| `group_by_year` | `true` | Add a year subfolder. |
| `min_age_hours` | `24` | Skip files changed more recently than this. |
| `skip_extensions` | partial-download list | Replace the list of extensions that are never moved. |
| `extra_skip_extensions` | `[]` | Add to that list instead of replacing it. |
| `skip_names` | `desktop.ini`, `thumbs.db`, `.ds_store` | File names that are never moved. |
| `skip_hidden` | `true` | Leave hidden files alone. |
| `log_name` | `"moves_log.csv"` | Name of the log file in the target folder. |

A misspelled setting or a folder name like `../elsewhere` is refused with a clear message, rather
than ignored.

## The move log

`moves_log.csv` lives in the organized folder and grows with each run. Paths in it are relative to
that folder, so it doesn't record where your home folder is.

```text
run_id,time,action,source,destination
20261231-171504-118203,2026-12-31T17:15:04,mkdir,,Documents
20261231-171504-118203,2026-12-31T17:15:04,mkdir,,Documents/2025
20261231-171504-118203,2026-12-31T17:15:04,move,invoice_2026_03.pdf,Documents/2025/invoice_2026_03.pdf
```

`--undo` adds `undo-move` and `undo-rmdir` rows rather than editing old ones, so the log is a full
history. If a file was moved or renamed after the run, undo skips it and says so. If a new file
now has the old name, the returned file gets a numbered name instead of replacing it.

## Development

```bash
python -m pip install pytest
python -m pytest
```

The code is split so each part can be read on its own:

| File | Purpose |
|---|---|
| `downloads_organizer/config.py` | Defaults and loading the JSON/TOML config |
| `downloads_organizer/locate.py` | Finding the Downloads folder on each system |
| `downloads_organizer/organizer.py` | Planning, moving, logging and undo |
| `downloads_organizer/cli.py` | Command-line options and output |

GitHub Actions runs the tests on Ubuntu, Windows and macOS with Python 3.9 and 3.13 (Python 3.9 on Ubuntu runs on the 24.04 image, the newest one that still has it).

## Credits

This is Anton's project, built with [Claude Code](https://claude.com/claude-code) as an AI pair
programmer. It grew out of his first Claude Code script and was turned into a general tool with
tests and cross-platform CI.

## License

[MIT](LICENSE)
