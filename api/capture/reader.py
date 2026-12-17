"""Read the reward screen again and again until the answer settles.

The titles fade in, so the first look can be half finished. Two equal reads in a row mean that they are done.
"""

from collections.abc import Callable
from typing import NamedTuple

from api.ocr.engine import Strip
from api.pipeline import Reading

# Wait between tries while nothing is found.
EMPTY_WAIT_S = 0.1
# How long an unsure card may hold back the others.
UNSURE_WAIT_S = 1.0
# How long to look for titles after "Got rewards".
SIGNAL_LIMIT_S = 8.0
# How long to look after the hotkey. The player is watching the screen, so a quick answer matters more.
HOTKEY_LIMIT_S = 2.0
# No pixel of a black picture is brighter than this, out of 255.
BLACK = 8


class Outcome(NamedTuple):
    """How a read ended."""

    # `None` when nothing was found or the read was canceled.
    reading: Reading | None
    # Why there is no reading: `no_rewards`, `black` when the picture had nothing in it, or `canceled`.
    reason: str | None
    # How many times the strip was read.
    reads: int
    # From the start to the end of the first read that found rewards. 0 when none did.
    first_ms: int


def read_until_stable(grab: Callable[[], Strip], read: Callable[[Strip], Reading], canceled: Callable[[], bool], limit_s: float, clock: Callable[[], float], sleep: Callable[[float], None]) -> Outcome:
    """Read until two reads in a row agree.

    Args:
        grab: Copies the title strip.
        read: Turns a strip into rewards.
        canceled: Says whether to stop, because the screen closed or a newer read is waiting.
        limit_s: When to give up, in seconds.
        clock: Gives the current time in seconds.
        sleep: Waits for a number of seconds.

    Returns:
        The rewards, or why there are none.
    """
    started = clock()
    last_names, first_at, reads = None, None, 0

    def finish(reading: Reading | None, reason: str | None) -> Outcome:
        """Pack up the result.

        Args:
            reading: What was read, if anything.
            reason: Why nothing was.

        Returns:
            The outcome with the counts filled in.
        """
        return Outcome(reading, reason, reads, round(((first_at or started) - started) * 1000))

    while not canceled():
        strip = grab()
        reading = read(strip)
        reads += 1
        now = clock()
        names = [reward.item and reward.item.name for reward in reading.rewards]
        if names:
            first_at = first_at or now
            settled = all(names) or now - first_at >= UNSURE_WAIT_S
            if names == last_names and settled:
                return finish(reading, None)
        last_names = names
        if now - started >= limit_s:
            return finish(None, "no_rewards" if strip.pixels.max() > BLACK else "black")
        if not names:
            sleep(EMPTY_WAIT_S)
    return finish(None, "canceled")
