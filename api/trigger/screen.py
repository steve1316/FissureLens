"""Keep track of whether a reward screen is open, and say what to do next.

It has no threads and no clock of its own, so the caller passes the time in. Every timer starts at "Got rewards", because that line came 0.66 s after
the opening line once and 5.45 s once.
"""

from enum import Enum

from api.trigger.lines import Signal

# The game closes the screen 15.0 s after "Got rewards". This only matters when the closing line is missed.
SHOW_S = 17
# How long prices stay when only the hotkey was pressed, so nothing tells us when the screen closes.
HOTKEY_SHOW_S = 15
# How long the overlay says that the hotkey found nothing.
HOTKEY_FAILED_S = 3
# When to stop waiting for the rewards of a screen that opened.
WAIT_FOR_REWARDS_S = 30


class Action(Enum):
    """What the app should do now."""

    # A reward screen is coming, so take old prices away.
    PREPARE = "prepare"
    # Read the titles.
    READ = "read"
    # Take the overlay away.
    HIDE = "hide"


class Screen:
    """The state of the reward screen."""

    def __init__(self) -> None:
        """Start with no screen open."""
        # When to give up on the open screen. `None` means that none is open.
        self._deadline: float | None = None
        # Whether only the hotkey opened the screen, so the game's lines have not set its deadline.
        self._by_hotkey = False
        # Goes up by one for every screen. A hotkey press on an open screen does not count as a new one.
        self.number = 0

    @property
    def is_open(self) -> bool:
        """Whether a reward screen is open or about to be."""
        return self._deadline is not None

    @property
    def by_hotkey(self) -> bool:
        """Whether only the hotkey opened the last screen, so maybe there was no reward screen at all."""
        return self._by_hotkey

    def signal(self, signal: Signal, now: float) -> Action | None:
        """Handle one of the game's lines.

        Args:
            signal: What the line means.
            now: The current time in seconds.

        Returns:
            What to do, or `None` when the line changes nothing.
        """
        if signal is Signal.OPEN:
            self.number += 1
            self._deadline = now + WAIT_FOR_REWARDS_S
            self._by_hotkey = False
            return Action.PREPARE
        if signal is Signal.GOT:
            self.number += not self.is_open
            self._deadline = now + SHOW_S
            self._by_hotkey = False
            return Action.READ
        return self.close()

    def hotkey(self, now: float) -> Action:
        """Handle the hotkey. A screen that the game's lines opened keeps its own deadline. One that the hotkey opened gets its full time again.

        Args:
            now: The current time in seconds.

        Returns:
            Always `READ`.
        """
        if not self.is_open:
            self.number += 1
            self._by_hotkey = True
        if self._by_hotkey:
            self._deadline = now + HOTKEY_SHOW_S
        return Action.READ

    def fail(self, now: float) -> None:
        """Take in that a read found nothing. After the hotkey there may be no reward screen at all, so the message only stays for a moment.

        Args:
            now: The current time in seconds.
        """
        if self.is_open and self._by_hotkey:
            self._deadline = now + HOTKEY_FAILED_S

    def tick(self, now: float) -> Action | None:
        """Check the deadline. Call this about twice a second.

        Args:
            now: The current time in seconds.

        Returns:
            `HIDE` once when the time is up, otherwise `None`.
        """
        return self.close() if self._deadline is not None and now >= self._deadline else None

    def close(self) -> Action | None:
        """Mark the screen as closed.

        Returns:
            `HIDE`, or `None` when no screen was open.
        """
        if self._deadline is None:
            return None
        self._deadline = None
        return Action.HIDE
