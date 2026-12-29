"""Keep what the overlay shows at the kiosk, and put its two halves together.

The tiles and the sell list are read by two threads, but the overlay takes everything at once. Each thread changes its own half here, and the
overlay is told the whole.
"""

import threading
import time
from collections.abc import Callable

# The sell list's half while it has nothing to show.
NO_SELL_LIST = {"sell_list": [], "total": None, "warning": None, "oldest": None}


class Board:
    """Stands between the kiosk's threads and the overlay."""

    def __init__(self, send: Callable[[dict], None]) -> None:
        """Start with nothing on it.

        Args:
            send: Delivers an event to the overlay.
        """
        self._send = send
        # Held while sending too, so that two halves never arrive in the wrong order.
        self._lock = threading.Lock()
        # The last `kiosk_read` event of the tiles, or `None` while the kiosk is not in sight.
        self._tiles: dict | None = None
        self._sell_list: dict = NO_SELL_LIST

    def send_tiles(self, event: dict) -> None:
        """Take over what the thread of the tiles says.

        Args:
            event: Its `kiosk_read` or `kiosk_hidden` event.
        """
        with self._lock:
            if event["type"] == "kiosk_read":
                self._tiles = event
                self._send_all(event)
                return
            if event["part"] == "all":
                self._tiles, self._sell_list = None, NO_SELL_LIST
            elif self._tiles:
                self._tiles = {**self._tiles, "chips": []}
            self._send(event)

    def clear(self) -> None:
        """Forget both halves, because the kiosk is out of sight. The service tells the overlay."""
        with self._lock:
            self._tiles, self._sell_list = None, NO_SELL_LIST

    def show_sell_list(self, part: dict) -> bool:
        """Show the sell list's half.

        Args:
            part: Its `sell_list`, `total` and `warning`, and when its `oldest` price was fetched.

        Returns:
            Whether the overlay could be told. It cannot before the tiles were read once.
        """
        with self._lock:
            if self._tiles is None:
                return False
            if part == self._sell_list:
                return True
            self._sell_list = part
            self._send_all(self._tiles)
            return True

    def _send_all(self, tiles: dict) -> None:
        """Send both halves. The age is the one of the oldest price in either, because the sell list can hold parts that the grid does not show.

        Args:
            tiles: The tiles' half.
        """
        event = {**tiles, **self._sell_list}
        del event["oldest"]
        times = [half["oldest"] for half in (tiles, self._sell_list) if half["oldest"] is not None]
        self._send({**event, "price_age_s": round(time.time() - min(times)) if times else None})

    def hide_sell_list(self) -> None:
        """Take the sell list's half away at once."""
        with self._lock:
            if self._tiles and self._sell_list != NO_SELL_LIST:
                self._sell_list = NO_SELL_LIST
                self._send({"type": "kiosk_hidden", "session": self._tiles["session"], "part": "sell_list"})
