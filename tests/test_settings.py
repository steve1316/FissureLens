"""Check that the player's settings survive, whatever the database looks like."""

from contextlib import closing
from pathlib import Path

import pytest

from api.store.db import open_db
from api.store.settings import DUCATS
from api.store.settings import TRAY
from api.store.settings import Settings
from api.store.settings import load_settings
from api.store.settings import save_settings


def test_settings_survive_restart(tmp_path: Path) -> None:
    """What was saved is there the next time, and the first start has the defaults.

    Args:
        tmp_path: A new folder from pytest.
    """
    chosen = Settings(DUCATS, {"version": 1, "look": {"size": 110}}, "Ctrl+F7", True, "1.0.0", TRAY, False, {15: 6, 25: 7, 45: 8, 65: 9, 100: 999})
    with closing(open_db(tmp_path / "test.db")) as db:
        assert load_settings(db) == Settings()
        assert load_settings(db, "Ctrl+F8").hotkey == "Ctrl+F8"
        save_settings(db, chosen)
    with closing(open_db(tmp_path / "test.db")) as db:
        assert load_settings(db) == chosen


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("best_rule", "luck"),
        ("overlay", "{broken"),
        ("overlay", "[1]"),
        ("hotkey", ""),
        ("hotkey", "F" * 41),
        ("setup_done", "yes"),
        ("seen_version", "1" * 21),
        ("minimize_to", "dock"),
        ("kiosk_on", "yes"),
        ("kiosk_limits", "{broken"),
        ("kiosk_limits", '{"15": 5}'),
        ("kiosk_limits", '{"15": 0, "25": 5, "45": 10, "65": 10, "100": 20}'),
        ("kiosk_limits", '{"15": true, "25": 5, "45": 10, "65": 10, "100": 20}'),
    ],
)
def test_damaged_value_has_its_default(tmp_path: Path, key: str, value: str) -> None:
    """One damaged value does not take the others with it.

    Args:
        tmp_path: A new folder from pytest.
        key: The row that is damaged.
        value: What it says.
    """
    chosen = Settings(DUCATS, {"version": 1}, "Ctrl+F7", True, "1.0.0", TRAY, False, {15: 6, 25: 7, 45: 8, 65: 9, 100: 999})
    with closing(open_db(tmp_path / "test.db")) as db:
        save_settings(db, chosen)
        db.execute("UPDATE setting SET value = ? WHERE key = ?", (value, key))
        assert load_settings(db) == chosen._replace(**{key: Settings()._asdict()[key]})


def test_old_database_keeps_prices(tmp_path: Path) -> None:
    """A database from before the settings opens with its prices.

    Args:
        tmp_path: A new folder from pytest.
    """
    with closing(open_db(tmp_path / "test.db")) as db, db:
        db.execute("DROP TABLE setting")
        db.execute("PRAGMA user_version = 1")
        db.execute("INSERT INTO price VALUES ('a', 'sold', 10, 5, 0)")
    with closing(open_db(tmp_path / "test.db")) as db:
        assert load_settings(db) == Settings()
        assert db.execute("SELECT item FROM price").fetchall() == [("a",)]
