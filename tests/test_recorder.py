"""Check when the recorder starts and ends runs, and what it saves. No thread, window or game is involved."""

import queue
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

import api.history.recorder
from api.history import store
from api.history.recorder import Look
from api.history.recorder import Recorder
from api.store.db import open_db

PID = 7
# When the game started and when the first screen opened, as Unix times.
STARTED_AT = 1000.0
OPENED_AT = 5000.0
NAMES = ("Lex Prime Barrel", "Rauta Prime Stock", "Fang Prime Blueprint")


class Stage:
    """A recorder whose clock, game and view are set by the test."""

    def __init__(self, path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Set everything up without starting the recorder's thread.

        Args:
            path: The database file.
            monkeypatch: Replaces the clock and the check for the game.
        """
        self.db: sqlite3.Connection = open_db(path)
        self.now = OPENED_AT
        # The start time of every process that runs.
        self.processes = {PID: STARTED_AT}
        self.look = Look(True, None)
        self.notices = 0
        monkeypatch.setattr(api.history.recorder, "time", SimpleNamespace(time=lambda: self.now, monotonic=lambda: self.now))
        monkeypatch.setattr(api.history.recorder, "process_started_at", lambda pid: self.processes.get(pid))
        self.recorder = Recorder(path, None, self.count, lambda event, title: self.look)

    def count(self) -> None:
        """Count how often the windows were told."""
        self.notices += 1

    def handle(self) -> None:
        """Do what the recorder's thread would do with its waiting messages."""
        while True:
            try:
                handle, *values = self.recorder._messages.get_nowait()
            except queue.Empty:
                return
            handle(self.db, *values)

    def read(self, number: int, names: tuple[str | None, ...] = NAMES) -> None:
        """Read a screen that opens now. Its third card is the best one.

        Args:
            number: The service's number for it.
            names: Its rewards.
        """
        cards = [{"name": name, "platinum": 10 * place, "note": None, "ducats": 15, "volume": 9, "best": place == 3} for place, name in enumerate(names, 1)]
        self.recorder.on_read({"screen": number, "cards": cards, "price_age_s": 60}, PID, self.now)
        self.handle()

    def watch(self, look: Look, seconds: float) -> None:
        """Look at the cards once, and let some time pass.

        Args:
            look: What is there to see.
            seconds: How much time passes after it.
        """
        self.look = look
        self.recorder._watch(self.db)
        self.now += seconds

    def close(self, number: int) -> None:
        """Close a screen.

        Args:
            number: The service's number for it.
        """
        self.recorder.on_closed(number)
        self.handle()

    def picks(self) -> list[tuple[int, str]]:
        """Get every saved pick.

        Returns:
            The place and the source, oldest first.
        """
        return self.db.execute("SELECT pick, pick_source FROM reward_screen ORDER BY id").fetchall()


@pytest.fixture
def stage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Stage:
    """Give each test its own recorder.

    Args:
        tmp_path: A new folder from pytest.
        monkeypatch: Replaces the clock and the check for the game.

    Yields:
        The recorder and its surroundings.
    """
    stage = Stage(tmp_path / "history.db", monkeypatch)
    with closing(stage.db):
        yield stage


def test_next_screen_settles_the_last_one(stage: Stage) -> None:
    """A screen whose closing was never noticed keeps its own pick when the next one opens.

    Args:
        stage: The recorder.
    """
    stage.read(1)
    stage.watch(Look(True, 1), 60)
    stage.read(2, NAMES[::-1])
    assert stage.picks() == [(1, store.SEEN), (2, store.ASSUMED_BEST)]
    stage.watch(Look(True, None), 3)
    stage.close(1)
    assert stage.picks()[1] == (2, store.ASSUMED_BEST)
    stage.close(2)
    assert stage.picks() == [(1, store.SEEN), (0, store.ASSUMED_LEFT)]
    assert [(run.started_at, run.ended_at, run.relics) for run in store.list_runs(stage.db)] == [(STARTED_AT, None, 2)]
    assert stage.recorder.totals.platinum == 30
    assert stage.notices == 4


def test_covered_cards_are_not_a_far_left_pick(stage: Stage) -> None:
    """One look that could not see the cards is enough to not know.

    Args:
        stage: The recorder.
    """
    stage.read(1)
    stage.watch(Look(False, None), 5)
    stage.watch(Look(True, None), 5)
    stage.close(1)
    assert stage.picks() == [(2, store.ASSUMED_BEST)]


@pytest.mark.parametrize(("number", "wait_s", "names", "screens"), [(1, 60, NAMES, 1), (2, 5, NAMES, 1), (2, 5, (None, *NAMES[1:]), 1), (2, 5, NAMES[::-1], 2), (2, 60, NAMES, 2)])
def test_a_screen_counts_once(stage: Stage, number: int, wait_s: float, names: tuple[str | None, ...], screens: int) -> None:
    """A second reading replaces the first, also under a new number when it follows at once with the same rewards.

    Args:
        stage: The recorder.
        number: The second reading's number.
        wait_s: The time between the two.
        names: What the second one read.
        screens: How many screens should be saved.
    """
    stage.read(1)
    stage.now += wait_s
    stage.read(number, names)
    assert len(stage.picks()) == screens
    assert [run.relics for run in store.list_runs(stage.db)] == [screens]


def test_changes_while_the_run_goes_on(stage: Stage) -> None:
    """The player's pick stays when the screen closes, and a relic after the run was deleted starts a new run.

    Args:
        stage: The recorder.
    """
    stage.read(1)
    [run] = store.list_runs(stage.db)
    [screen] = store.run_screens(stage.db, run.id)
    store.set_pick(stage.db, screen["id"], 0, store.PLAYER)
    stage.watch(Look(True, 1), 3)
    stage.close(1)
    assert stage.picks() == [(0, store.PLAYER)]

    store.delete_run(stage.db, run.id, stage.now)
    stage.recorder.reload()
    stage.handle()
    assert stage.recorder.totals is None
    stage.now += 60
    stage.read(2)
    [fresh] = store.list_runs(stage.db)
    assert (fresh.id != run.id, fresh.started_at, fresh.relics) == (True, stage.now, 1)


def test_game_that_closes_ends_its_run(stage: Stage) -> None:
    """A crash on the reward screen keeps the relic, and the game's next start gets a run of its own.

    Args:
        stage: The recorder.
    """
    stage.read(1)
    stage.now += 1
    del stage.processes[PID]
    stage.recorder._check_game(stage.db)
    assert stage.picks() == [(2, store.ASSUMED_BEST)]
    assert store.list_runs(stage.db)[0].ended_at == stage.now
    assert stage.recorder.totals is None

    # Windows can give the new game the old one's process id.
    stage.processes[PID] = stage.now + 30
    stage.now += 90
    stage.read(2)
    assert [run.relics for run in store.list_runs(stage.db)] == [1, 1]
    stage.processes.clear()
    stage.read(3)
    assert len(stage.picks()) == 2


def test_app_restart(stage: Stage) -> None:
    """After a restart of the app only the run of a game that still runs goes on.

    Args:
        stage: The recorder.
    """
    dead = store.start_run(stage.db, PID + 1, STARTED_AT, STARTED_AT)
    alive = store.start_run(stage.db, PID, STARTED_AT, STARTED_AT)
    stage.recorder._resume(stage.db)
    assert [run.id for run in store.open_runs(stage.db)] == [alive]
    assert {run.id: run.ended_at for run in store.list_runs(stage.db)}[dead] == STARTED_AT
    stage.read(1)
    assert [run.relics for run in store.list_runs(stage.db) if run.id == alive] == [1]


def test_reused_process_id(stage: Stage) -> None:
    """Another program can have the closed game's process id, also while the app was not running.

    Args:
        stage: The recorder.
    """
    stage.read(1)
    stage.processes[PID] = OPENED_AT + 60
    stage.recorder._check_game(stage.db)
    assert store.open_runs(stage.db) == []

    store.start_run(stage.db, PID, STARTED_AT + 1, STARTED_AT + 1)
    stage.recorder._resume(stage.db)
    assert store.open_runs(stage.db) == []


def test_marked_card_is_gone_after_a_new_reading(stage: Stage) -> None:
    """A mark on a card that the second reading does not have says nothing about the pick.

    Args:
        stage: The recorder.
    """
    stage.read(1)
    stage.watch(Look(True, 2), 1)
    stage.read(1, NAMES[:2])
    stage.watch(Look(True, None), 3)
    stage.close(1)
    assert stage.picks() == [(0, store.ASSUMED_LEFT)]


def test_relic_while_undo_is_offered(stage: Stage) -> None:
    """The window deletes a run seconds after the click. A relic from those seconds goes on in a run that also ends with the game.

    Args:
        stage: The recorder.
    """
    stage.read(1)
    [run] = store.list_runs(stage.db)
    stage.now += 60
    clicked_at = stage.now - 5
    stage.read(2)
    store.delete_run(stage.db, run.id, clicked_at)
    stage.recorder.reload()
    stage.watch(Look(True, 1), 3)
    stage.close(2)
    assert stage.picks() == [(1, store.SEEN)]
    assert stage.recorder.totals.platinum == 20
    stage.processes.clear()
    stage.recorder._check_game(stage.db)
    assert store.open_runs(stage.db) == []


def test_prices_over_the_corners(stage: Stage) -> None:
    """Our own prices can look like a mark or hide it, so nothing that was seen there counts.

    Args:
        stage: The recorder.
    """
    stage.read(1)
    stage.watch(Look(True, 0), 1)
    stage.recorder.on_covered(1)
    stage.handle()
    stage.watch(Look(True, 1), 3)
    stage.close(1)
    assert stage.picks() == [(2, store.ASSUMED_BEST)]

    # The next screen starts afresh, and a late message about the last one means nothing.
    stage.now += 60
    stage.read(2)
    stage.recorder.on_covered(1)
    stage.handle()
    stage.watch(Look(True, 1), 3)
    stage.close(2)
    assert stage.picks()[1] == (1, store.SEEN)
