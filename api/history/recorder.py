"""Save every reward screen, and watch its cards until it closes to see which one the player picks.

All of it happens on one thread with its own database connection. The service only drops messages in a queue, so prices never wait for the disk or for
a look at the cards.
"""

import logging
import queue
import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from api.capture.grab import grab_screen
from api.capture.window import find_game
from api.capture.window import is_hidden
from api.capture.window import process_started_at
from api.history import store
from api.history.picks import corner_boxes
from api.history.picks import decide_pick
from api.history.picks import find_marked
from api.history.store import Offer
from api.history.store import Totals
from api.prices.book import ASKING
from api.prices.book import SOLD
from api.store.db import open_db

# How often to look at the cards while a screen is open.
WATCH_S = 0.25
# How often to check that the game still runs while no screen is open.
CHECK_S = 5
# The same rewards within this time are the same screen, such as when the hotkey was faster than the game's log. The next relic takes minutes.
SAME_SCREEN_S = 20

log = logging.getLogger("fissurelens")


class Game(NamedTuple):
    """One start of the game."""

    pid: int
    # As a Unix time. Windows uses process ids again, so the id alone is not enough.
    started_at: float


class Look(NamedTuple):
    """One look at the cards' corners."""

    # Whether all of them could be seen.
    in_view: bool
    # The place of the card with the mark, or `None`.
    marked: int | None


@dataclass
class OpenScreen:
    """The last reward screen, which may have closed already."""

    # The service's number for it.
    number: int
    # Its row in the database.
    row: int
    opened_at: float
    # The `rewards_read` event, for the cards' places and names.
    event: dict
    # The place of the card that the overlay called the best one.
    best: int
    # When the watch started, on the `time.monotonic` clock.
    watched_from: float
    last_seen: int | None = None
    always_in_view: bool = True
    # Whether our own prices lie over the corners. The copy of the screen shows them, so nothing seen there counts.
    is_covered: bool = False
    is_open: bool = True


def make_offers(cards: list[dict]) -> list[Offer]:
    """Turn the overlay's cards into rows.

    Args:
        cards: The cards of a `rewards_read` event.

    Returns:
        One offer per card.
    """
    offers = []
    for position, card in enumerate(cards):
        kind = None if card["platinum"] is None else ASKING if card["note"] == "asking" else SOLD
        offers.append(Offer(position, card["name"], card["platinum"], kind, card["note"], card["ducats"], card["volume"]))
    return offers


def is_same(cards: list[dict], others: list[dict]) -> bool:
    """Check whether two readings can be of the same screen.

    Args:
        cards: The cards of one reading.
        others: The cards of the other one.

    Returns:
        Whether they have the same rewards. A name that one of them was unsure about fits any other.
    """
    return len(cards) == len(others) and all(None in (one["name"], other["name"]) or one["name"] == other["name"] for one, other in zip(cards, others, strict=True))


def look_at_corners(event: dict, title: str | None) -> Look:
    """Look at the cards' corners on the screen.

    Args:
        event: The `rewards_read` event with the cards' places.
        title: The window title to look for in place of the game. Only the rehearsal has one.

    Returns:
        What was seen.
    """
    game, area = find_game(title), event["window"]
    # In a window of another size the cards are somewhere else, and the service is about to find them again.
    if not game or not area or (game.width, game.height) != (area["width"], area["height"]):
        return Look(False, None)
    boxes = corner_boxes(event["cards"], event["scale"])
    first, last = boxes[0], boxes[-1]
    if is_hidden(game, [((box.left + box.right) // 2, (box.top + box.bottom) // 2) for box in boxes]):
        return Look(False, None)
    try:
        band = grab_screen(game.left + first.left, game.top + first.top, last.right - first.left, last.bottom - first.top)
    except OSError:
        # Windows refuses while the screen is locked.
        return Look(False, None)
    return Look(True, find_marked(band, boxes))


class Recorder:
    """Keeps the reward history up to date."""

    def __init__(self, db_path: Path, title: str | None, notify: Callable[[], None], look: Callable[[dict, str | None], Look] = look_at_corners) -> None:
        """Set it up without starting it.

        Args:
            db_path: The database file.
            title: The window title to look for in place of the game. Only the rehearsal has one.
            notify: Called after something was saved, changed or deleted. It runs on the recorder's thread.
            look: Looks at the cards. Tests pass their own.
        """
        self._db_path = db_path
        self._title = title
        self._notify = notify
        self._look = look
        self._messages: queue.SimpleQueue[tuple] = queue.SimpleQueue()
        # The game that the last screen came from. It stays after its run was deleted, to tell a second run from the first.
        self._game: Game | None = None
        # The running run, or `None` before its first relic.
        self._run: int | None = None
        self._screen: OpenScreen | None = None
        self._totals: Totals | None = None

    @property
    def totals(self) -> Totals | None:
        """The running run's totals, or `None` before its first relic. Any thread can read it."""
        return self._totals

    def start(self) -> None:
        """Start the thread. It ends with the process."""
        threading.Thread(target=self._work, name="history", daemon=True).start()

    def on_read(self, event: dict, pid: int, opened_at: float) -> None:
        """Save a screen that was read, or a newer reading of it.

        Args:
            event: The `rewards_read` event.
            pid: The game's process id.
            opened_at: When the screen opened, as a Unix time.
        """
        self._messages.put((self._save, event, pid, opened_at))

    def on_covered(self, number: int) -> None:
        """Stop looking for the mark on a screen, because the prices lie over the corners.

        Args:
            number: The service's number for the screen.
        """
        self._messages.put((self._cover, number))

    def on_closed(self, number: int) -> None:
        """Settle a screen's pick.

        Args:
            number: The service's number for the screen. Nothing happens when its rewards were never read.
        """
        self._messages.put((self._close, number))

    def reload(self) -> None:
        """Catch up after the player changed or deleted something."""
        self._messages.put((self._add_up,))

    def _work(self) -> None:
        """Handle messages, and look at the cards and for the game in between. This thread never ends, or later relics would be lost."""
        with closing(open_db(self._db_path)) as db:
            self._resume(db)
            while True:
                watching = self._screen is not None and self._screen.is_open
                try:
                    handle, *values = self._messages.get(timeout=WATCH_S if watching else CHECK_S)
                except queue.Empty:
                    handle, values = self._watch if watching else self._check_game, []
                try:
                    handle(db, *values)
                except Exception:
                    log.exception("The history tripped")

    def _resume(self, db: sqlite3.Connection) -> None:
        """Go on with the run of a game that still runs, and end the others. Their games closed while the app was not running.

        Args:
            db: The open database.
        """
        for run in store.open_runs(db):
            if process_started_at(run.pid) == run.game_started_at:
                self._game, self._run = Game(run.pid, run.game_started_at), run.id
                self._totals = store.run_totals(db, run.id)
            else:
                store.end_run(db, run.id)

    def _save(self, db: sqlite3.Connection, event: dict, pid: int, opened_at: float) -> None:
        """Save a screen, or replace what an earlier reading of it said.

        Args:
            db: The open database.
            event: The `rewards_read` event.
            pid: The game's process id.
            opened_at: When the screen opened, as a Unix time.
        """
        # A game that was closed and started again gets a run of its own.
        self._check_game(db)
        started_at = process_started_at(pid)
        if started_at is None:
            log.warning("Screen %d: not saved, because the game has closed", event["screen"])
            return
        game, offers = Game(pid, started_at), make_offers(event["cards"])
        best = next((position for position, card in enumerate(event["cards"]) if card["best"]), 0)
        screen = self._screen
        if screen and (screen.number == event["screen"] or (opened_at - screen.opened_at < SAME_SCREEN_S and is_same(screen.event["cards"], event["cards"]))):
            screen.number, screen.event, screen.best, screen.is_open = event["screen"], event, best, True
            if screen.last_seen is not None and screen.last_seen >= len(offers):
                screen.last_seen = None
            store.replace_offers(db, screen.row, event["price_age_s"], offers, best)
        else:
            if screen and screen.is_open:
                self._close(db, screen.number)
            run_id = store.find_run(db, *game)
            if run_id is None:
                # A second run of the same game means that the player deleted the first one, so its time does not count here.
                run_id = store.start_run(db, *game, opened_at if game == self._game else started_at)
            self._game, self._run = game, run_id
            row = store.save_screen(db, run_id, opened_at, event["price_age_s"], offers, best)
            self._screen = OpenScreen(event["screen"], row, opened_at, event, best, time.monotonic())
        self._add_up(db)

    def _watch(self, db: sqlite3.Connection) -> None:
        """Look at the open screen's cards once.

        Args:
            db: The open database. Nothing is written until the screen closes.
        """
        screen = self._screen
        if screen.is_covered:
            return
        look = self._look(screen.event, self._title)
        screen.always_in_view &= look.in_view
        if look.marked is not None and look.marked != screen.last_seen:
            log.info("Screen %d: the mark is on card %d of %d", screen.number, look.marked + 1, len(screen.event["cards"]))
            screen.last_seen = look.marked

    def _cover(self, db: sqlite3.Connection, number: int) -> None:
        """Forget what was seen on a screen, and do not look again.

        Args:
            db: The open database. It is not needed, but every message gets it.
            number: The service's number for the screen.
        """
        screen = self._screen
        if screen and screen.number == number:
            screen.is_covered, screen.always_in_view, screen.last_seen = True, False, None

    def _close(self, db: sqlite3.Connection, number: int) -> None:
        """Settle a screen's pick.

        Args:
            db: The open database.
            number: The service's number for it.
        """
        screen = self._screen
        if not screen or screen.number != number or not screen.is_open:
            return
        screen.is_open = False
        pick, source = decide_pick(screen.last_seen, screen.always_in_view, time.monotonic() - screen.watched_from, screen.best)
        log.info("Screen %d: card %d counts as picked, %s", number, pick + 1, source)
        store.set_pick(db, screen.row, pick, source)
        self._add_up(db)

    def _check_game(self, db: sqlite3.Connection) -> None:
        """End the running run when its game has closed.

        Args:
            db: The open database.
        """
        if self._run is None or process_started_at(self._game.pid) == self._game.started_at:
            return
        if self._screen and self._screen.is_open:
            self._close(db, self._screen.number)
        store.end_run(db, self._run, time.time())
        self._add_up(db)

    def _add_up(self, db: sqlite3.Connection) -> None:
        """Add the running run up again and tell the windows.

        Args:
            db: The open database.
        """
        # The player can have deleted the run. Relics that came after the click on delete are in a new one then.
        self._run = store.find_run(db, *self._game) if self._game else None
        self._totals = store.run_totals(db, self._run) if self._run is not None else None
        self._notify()
