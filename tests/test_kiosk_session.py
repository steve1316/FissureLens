"""Check when a Ducat Kiosk session begins, pauses and ends."""

import pytest

from api.kiosk.session import PAUSED_LIMIT_S
from api.kiosk.session import Session
from api.kiosk.session import Step
from api.trigger.lines import Signal


def test_a_visit_from_the_games_lines() -> None:
    """The kiosk's own line opens a session, a filled grid is read, and the closing line ends it. A second visit has a new number."""
    session = Session()
    assert [session.signal(signal) for signal in (Signal.KIOSK_OPEN, Signal.KIOSK_FILLED, Signal.KIOSK_OPEN, Signal.HUD_OFF)] == [Step.OPEN, Step.READ, None, Step.CLOSE]
    assert (session.is_open, session.number) == (False, 1)
    assert (session.signal(Signal.KIOSK_OPEN), session.number) == (Step.OPEN, 2)


@pytest.mark.parametrize("signal", [Signal.KIOSK_FILLED, Signal.HUD_OFF, Signal.OPEN, Signal.GOT, Signal.CLOSE])
def test_other_screens_do_nothing(signal: Signal) -> None:
    """Other inventory screens send two of the kiosk's lines, and they never open a session.

    Args:
        signal: A line that is not about the kiosk opening.
    """
    session = Session()
    assert (session.signal(signal), session.is_open, session.close()) == (None, False, None)


def test_a_covered_kiosk_pauses() -> None:
    """The amount dialog hides the kiosk for a moment. That is a pause, and only a change is worth a step."""
    session = Session()
    session.start()
    assert [session.seen(there, 1) for there in (True, False, False, True, True)] == [None, Step.PAUSE, None, Step.RESUME, None]


def test_a_long_pause_ends_the_session() -> None:
    """A missed closing line leaves a session that is paused forever, so time ends it. A kiosk in sight never times out."""
    session = Session()
    session.start()
    assert session.tick(10 * PAUSED_LIMIT_S) is None
    session.seen(False, 100)
    assert [session.tick(now) for now in (99 + PAUSED_LIMIT_S, 100 + PAUSED_LIMIT_S)] == [None, Step.CLOSE]
    assert session.seen(True, 300) is None


def test_the_hotkey_reads_a_running_session_again() -> None:
    """The hotkey finds the kiosk on screen, so a pause is over too."""
    session = Session()
    assert session.start() is Step.OPEN
    session.seen(False, 1)
    assert (session.start(), session.is_paused, session.number) == (Step.READ, False, 1)
