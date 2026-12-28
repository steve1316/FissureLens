"""The six game log lines that matter: three for the reward screen and three for the Ducat Kiosk.

Every other line is ignored and dropped, because the log also holds squadmates' names, IP addresses and chat. Nothing here keeps or returns a line.
"""

from enum import Enum


class Signal(Enum):
    """What a log line says about the reward screen or the Ducat Kiosk."""

    # The screen is opening. The rewards are not all known yet.
    OPEN = "open"
    # Every reward is known and the titles are about to appear.
    GOT = "got"
    # The screen has closed. The game can send this twice for one screen.
    CLOSE = "close"
    # The inventory screen opened in the mode that sells prime parts for ducats.
    KIOSK_OPEN = "kiosk_open"
    # An inventory grid has its tiles. Other inventory screens send this too.
    KIOSK_FILLED = "kiosk_filled"
    # The inventory screen closed. Other inventory screens send this too.
    HUD_OFF = "hud_off"


PATTERNS = {
    b"VoidProjections: OpenVoidProjectionRewardScreenRMI": Signal.OPEN,
    b"ProjectionRewardChoice.lua: Got rewards": Signal.GOT,
    b"ProjectionRewardChoice.lua: Relic reward screen shut down": Signal.CLOSE,
    b"InventoryTest.lua: InventoryTest - CurrMode: Selling Prime Parts": Signal.KIOSK_OPEN,
    b"InventoryTest.lua: PopulateGrid complete": Signal.KIOSK_FILLED,
    b"InventoryTest.lua: DBG: HudVis 0": Signal.HUD_OFF,
}

# The signals that belong to the kiosk. The reward screen's state machine must never see them.
KIOSK_SIGNALS = frozenset({Signal.KIOSK_OPEN, Signal.KIOSK_FILLED, Signal.HUD_OFF})


def find_signal(line: bytes) -> Signal | None:
    """Check whether a log line is one of ours.

    Args:
        line: One line or message from the game.

    Returns:
        What it means, or `None` for everything else.
    """
    return next((signal for pattern, signal in PATTERNS.items() if pattern in line), None)
