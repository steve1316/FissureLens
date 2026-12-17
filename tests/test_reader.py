"""Check when the reader trusts what it sees, with a made-up clock and made-up reads."""

from types import SimpleNamespace

import numpy as np

from api.capture.reader import SIGNAL_LIMIT_S
from api.capture.reader import Outcome
from api.capture.reader import read_until_stable
from api.catalog.catalog import Item
from api.layout.fit import Layout
from api.pipeline import Reading
from api.pipeline import Reward

# How long one made-up read takes. Floats hold this number exactly, so the counts below are exact too.
READ_S = 0.25


def run(*reads: list[str | None], cancel_at: float = float("inf"), brightest: int = 255) -> Outcome:
    """Run the reader over made-up reads.

    Args:
        reads: The names that each read finds, where `None` is an unsure card. The last one repeats for good.
        cancel_at: When the read is canceled, in seconds from its start.
        brightest: The brightest pixel of every picture.

    Returns:
        How it ended.
    """
    now, left = 0.0, list(reads)
    strip = SimpleNamespace(pixels=np.array([0, brightest], np.uint8))

    def sleep(seconds: float) -> None:
        """Move the clock instead of waiting.

        Args:
            seconds: How far.
        """
        nonlocal now
        now += seconds

    def read(_: object) -> Reading:
        """Give the next read.

        Returns:
            The rewards it found.
        """
        sleep(READ_S)
        names = left.pop(0) if len(left) > 1 else left[0]
        return Reading(Layout(1, len(names)), [Reward(index, name and Item(name, name, name, 0, False), 100, None) for index, name in enumerate(names)])

    return read_until_stable(lambda: strip, read, lambda: now >= cancel_at, SIGNAL_LIMIT_S, lambda: now, sleep)


def names_of(outcome: Outcome) -> list[str | None]:
    """Get the names of an outcome.

    Args:
        outcome: How a read ended.

    Returns:
        The names, left to right, where `None` is an unsure card.
    """
    return [reward.item and reward.item.name for reward in outcome.reading.rewards]


def test_read_until_stable() -> None:
    """Titles that are still fading in change from read to read, and only two equal reads count."""
    outcome = run([], ["a"], ["a", "b"], ["a", "b"])
    assert (names_of(outcome), outcome.reads) == (["a", "b"], 4)


def test_unsure_card_waits_one_second() -> None:
    """An unsure card gets a second to become clear, and then the others are shown without it."""
    assert names_of(run(["a", None], ["a", None], ["a", "b"])) == ["a", "b"]
    outcome = run(["a", None])
    assert (names_of(outcome), outcome.reads) == (["a", None], 5)


def test_read_gives_up() -> None:
    """A screen without rewards ends after 8 s, and a canceled read ends at once."""
    outcome = run([])
    assert (outcome.reading, outcome.reason, outcome.reads) == (None, "no_rewards", 24)
    assert run(["a", None], cancel_at=0.5) == Outcome(None, "canceled", 2, 250)


def test_black_picture_has_its_own_reason() -> None:
    """Windows gives a black picture of a fullscreen game, and the player has to hear that."""
    assert run([], brightest=8).reason == "black"
