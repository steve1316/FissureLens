"""Decide when a Ducat Kiosk session is open, paused or closed.

The game's lines open and close it, and the hotkey can open it when a line was missed. A kiosk that is covered, for example by the amount dialog,
is paused and not closed. A session that stays paused for too long ends, which covers a missed closing line. This file has no threads and no clock,
so every case can be tested with plain numbers.
"""

from enum import Enum

from api.trigger.lines import Signal

# A paused session ends after this long. It covers a missed closing line.
PAUSED_LIMIT_S = 120


class Step(Enum):
    """What the service should do after something happened."""

    # A session began. Start watching.
    OPEN = "open"
    # The grid has its tiles, or has new ones. Read everything again.
    READ = "read"
    # The kiosk cannot be seen. Take everything of ours away and keep what was read.
    PAUSE = "pause"
    # The kiosk is back. Read again.
    RESUME = "resume"
    # The session is over.
    CLOSE = "close"


class Session:
    """The state of the Ducat Kiosk, from the game's lines, the hotkey and what the screen shows."""

    def __init__(self) -> None:
        """Start with no session."""
        # Counts up with every session, so that a late answer for an old one can be told apart.
        self.number = 0
        self._open = False
        # When the kiosk was last lost from sight, or `None` while it can be seen.
        self._paused_at: float | None = None

    @property
    def is_open(self) -> bool:
        """Whether a session is running. A paused one counts."""
        return self._open

    @property
    def is_paused(self) -> bool:
        """Whether a session is running and the kiosk cannot be seen."""
        return self._open and self._paused_at is not None

    def signal(self, signal: Signal) -> Step | None:
        """Handle one of the game's lines. Other inventory screens send two of the three lines as well, and those do nothing here.

        Args:
            signal: What the line means.

        Returns:
            What to do, or `None` when the line changes nothing.
        """
        if signal is Signal.KIOSK_OPEN:
            return None if self._open else self._begin()
        if not self._open:
            return None
        if signal is Signal.KIOSK_FILLED:
            return Step.READ
        if signal is Signal.HUD_OFF:
            return self.close()
        return None

    def start(self) -> Step:
        """Handle the hotkey, after the kiosk was found on screen.

        Returns:
            `OPEN` for a new session, or `READ` when one was running.
        """
        if self._open:
            self._paused_at = None
            return Step.READ
        return self._begin()

    def seen(self, recognized: bool, now: float) -> Step | None:
        """Take in whether the kiosk could just be seen on screen.

        Args:
            recognized: Whether the last look found the kiosk.
            now: The current time in seconds.

        Returns:
            `PAUSE` or `RESUME` when that changed, otherwise `None`.
        """
        if not self._open or recognized != self.is_paused:
            return None
        self._paused_at = None if recognized else now
        return Step.RESUME if recognized else Step.PAUSE

    def tick(self, now: float) -> Step | None:
        """End a session that has been paused for too long.

        Args:
            now: The current time in seconds.

        Returns:
            `CLOSE` when the session just ended, otherwise `None`.
        """
        if self._paused_at is not None and now - self._paused_at >= PAUSED_LIMIT_S:
            return self.close()
        return None

    def close(self) -> Step | None:
        """End the session, because the game said so, a reward screen opened, or the game is gone.

        Returns:
            `CLOSE`, or `None` when no session was running.
        """
        if not self._open:
            return None
        self._open, self._paused_at = False, None
        return Step.CLOSE

    def _begin(self) -> Step:
        """Open a new session.

        Returns:
            Always `OPEN`.
        """
        self.number += 1
        self._open, self._paused_at = True, None
        return Step.OPEN
