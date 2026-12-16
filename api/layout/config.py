"""Read the game's own settings.

Only its plain text config and the launcher's language value are read, and nothing is ever written. The game saves a HUD scale change while it runs.
"""

import os
import re
import winreg
from pathlib import Path
from typing import NamedTuple

GAME_DIR = Path(os.environ["LOCALAPPDATA"]) / "Warframe"
CONFIG_FILE = GAME_DIR / "EE.cfg"
LOG_FILE = GAME_DIR / "EE.log"
LAUNCHER_KEY = r"Software\Digital Extremes\Warframe\Launcher"


class GameConfig(NamedTuple):
    """The settings that matter to us."""

    # 1.0 is 100%, which is also what a missing line means.
    hud_scale: float
    # Such as `MODE_BORDERLESS`. `None` when the file does not say.
    window_mode: str | None


def read_config(path: Path = CONFIG_FILE) -> GameConfig:
    """Read the HUD scale and the window mode.

    Args:
        path: The game's `EE.cfg`.

    Returns:
        The settings, with defaults for anything missing.
    """
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    scale = re.search(r"^Flash\.FlashDrawScale=([\d.]+)\s*$", text, re.MULTILINE)
    mode = re.search(r"^Graphics\.WindowMode=(\w+)", text, re.MULTILINE)
    return GameConfig(float(scale[1]) if scale else 1.0, mode[1] if mode else None)


def read_language() -> str | None:
    """Read the language picked in the game's launcher.

    Returns:
        A code such as `en`, or `None` when the launcher never saved one.
    """
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, LAUNCHER_KEY) as key:
            return str(winreg.QueryValueEx(key, "Language")[0])
    except OSError:
        return None
