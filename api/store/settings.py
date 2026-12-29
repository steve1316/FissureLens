"""What the player chose, saved as one row of text each.

The overlay's document belongs to `src/overlay/look.ts`. It is kept here without looking inside, so a new option never needs a change in Python.
"""

import json
import logging
import sqlite3
from typing import NamedTuple

# What makes a reward the best one.
PLATINUM = "platinum"
DUCATS = "ducats"
# Where the main window goes when the player minimizes it.
TASKBAR = "taskbar"
TRAY = "tray"

# The rows in the `setting` table.
BEST_RULE_KEY = "best_rule"
OVERLAY_KEY = "overlay"
HOTKEY_KEY = "hotkey"
SETUP_DONE_KEY = "setup_done"
SEEN_VERSION_KEY = "seen_version"
MINIMIZE_TO_KEY = "minimize_to"
KIOSK_ON_KEY = "kiosk_on"
KIOSK_LIMITS_KEY = "kiosk_limits"

# The hotkey before the player picks one. Some keyboards get another one, see `api/keyboard.py`.
DEFAULT_HOTKEY = "`"
# No key combination or version is longer than this.
MAX_HOTKEY = 40
MAX_VERSION = 20
# From how many platinum on a part at the Ducat Kiosk is marked, by what the kiosk pays for it. These are the only values it pays.
KIOSK_LIMITS = {15: 5, 25: 5, 45: 10, 65: 10, 100: 20}
# The highest limit that the player can set.
MAX_KIOSK_LIMIT = 999

log = logging.getLogger("fissurelens")


class Settings(NamedTuple):
    """Everything the player can change."""

    # `platinum` or `ducats`.
    best_rule: str = PLATINUM
    # The overlay's look, or `None` before the first change.
    overlay: dict | None = None
    # The key that reads the screen, such as `Ctrl+F8`.
    hotkey: str = DEFAULT_HOTKEY
    # Whether the player has been through the first setup, or skipped it.
    setup_done: bool = False
    # The version whose news the player has seen, or empty when there was none yet.
    seen_version: str = ""
    # `taskbar` or `tray`.
    minimize_to: str = TASKBAR
    # Whether prices show at the Ducat Kiosk.
    kiosk_on: bool = True
    # From how many platinum on a part is marked there, by its ducats. Never change it in place, because the defaults are shared.
    kiosk_limits: dict[int, int] = KIOSK_LIMITS


def parse_limits(text: str) -> dict[int, int] | None:
    """Read the saved platinum limits.

    Args:
        text: What the database holds.

    Returns:
        One limit for every ducat value, or `None` when one is missing or wrong.
    """
    try:
        saved = json.loads(text)
    except ValueError:
        return None
    if not isinstance(saved, dict) or set(saved) != {str(ducats) for ducats in KIOSK_LIMITS}:
        return None
    if not all(type(limit) is int and 1 <= limit <= MAX_KIOSK_LIMIT for limit in saved.values()):
        return None
    return {ducats: saved[str(ducats)] for ducats in KIOSK_LIMITS}


def load_settings(db: sqlite3.Connection, default_hotkey: str = DEFAULT_HOTKEY) -> Settings:
    """Read the saved settings.

    Args:
        db: The open database.
        default_hotkey: The hotkey for a player who has not picked one.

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
    hotkey = rows.get(HOTKEY_KEY, default_hotkey)
    if not 0 < len(hotkey) <= MAX_HOTKEY:
        log.warning("The saved hotkey is damaged, so the default is used")
        hotkey = default_hotkey
    setup_done = rows.get(SETUP_DONE_KEY, "0")
    if setup_done not in ("0", "1"):
        log.warning("The saved setup state is damaged, so the setup shows again")
    seen_version = rows.get(SEEN_VERSION_KEY, "")
    if len(seen_version) > MAX_VERSION:
        log.warning("The saved news version is damaged, so it is ignored")
        seen_version = ""
    minimize_to = rows.get(MINIMIZE_TO_KEY, TASKBAR)
    if minimize_to not in (TASKBAR, TRAY):
        log.warning("The saved place for the minimized window is damaged, so the default is used")
        minimize_to = TASKBAR
    kiosk_on = rows.get(KIOSK_ON_KEY, "1")
    if kiosk_on not in ("0", "1"):
        log.warning("The saved switch for the Ducat Kiosk is damaged, so the default is used")
        kiosk_on = "1"
    kiosk_limits = KIOSK_LIMITS
    if KIOSK_LIMITS_KEY in rows:
        kiosk_limits = parse_limits(rows[KIOSK_LIMITS_KEY])
        if kiosk_limits is None:
            log.warning("The saved platinum limits for the Ducat Kiosk are damaged, so the defaults are used")
            kiosk_limits = KIOSK_LIMITS
    return Settings(best_rule, overlay, hotkey, setup_done == "1", seen_version, minimize_to, kiosk_on == "1", kiosk_limits)


def save_settings(db: sqlite3.Connection, settings: Settings) -> None:
    """Save the settings. Either all of them are saved or none.

    Args:
        db: The open database.
        settings: What to save.
    """
    rows = [
        (BEST_RULE_KEY, settings.best_rule),
        (HOTKEY_KEY, settings.hotkey),
        (SETUP_DONE_KEY, str(int(settings.setup_done))),
        (SEEN_VERSION_KEY, settings.seen_version),
        (MINIMIZE_TO_KEY, settings.minimize_to),
        (KIOSK_ON_KEY, str(int(settings.kiosk_on))),
        (KIOSK_LIMITS_KEY, json.dumps(settings.kiosk_limits)),
    ]
    if settings.overlay is not None:
        rows.append((OVERLAY_KEY, json.dumps(settings.overlay)))
    with db:
        db.executemany("INSERT OR REPLACE INTO setting (key, value) VALUES (?, ?)", rows)
