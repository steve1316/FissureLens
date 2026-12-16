"""The three game log lines that matter.

Every other line is ignored and dropped, because the log also holds squadmates' names, IP addresses and chat. Nothing here keeps or returns a line.
"""

from enum import Enum


class Signal(Enum):
    """What a log line says about the reward screen."""

    # The screen is opening. The rewards are not all known yet.
    OPEN = "open"
    # Every reward is known and the titles are about to appear.
    GOT = "got"
    # The screen has closed. The game can send this twice for one screen.
    CLOSE = "close"


PATTERNS = {
    b"VoidProjections: OpenVoidProjectionRewardScreenRMI": Signal.OPEN,
    b"ProjectionRewardChoice.lua: Got rewards": Signal.GOT,
    b"ProjectionRewardChoice.lua: Relic reward screen shut down": Signal.CLOSE,
}


def find_signal(line: bytes) -> Signal | None:
    """Check whether a log line is one of ours.

    Args:
        line: One line or message from the game.

    Returns:
        What it means, or `None` for everything else.
    """
    return next((signal for pattern, signal in PATTERNS.items() if pattern in line), None)
