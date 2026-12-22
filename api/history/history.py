"""What the History window can ask for: the runs, one run's screens, a corrected pick, a deleted run and a CSV file.

Each call opens its own connection, because the web server answers on several threads. The recorder hears about every change, so it can update the
running run's totals and tell the windows.
"""

from contextlib import closing
from datetime import datetime
from datetime import timedelta
from pathlib import Path

from api.history import store
from api.history.export import write_csv
from api.history.recorder import Recorder
from api.store.db import open_db


class History:
    """The saved rewards, as the History window sees them."""

    def __init__(self, db_path: Path, recorder: Recorder) -> None:
        """Set it up.

        Args:
            db_path: The database file.
            recorder: Hears about every change.
        """
        self._db_path = db_path
        self._recorder = recorder

    def overview(self, without: int | None) -> dict:
        """Get every run and the totals.

        Args:
            without: A run to leave out, because the player can still undo its deletion.

        Returns:
            The `runs`, newest first and without their screens, and the totals for `today`, this `week` and `all`. Days follow the computer's clock,
            and weeks start on Monday.
        """
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        monday = midnight - timedelta(days=midnight.weekday())
        with closing(open_db(self._db_path)) as db:
            return {
                "runs": [run._asdict() for run in store.list_runs(db, without)],
                "today": store.totals(db, midnight.timestamp(), without)._asdict(),
                "week": store.totals(db, monday.timestamp(), without)._asdict(),
                "all": store.totals(db, without=without)._asdict(),
            }

    def screens(self, run_id: int) -> list[dict] | None:
        """Get one run's reward screens.

        Args:
            run_id: The run.

        Returns:
            The screens, newest first, or `None` when there is no such run.
        """
        with closing(open_db(self._db_path)) as db:
            return store.run_screens(db, run_id)

    def set_pick(self, screen_id: int, position: int) -> bool:
        """Save which reward the player says they picked.

        Args:
            screen_id: The screen.
            position: The reward's place from the left, starting at 0.

        Returns:
            Whether there is such a reward.
        """
        with closing(open_db(self._db_path)) as db:
            if not store.set_pick(db, screen_id, position, store.PLAYER):
                return False
        self._recorder.reload()
        return True

    def delete_run(self, run_id: int, clicked_at: float) -> bool:
        """Delete a run for good.

        Args:
            run_id: The run.
            clicked_at: When the player clicked on delete, as a Unix time. Later screens stay.

        Returns:
            Whether there was such a run.
        """
        with closing(open_db(self._db_path)) as db:
            if not store.delete_run(db, run_id, clicked_at):
                return False
        self._recorder.reload()
        return True

    def export(self, path: Path, without: int | None) -> None:
        """Save every offer as a CSV file.

        Args:
            path: The file. It is replaced if it exists.
            without: A run to leave out, because the player can still undo its deletion.

        Raises:
            OSError: If the file cannot be written, such as while Excel has it open.
        """
        with closing(open_db(self._db_path)) as db:
            write_csv(store.export_rows(db, without), path)
