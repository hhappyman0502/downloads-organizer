"""Run the organizer straight from a downloaded copy of this repo, no install needed:

    python organize_downloads.py            # dry run on your Downloads folder
    python organize_downloads.py --apply    # move the files
    python organize_downloads.py --undo     # put them back
"""

import sys

from downloads_organizer.cli import main

if __name__ == "__main__":
    sys.exit(main())
