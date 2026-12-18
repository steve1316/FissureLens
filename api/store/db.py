"""The app's SQLite file and where it lives.

Player data goes to `%LOCALAPPDATA%/FissureLens`, because the app installs to Program Files and cannot write there.
"""

import os
import sqlite3
from pathlib import Path

DB_NAME = "fissurelens.db"
SCHEMA_VERSION = 2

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
    db.executescript(TABLES)
    db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return db
