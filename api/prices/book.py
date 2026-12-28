"""Every known price, kept in memory for the reward path and saved to SQLite.

Only `load` and `put` touch the database. Looking a price up never does.
"""

import math
import sqlite3
from typing import NamedTuple

PRICE_LIFETIME_S = 8 * 3600
# The two kinds of price. Sold is what players paid. Asking is what sellers want, which is usually more.
SOLD = "sold"
ASKING = "asking"
# With fewer sales than this, one odd sale can move the price a lot.
THIN_VOLUME = 5


class Price(NamedTuple):
    """What an item is worth and how we know."""

    # `sold` or `asking`.
    kind: str
    platinum: float
    # Copies sold, or copies on offer, behind this price. A sold price with 0 only says that nothing was sold when we looked.
    volume: int
    # When it was downloaded, in seconds since 1970.
    fetched_at: float

    @property
    def whole(self) -> int:
        """The price in whole platinum, as players trade it. Halves go up, and nothing is worth 0. `src/lib/format.ts` has the same rule."""
        return max(1, math.floor(self.platinum + 0.5))

    @property
    def thin(self) -> bool:
        """Whether too few copies back this price to trust it much."""
        return self.volume < THIN_VOLUME


class PriceBook:
    """Prices by item name."""

    def __init__(self) -> None:
        """Start with no prices."""
        self._prices: dict[tuple[str, str], Price] = {}

    @classmethod
    def load(cls, db: sqlite3.Connection) -> "PriceBook":
        """Read every saved price.

        Args:
            db: The open database.

        Returns:
            The filled book.
        """
        book = cls()
        for item, kind, *rest in db.execute("SELECT item, kind, platinum, volume, fetched_at FROM price"):
            book._prices[item, kind] = Price(kind, *rest)
        return book

    def get(self, name: str) -> Price | None:
        """Look up an item's best price.

        Args:
            name: The item's name in the catalog.

        Returns:
            The sold price if there is one, otherwise the asking price, otherwise `None`.
        """
        sold = self._prices.get((name, SOLD))
        return sold if sold and sold.volume else self._prices.get((name, ASKING))

    def asking(self, name: str) -> Price | None:
        """Look up what sellers want for an item.

        Args:
            name: The item's name in the catalog.

        Returns:
            The asking price, or `None`.
        """
        return self._prices.get((name, ASKING))

    def put(self, db: sqlite3.Connection, prices: dict[str, Price]) -> None:
        """Save prices, replacing the old ones of their kind. Either all of them are saved or none.

        Args:
            db: The open database.
            prices: The new prices by item name.
        """
        with db:
            db.executemany("INSERT OR REPLACE INTO price (item, kind, platinum, volume, fetched_at) VALUES (?, ?, ?, ?, ?)", [(name, *price) for name, price in prices.items()])
        self._prices.update({(name, price.kind): price for name, price in prices.items()})

    def expired(self, names: list[str], kind: str, now: float, since: float = 0) -> list[str]:
        """Find the items that need a new price.

        Args:
            names: The items to check.
            kind: `sold` or `asking`.
            now: The current time in seconds since 1970.
            since: A price from before this time also counts as old. It is how the player asks for new prices early.

        Returns:
            The items with no price of that kind, or one that is 8 hours old or more. A price from the future also counts as old.
        """
        oldest = max(since, now - PRICE_LIFETIME_S)
        prices = ((name, self._prices.get((name, kind))) for name in names)
        return [name for name, price in prices if price is None or not oldest < price.fetched_at <= now]
