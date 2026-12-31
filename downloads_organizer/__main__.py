"""Lets the tool run as ``python -m downloads_organizer``."""

import sys

from .cli import main

sys.exit(main())
