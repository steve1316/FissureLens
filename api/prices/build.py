"""Download prices from warframe.market and save them as they arrive.

Asking prices for everything come in one call. Sold prices need one call per item, so they are built slowly in the background, most valuable first.
The client from `create_client` keeps the calls apart and pauses them. Old prices stay until a good new one replaces them.
"""

import sqlite3
from collections.abc import Callable
from typing import NamedTuple

import httpx

from api.catalog.catalog import Item
from api.client import MARKET_URL
from api.client import REPLY_ERRORS
from api.client import get_json
from api.prices.book import ASKING
from api.prices.book import SOLD
from api.prices.book import Price
from api.prices.book import PriceBook

ASKING_URL = f"{MARKET_URL}/v1/tools/ducats"
SOLD_URL = MARKET_URL + "/v1/items/{slug}/statistics"

# Wait before trying again when the server does not say how long. The messages in `src/lib/health.ts` say "within 15 minutes".
RETRY_AFTER_S = 900
MAX_ERRORS_IN_A_ROW = 3
# Too many requests, and too many connections.
LIMIT_CODES = (429, 509)


class BuildResult(NamedTuple):
    """How a sold price build ended."""

    # Prices saved. Items that nobody bought do not count.
    saved: int
    # Items that were not requested.
    left: int
    # Why it ended early, or `None` when it went through every item.
    stopped: str | None
    # What the player should hear about that: `prices_limited`, `prices_offline` or `prices_failed`.
    problem: str | None
    # How long to wait before the next try, or `None` when it finished.
    retry_after_s: int | None


def sold_price(statistics: dict, now: float) -> Price | None:
    """Work out what an item sells for.

    Args:
        statistics: The content of `/v1/items/{slug}/statistics`.
        now: The current time in seconds since 1970.

    Returns:
        The median price of the last 48 hours, or of the last day with sales. `None` when nothing was sold.
    """
    closed = statistics["payload"]["statistics_closed"]
    # Relics drop unranked mods, so sales of ranked ones do not count. Other items have no rank.
    recent, daily = ([row for row in closed[span] if row.get("mod_rank", 0) == 0 and row["volume"] > 0] for span in ("48hours", "90days"))
    last_day = sorted(daily, key=lambda row: row["datetime"])[-1:]
    rows = sorted(recent or last_day, key=lambda row: row["median"])
    volume = sum(row["volume"] for row in rows)
    seen = 0
    for row in rows:
        seen += row["volume"]
        if seen * 2 >= volume:
            return Price(SOLD, float(row["median"]), int(volume), now)
    return None


def refresh_asking(client: httpx.Client, db: sqlite3.Connection, book: PriceBook, items: list[Item], now: float, since: float = 0) -> int:
    """Download every asking price in one call, unless the saved ones are still fresh.

    Args:
        client: The app's HTTP client.
        db: The open database.
        book: The price book to fill.
        items: The catalog.
        now: The current time in seconds since 1970.
        since: Saved prices from before this time do not count as fresh.

    Returns:
        How many prices were saved. It is 0 when they are fresh or the download failed, and the old ones stay.
    """
    names = {item.market_id: item.name for item in items if item.market_id}
    # A few items are never in this list. So one fresh price means that the whole list is fresh.
    if len(book.expired(list(names.values()), ASKING, now, since)) < len(names):
        return 0
    try:
        rows = get_json(client, ASKING_URL)["payload"]["previous_day"]
        prices = {names[row["item"]]: Price(ASKING, float(row["median"]), int(row["volume"]), now) for row in rows if row["item"] in names}
    except REPLY_ERRORS:
        return 0
    book.put(db, prices)
    return len(prices)


def sold_queue(book: PriceBook, items: list[Item], now: float, since: float = 0) -> list[Item]:
    """List the items that need a new sold price, most valuable first.

    Args:
        book: The price book.
        items: The catalog.
        now: The current time in seconds since 1970.
        since: Saved prices from before this time do not count as fresh.

    Returns:
        The items by asking price, then those without one.
    """
    expired = set(book.expired([item.name for item in items if item.slug], SOLD, now, since))

    def asking_platinum(item: Item) -> float:
        """Get what sellers want for an item.

        Args:
            item: The item.

        Returns:
            The asking price, or 0 when there is none.
        """
        price = book.asking(item.name)
        return price.platinum if price else 0

    return sorted((item for item in items if item.name in expired), key=asking_platinum, reverse=True)


def retry_after(reply: httpx.Response) -> int:
    """Read how long the server wants us to wait.

    Args:
        reply: A reply that says we are over the limit.

    Returns:
        The wait in seconds.
    """
    value = reply.headers.get("Retry-After", "")
    return int(value) if value.isdecimal() else RETRY_AFTER_S


def build_sold(
    client: httpx.Client,
    db: sqlite3.Connection,
    book: PriceBook,
    queue: list[Item],
    now: Callable[[], float],
    on_progress: Callable[[int, int], None] | None = None,
) -> BuildResult:
    """Download sold prices one at a time.

    Args:
        client: The app's HTTP client, which keeps requests far enough apart.
        db: The open database.
        book: The price book to fill.
        queue: The items to request, from `sold_queue`.
        now: Gives the current time in seconds since 1970.
        on_progress: Called after each item with the number done and the total.

    Returns:
        What was saved, and why it ended.
    """
    saved = errors = 0
    for done, item in enumerate(queue, start=1):
        try:
            reply = client.get(SOLD_URL.format(slug=item.slug))
            if reply.status_code in LIMIT_CODES:
                return BuildResult(saved, len(queue) - done + 1, f"HTTP {reply.status_code}", "prices_limited", retry_after(reply))
            # Nothing sold is an answer too. Saving it keeps the item from being requested again for 8 hours.
            price = sold_price(reply.raise_for_status().json(), now()) or Price(SOLD, 0, 0, now())
            errors = 0
        except REPLY_ERRORS as error:
            price = None
            errors += 1
            offline = isinstance(error, httpx.TransportError)
        if errors == MAX_ERRORS_IN_A_ROW:
            return BuildResult(saved, len(queue) - done, f"{errors} errors in a row", "prices_offline" if offline else "prices_failed", RETRY_AFTER_S)
        if price:
            book.put(db, {item.name: price})
            saved += price.volume > 0
        if on_progress:
            on_progress(done, len(queue))
    return BuildResult(saved, 0, None, None, None)
