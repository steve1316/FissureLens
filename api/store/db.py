"""The app's SQLite file and where it lives.

Player data goes to `%LOCALAPPDATA%/FissureLens`, because the app is one exe that may lie in a folder where it cannot write.
"""

import os
import sqlite3
from pathlib import Path

DB_NAME = "fissurelens.db"
# `yarn rehearse` saves its made-up rewards here, so they never count as the player's.
REHEARSAL_DB_NAME = "rehearsal.db"
SCHEMA_VERSION = 3

TABLES = """
CREATE TABLE IF NOT EXISTS price (
    item TEXT NOT NULL,
    kind TEXT NOT NULL,
    platinum REAL NOT NULL,
    volume INTEGER NOT NULL,
    fetched_at REAL NOT NULL,
    PRIMARY KEY (item, kind)
);
CREATE TABLE IF NOT EXISTS setting (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS run (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_pid INTEGER NOT NULL,
    game_started_at REAL NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL
);
CREATE TABLE IF NOT EXISTS reward_screen (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES run (id) ON DELETE CASCADE,
    opened_at REAL NOT NULL,
    price_age_s INTEGER,
    pick INTEGER NOT NULL,
    pick_source TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS reward_screen_run ON reward_screen (run_id);
CREATE TABLE IF NOT EXISTS offer (
    screen_id INTEGER NOT NULL REFERENCES reward_screen (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    item TEXT,
    platinum REAL,
    price_kind TEXT,
    note TEXT,
    ducats INTEGER,
    volume INTEGER,
    PRIMARY KEY (screen_id, position)
);
"""


def default_data_dir() -> Path:
    """Get the folder for all player data.

    Returns:
        The folder, which may not exist yet.
    """
    return Path(os.environ["LOCALAPPDATA"]) / "FissureLens"


def open_db(path: Path) -> sqlite3.Connection:
    """Open the database, and create it on first use.

    Args:
        path: The database file.

    Returns:
        The open connection.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode = WAL")
    # SQLite only deletes a run's screens and offers with it when each connection asks for that.
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(TABLES)
    db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return db
