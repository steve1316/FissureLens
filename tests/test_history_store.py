"""Check what the history tables keep, add up and export."""

import csv
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest

from api.history import store
from api.history.export import HEADER
from api.history.export import write_csv
from api.history.store import Offer
from api.history.store import Totals
from api.store.db import SCHEMA_VERSION
from api.store.db import open_db

# The tables as version 2 made them, before there was a history.
VERSION_2 = """
CREATE TABLE price (item TEXT NOT NULL, kind TEXT NOT NULL, platinum REAL NOT NULL, volume INTEGER NOT NULL, fetched_at REAL NOT NULL, PRIMARY KEY (item, kind));
CREATE TABLE setting (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT INTO price VALUES ('Lex Prime Barrel', 'sold', 4.5, 30, 1000);
INSERT INTO setting VALUES ('best_rule', 'ducats');
PRAGMA user_version = 2;
"""
PID = 7
# When the game started, as a Unix time.
STARTED_AT = datetime(2026, 12, 18, 21, 0).timestamp()
BARREL = Offer(0, "Lex Prime Barrel", 4.5, "sold", None, 15, 30)
UNSURE = Offer(1, None, None, None, "unsure", None, None)
STOCK = Offer(2, "Rauta Prime Stock", 18, "asking", "asking", 45, 6)


@pytest.fixture
def db(tmp_path: Path) -> sqlite3.Connection:
    """Give each test an empty database.

    Args:
        tmp_path: A new folder from pytest.

    Yields:
        The open database.
    """
    with closing(open_db(tmp_path / "history.db")) as db:
        yield db


def add_screen(db: sqlite3.Connection, run: int, minute: int, pick: int, source: str) -> int:
    """Save a screen with three rewards and settle its pick.

    Args:
        db: The open database.
        run: The run's id.
        minute: How long after the run's start it opened.
        pick: The picked reward's place.
        source: How the pick is known.

    Returns:
        The screen's id.
    """
    screen = store.save_screen(db, run, STARTED_AT + minute * 60, 5400, [BARREL, UNSURE, STOCK], pick)
    store.set_pick(db, screen, pick, source)
    return screen


def test_old_database_gets_history(tmp_path: Path) -> None:
    """A database from before the history keeps its prices and settings.

    Args:
        tmp_path: A new folder from pytest.
    """
    path = tmp_path / "old.db"
    with closing(sqlite3.connect(path)) as old:
        old.executescript(VERSION_2)
    with closing(open_db(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)
        assert db.execute("SELECT * FROM price").fetchall() == [("Lex Prime Barrel", "sold", 4.5, 30, 1000)]
        assert db.execute("SELECT * FROM setting").fetchall() == [("best_rule", "ducats")]
        assert store.list_runs(db) == []


def test_totals_and_assumed(db: sqlite3.Connection) -> None:
    """Only picked rewards count, in whole platinum as shown. One without a price adds nothing, and both kinds of guess are assumed.

    Args:
        db: The open database.
    """
    run = store.start_run(db, PID, STARTED_AT, STARTED_AT)
    add_screen(db, run, 1, 0, store.SEEN)
    add_screen(db, run, 2, 1, store.PLAYER)
    add_screen(db, run, 3, 2, store.ASSUMED_BEST)
    add_screen(db, run, 4, 0, store.ASSUMED_LEFT)
    assert store.run_totals(db, run) == Totals(28, 23, 75)
    assert store.totals(db) == Totals(28, 23, 75)
    assert store.totals(db, since=STARTED_AT + 150) == Totals(23, 23, 60)
    assert store.totals(db, without=run) == Totals(0, 0, 0)
    assert [(summary.relics, summary.platinum, summary.assumed) for summary in store.list_runs(db)] == [(4, 28, 23)]
    assert store.list_runs(db, without=run) == []


def test_reread_replaces_offers(db: sqlite3.Connection) -> None:
    """A newer reading replaces the rewards, and a pick that was not guessed stays for as long as its card exists.

    Args:
        db: The open database.
    """
    run = store.start_run(db, PID, STARTED_AT, STARTED_AT)
    screen = store.save_screen(db, run, STARTED_AT, None, [BARREL, UNSURE], 0)
    store.replace_offers(db, screen, 60, [BARREL, UNSURE, STOCK], 2)
    [saved] = store.run_screens(db, run)
    assert (saved["pick"], saved["pick_source"], [offer["item"] for offer in saved["offers"]]) == (2, store.ASSUMED_BEST, ["Lex Prime Barrel", None, "Rauta Prime Stock"])

    store.set_pick(db, screen, 1, store.PLAYER)
    store.replace_offers(db, screen, 60, [BARREL, UNSURE, STOCK], 2)
    assert store.run_screens(db, run)[0]["pick"] == 1
    store.replace_offers(db, screen, 60, [BARREL], 0)
    [saved] = store.run_screens(db, run)
    assert (saved["pick"], saved["pick_source"]) == (0, store.ASSUMED_BEST)


def test_only_the_player_overrules_the_player(db: sqlite3.Connection) -> None:
    """What the player set stays, and a reward that is not there cannot be picked.

    Args:
        db: The open database.
    """
    screen = add_screen(db, store.start_run(db, PID, STARTED_AT, STARTED_AT), 1, 0, store.PLAYER)
    assert not store.set_pick(db, screen, 2, store.SEEN)
    assert not store.set_pick(db, screen, 3, store.PLAYER)
    assert not store.set_pick(db, screen + 1, 0, store.PLAYER)
    assert store.set_pick(db, screen, 2, store.PLAYER)


def test_run_without_a_known_end(db: sqlite3.Connection) -> None:
    """A run that nobody saw end stops at its last screen, or at its start when it has none.

    Args:
        db: The open database.
    """
    run, empty = store.start_run(db, PID, STARTED_AT, STARTED_AT), store.start_run(db, PID + 1, STARTED_AT, STARTED_AT)
    add_screen(db, run, 9, 0, store.SEEN)
    assert {open_run.id for open_run in store.open_runs(db)} == {run, empty}
    store.end_run(db, run)
    store.end_run(db, empty)
    assert store.open_runs(db) == []
    assert {summary.id: summary.ended_at for summary in store.list_runs(db)} == {run: STARTED_AT + 540, empty: STARTED_AT}


def test_delete_cascades(db: sqlite3.Connection) -> None:
    """Nothing of a deleted run stays, and its id is never used again.

    Args:
        db: The open database.
    """
    run = store.start_run(db, PID, STARTED_AT, STARTED_AT)
    screen = add_screen(db, run, 1, 0, store.SEEN)
    assert store.delete_run(db, run, STARTED_AT + 60)
    assert not store.delete_run(db, run, STARTED_AT + 60)
    assert [db.execute(f"SELECT COUNT(*) FROM {table}").fetchone() for table in ("run", "reward_screen", "offer")] == [(0,)] * 3
    assert store.run_screens(db, run) is None
    # The recorder can still hold the screen of a run that was just deleted.
    store.replace_offers(db, screen, 60, [BARREL], 0)
    assert db.execute("SELECT COUNT(*) FROM offer").fetchone() == (0,)
    assert store.start_run(db, PID, STARTED_AT, STARTED_AT) > run


def test_csv(db: sqlite3.Connection, tmp_path: Path) -> None:
    """The file opens in Excel with the right letters, and an unsure reward leaves its name and price empty.

    Args:
        db: The open database.
        tmp_path: A new folder from pytest.
    """
    run, other = store.start_run(db, PID, STARTED_AT, STARTED_AT), store.start_run(db, PID + 1, STARTED_AT, STARTED_AT)
    add_screen(db, run, 5, 1, store.ASSUMED_LEFT)
    add_screen(db, other, 6, 1, store.SEEN)
    path = tmp_path / "\u00dcbersicht" / "history.csv"
    path.parent.mkdir()
    write_csv(store.export_rows(db, other), path)
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open(encoding="utf-8-sig", newline="") as file:
        header, *lines = csv.reader(file)
    assert tuple(header) == HEADER
    times = ["2026-12-18 21:00", "2026-12-18 21:05"]
    assert lines == [
        [*times, "1", "Lex Prime Barrel", "4.5", "sold", "", "15", "30", "1.5", "no", "assumed far left"],
        [*times, "2", "", "", "", "unsure", "", "", "", "yes", "assumed far left"],
        [*times, "3", "Rauta Prime Stock", "18", "asking", "asking", "45", "", "1.5", "no", "assumed far left"],
    ]


def test_delete_keeps_later_screens(db: sqlite3.Connection) -> None:
    """A relic that came after the click on delete is not what the player deleted. It gets a run of its own.

    Args:
        db: The open database.
    """
    run = store.start_run(db, PID, STARTED_AT, STARTED_AT)
    add_screen(db, run, 10, 0, store.SEEN)
    later = add_screen(db, run, 30, 0, store.SEEN)
    assert store.delete_run(db, run, STARTED_AT + 20 * 60)
    [fresh] = store.list_runs(db)
    assert (fresh.id != run, fresh.started_at, fresh.relics) == (True, STARTED_AT + 30 * 60, 1)
    assert [screen["id"] for screen in store.run_screens(db, fresh.id)] == [later]
    assert store.find_run(db, PID, STARTED_AT) == fresh.id
