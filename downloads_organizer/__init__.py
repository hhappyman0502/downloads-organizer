"""Downloads organizer: sort a messy folder into folders by file type and year.

Safe by design: a dry run is the default, nothing is ever deleted, every move
is written to a CSV log, and the last run can be undone from that log.
"""

__version__ = "1.0.0"
