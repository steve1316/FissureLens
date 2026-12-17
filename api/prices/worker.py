"""Keep names and prices fresh in the background.

One thread owns the HTTP client and the database connection that writes prices. It looks for old prices on every launch and then every hour, so an app
that stays open all day never shows old ones. The player can also ask for new prices before the old ones expire.
"""

import logging
import threading
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from api.catalog.catalog import Item
from api.catalog.catalog import refresh_catalog
from api.client import create_client
from api.pictures import fetch_pictures
from api.prices.book import SOLD
from api.prices.book import PriceBook
from api.prices.build import MAX_ERRORS_IN_A_ROW
from api.prices.build import RETRY_AFTER_S
from api.prices.build import build_sold
from api.prices.build import refresh_asking
from api.prices.build import sold_queue
from api.store.db import DB_NAME
from api.store.db import open_db

CACHE_FOLDER = "cache"
PICTURES_FOLDER = "pictures"
# How often to look for prices that have become old. Only those are requested.
CHECK_S = 3600
# A price younger than this is not downloaded again, even when the player asks. The market's own numbers hardly change in that time.
YOUNG_S = 600

log = logging.getLogger("fissurelens")


class PriceWorker:
    """The thread that downloads names and prices."""

    def __init__(self, data_dir: Path, book: PriceBook, should_pause: Callable[[], bool], on_items: Callable[[list[Item]], None]) -> None:
        """Set up the worker without starting it.

        Args:
            data_dir: The folder with the database and the name cache.
            book: The price book to keep fresh.
            should_pause: Says whether a reward screen is open. No request starts while it is.
            on_items: Called from the worker's thread with the newest reward list.
        """
        # How many sold prices are still to be downloaded.
        self.left = 0
        # Why the last round ended early, such as `prices_offline`, or `None` when it did not.
        self.problem: str | None = None
        # Where the preview's pictures are.
        self.pictures = data_dir / CACHE_FOLDER / PICTURES_FOLDER
        # Whether a round is running.
        self._running = True
        # Prices from before this time are old, because the player asked for new ones. It stays until a round gets through all of them.
        self._since = 0.0
        self._asked = threading.Event()
        self._data_dir = data_dir
        self._book = book
        self._should_pause = should_pause
        self._on_items = on_items
        self._thread = threading.Thread(target=self._run, name="prices", daemon=True)

    def start(self) -> None:
        """Start the first round. The thread ends with the process, because every price is saved as soon as it arrives."""
        self._thread.start()

    def refresh(self, names: list[str]) -> None:
        """Download every price again, because the player asked. It does nothing while `state` is not `ready`.

        Args:
            names: The items that can be traded.
        """
        if self.state(names) != "ready":
            return
        self._since = time.time() - YOUNG_S
        self._running = True
        self._asked.set()

    def state(self, names: list[str]) -> str:
        """Say whether the player can ask for new prices.

        Args:
            names: The items that can be traded.

        Returns:
            `running`, `limited` while warframe.market wants us to wait, `young` when every price is only minutes old, or `ready`.
        """
        if self._running:
            return "running"
        if self.problem == "prices_limited":
            return "limited"
        now = time.time()
        return "ready" if self._book.expired(names, SOLD, now, now - YOUNG_S) else "young"

    def _run(self) -> None:
        """Do one round after another."""
        while True:
            self._running = True
            try:
                wait_s = self._refresh()
            except Exception:
                log.exception("The price update broke")
                self.left, self.problem, wait_s = 0, "prices_failed", RETRY_AFTER_S
            self._running = False
            self._asked.wait(wait_s)
            self._asked.clear()

    def _refresh(self) -> int:
        """Download whatever is old.

        Returns:
            How many seconds to wait before the next round.
        """
        with closing(open_db(self._data_dir / DB_NAME)) as db, create_client(should_pause=self._should_pause) as client:
            items = refresh_catalog(self._data_dir / CACHE_FOLDER, client, time.time())
            self._on_items(items)
            asking = refresh_asking(client, db, self._book, items, time.time(), self._since)
            # They come after the first prices, because only the preview needs them.
            fetch_pictures(self.pictures, client)
            queue = sold_queue(self._book, items, time.time(), self._since)
            self.left = len(queue)
            result = build_sold(client, db, self._book, queue, time.time, self._count_down)
        self.left, self.problem = 0, result.problem
        if not result.stopped:
            self._since = 0
        log.info("Prices: %d rewards, %d new asking, %d new sold, %d left, stopped: %s", len(items), asking, result.saved, result.left, result.stopped)
        return result.retry_after_s or CHECK_S

    def _count_down(self, done: int, total: int) -> None:
        """Note how far the round is.

        Args:
            done: Items handled so far.
            total: Items in this round.
        """
        self.left = total - done
        # By now at least one download got through, so whatever stopped the last round is over.
        if done >= MAX_ERRORS_IN_A_ROW:
            self.problem = None
