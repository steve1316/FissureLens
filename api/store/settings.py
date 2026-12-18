"""What the player chose, saved as two rows of text.

The overlay's document belongs to `src/overlay/look.ts`. It is kept here without looking inside, so a new option never needs a change in Python.
"""

import json
import logging
import sqlite3
from typing import NamedTuple

# What makes a reward the best one.
PLATINUM = "platinum"
DUCATS = "ducats"

# The rows in the `setting` table.
BEST_RULE_KEY = "best_rule"
OVERLAY_KEY = "overlay"

log = logging.getLogger("fissurelens")


class Settings(NamedTuple):
    """Everything the player can change."""

    # `platinum` or `ducats`.
    best_rule: str = PLATINUM
    # The overlay's look, or `None` before the first change.
    overlay: dict | None = None


def load_settings(db: sqlite3.Connection) -> Settings:
    """Read the saved settings.

    Args:
        db: The open database.

    Returns:
        The settings. A value that is missing or damaged has its default.
    """
    rows = dict(db.execute("SELECT key, value FROM setting"))
    best_rule, overlay = rows.get(BEST_RULE_KEY, PLATINUM), None
    if best_rule not in (PLATINUM, DUCATS):
        log.warning("The saved best pick rule is damaged, so the default is used")
        best_rule = PLATINUM
    try:
        overlay = json.loads(rows.get(OVERLAY_KEY, "null"))
    except ValueError:
        pass
    if not isinstance(overlay, dict):
        if OVERLAY_KEY in rows:
            log.warning("The saved overlay settings are damaged, so the defaults are used")
        overlay = None
    return Settings(best_rule, overlay)


def save_settings(db: sqlite3.Connection, settings: Settings) -> None:
    """Save the settings. Either all of them are saved or none.

    Args:
        db: The open database.
        settings: What to save.
    """
    rows = [(BEST_RULE_KEY, settings.best_rule)]
    if settings.overlay is not None:
        rows.append((OVERLAY_KEY, json.dumps(settings.overlay)))
    with db:
        db.executemany("INSERT OR REPLACE INTO setting (key, value) VALUES (?, ?)", rows)
