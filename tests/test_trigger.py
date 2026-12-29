"""Check which game log lines count, and when a reward screen opens and closes.

Every log line here is made up. Real ones hold player names and never belong in this repo.
"""

from pathlib import Path

import pytest

from api.trigger.lines import Signal
from api.trigger.lines import find_signal
from api.trigger.log_tail import LogTail
from api.trigger.screen import Action
from api.trigger.screen import Screen

GOT_LINE = b"2.0 Script [Info]: ProjectionRewardChoice.lua: Got rewards\r\n"


@pytest.mark.parametrize(
    ("line", "signal"),
    [
        (b"1.0 Sys [Info]: VoidProjections: OpenVoidProjectionRewardScreenRMI", Signal.OPEN),
        (GOT_LINE, Signal.GOT),
        (b"3.0 Script [Info]: ProjectionRewardChoice.lua: Relic reward screen shut down", Signal.CLOSE),
        (b"4.0 Script [Info]: InventoryTest.lua: InventoryTest - CurrMode: Selling Prime Parts", Signal.KIOSK_OPEN),
        (b"5.0 Script [Info]: InventoryTest.lua: PopulateGrid complete", Signal.KIOSK_FILLED),
        (b"6.0 Script [Info]: InventoryTest.lua: DBG: HudVis 0", Signal.HUD_OFF),
        (b"7.0 Script [Info]: InventoryTest.lua: InventoryTest - CurrMode: Selling", None),
        (b"8.0 Script [Info]: ProjectionsCountdown.lua: Initialize timer 15", None),
        (b"", None),
    ],
)
def test_signals(line: bytes, signal: Signal | None) -> None:
    """Only our own lines count, and the inventory's other modes are not the kiosk.

    Args:
        line: A line from the game.
        signal: What it should mean.
    """
    assert find_signal(line) is signal


def test_extra_close_is_ignored() -> None:
    """The game can say twice that a screen closed."""
    screen = Screen()
    signals = [Signal.OPEN, Signal.GOT, Signal.CLOSE, Signal.CLOSE]
    assert [screen.signal(signal, now) for now, signal in enumerate(signals)] == [Action.PREPARE, Action.READ, Action.HIDE, None]


def test_deadline_starts_at_got() -> None:
    """A screen whose closing line is missed goes away 17 s after its rewards, however long those took."""
    screen = Screen()
    screen.signal(Signal.OPEN, 0)
    screen.signal(Signal.GOT, 5.45)
    assert [screen.tick(now) for now in (22.4, 22.5, 23)] == [None, Action.HIDE, None]


def test_open_without_got_expires() -> None:
    """A screen that never gets its rewards does not stay open, or it would hold back the prices for good."""
    screen = Screen()
    screen.signal(Signal.OPEN, 0)
    assert [screen.tick(now) for now in (29.9, 30)] == [None, Action.HIDE]
    assert not screen.is_open


def test_hotkey_while_open() -> None:
    """The hotkey reads the open screen again. It is still the same screen with the same deadline."""
    screen = Screen()
    screen.signal(Signal.GOT, 0)
    assert screen.hotkey(10) is Action.READ
    assert screen.number == 1
    assert [screen.tick(now) for now in (16.9, 17)] == [None, Action.HIDE]


def test_second_hotkey_gets_its_full_time() -> None:
    """Without the game's lines every press counts anew, or prices read by a second press would vanish early."""
    screen = Screen()
    screen.hotkey(0)
    screen.hotkey(13)
    assert screen.number == 1
    assert [screen.tick(now) for now in (27.9, 28)] == [None, Action.HIDE]


def test_a_message_after_the_hotkey_is_short() -> None:
    """The hotkey found nothing, so the message goes after 3 seconds. A real reward screen keeps its own time."""
    screen = Screen()
    screen.hotkey(0)
    screen.fail(1)
    assert [screen.tick(now) for now in (3.9, 4)] == [None, Action.HIDE]
    screen.signal(Signal.GOT, 10)
    screen.fail(11)
    assert screen.tick(20) is None


def test_log_tail_survives_restart(tmp_path: Path) -> None:
    """Old lines are skipped, a line split over two reads counts once, and a new log is read from its start.

    Args:
        tmp_path: A new folder from pytest.
    """
    path, found = tmp_path / "EE.log", []
    path.write_bytes(GOT_LINE * 3)
    tail = LogTail(path, found.append)
    tail.poll()
    assert found == []

    for part in (GOT_LINE[:40], GOT_LINE[40:]):
        with path.open("ab") as file:
            file.write(part)
        tail.poll()
    assert found == [Signal.GOT]

    path.write_bytes(GOT_LINE)
    tail.poll()
    assert found == [Signal.GOT] * 2
