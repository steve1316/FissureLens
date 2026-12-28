"""Check the price rules and the price build against a made-up server."""

import time
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from api.catalog.catalog import Item
from api.client import MARKET_URL
from api.client import create_client
from api.prices.book import ASKING
from api.prices.book import SOLD
from api.prices.book import Price
from api.prices.book import PriceBook
from api.prices.build import BuildResult
from api.prices.build import build_sold
from api.prices.build import sold_price
from api.prices.build import sold_queue
from api.prices.worker import YOUNG_S
from api.prices.worker import PriceWorker
from api.store.db import open_db

NOW = 1_000_000.0
HOUR = 3600
ITEMS = [Item(name, name, name, 0, False) for name in "abcde"]


def sales(*rows: tuple[float, int, int]) -> dict:
    """Make a statistics reply.

    Args:
        rows: The median, volume and mod rank of each row.

    Returns:
        The content of the reply.
    """
    recent = [{"median": median, "volume": volume, "mod_rank": rank} for median, volume, rank in rows]
    return {"payload": {"statistics_closed": {"48hours": recent, "90days": []}}}


class Market:
    """A made-up warframe.market with its own database and clock."""

    def __init__(self, folder: Path) -> None:
        """Start with an empty database.

        Args:
            folder: Where the database goes.
        """
        self.db_file = folder / "test.db"
        self.time = NOW
        # The items that were requested, in order. `asked_at` says when.
        self.asked: list[str] = []
        self.asked_at: list[float] = []

    def sleep(self, seconds: float) -> None:
        """Move the clock instead of waiting.

        Args:
            seconds: How far.
        """
        self.time += seconds

    def build(self, reply: Callable[[str], httpx.Response], should_pause: Callable[[], bool] = lambda: False) -> tuple[BuildResult, PriceBook]:
        """Run a build from the saved prices, as a fresh start of the app would.

        Args:
            reply: Gives the answer for an item.
            should_pause: Says whether a reward screen is open.

        Returns:
            How the build ended, and the prices as saved on disk.
        """

        def answer(request: httpx.Request) -> httpx.Response:
            """Note the request and answer it.

            Args:
                request: The request from the build.

            Returns:
                The reply.
            """
            self.asked.append(request.url.path.split("/")[-2])
            self.asked_at.append(self.time)
            return reply(self.asked[-1])

        db = open_db(self.db_file)
        with create_client(httpx.MockTransport(answer), lambda: self.time, self.sleep, should_pause) as client:
            book = PriceBook.load(db)
            result = build_sold(client, db, book, sold_queue(book, ITEMS, self.time), lambda: self.time)
        book = PriceBook.load(db)
        db.close()
        return result, book


@pytest.fixture
def market(tmp_path: Path) -> Market:
    """Give each test its own server and database.

    Args:
        tmp_path: A new folder from pytest.

    Returns:
        The server.
    """
    return Market(tmp_path)


def good(name: str) -> httpx.Response:
    """Answer with one sale.

    Args:
        name: The requested item.

    Returns:
        The reply.
    """
    return httpx.Response(200, json=sales((10, 5, 0)))


def test_sold_price_weighted_and_rank_zero() -> None:
    """The median counts every copy, and ranked mods are left out."""
    assert sold_price(sales((8, 1, 0), (10, 3, 0), (90, 50, 3)), NOW) == Price(SOLD, 10, 4, NOW)
    assert sold_price(sales(), NOW) is None


@pytest.mark.parametrize(("platinum", "whole"), [(0.4, 1), (1.5, 2), (2.5, 3), (24.4, 24), (24.5, 25), (120, 120)])
def test_whole_price(platinum: float, whole: int) -> None:
    """Halves always go up, as in the windows, and nothing that has a price is worth 0.

    Args:
        platinum: The exact price.
        whole: What the player sees.
    """
    assert Price(SOLD, platinum, 10, NOW).whole == whole


def test_price_lifetime(tmp_path: Path) -> None:
    """A price is kept for 8 hours.

    Args:
        tmp_path: A new folder from pytest.
    """
    db, book = open_db(tmp_path / "test.db"), PriceBook()
    book.put(db, {"a": Price(SOLD, 10, 5, NOW)})
    db.close()
    assert book.expired(["a"], SOLD, NOW + 8 * HOUR - 60) == []
    assert book.expired(["a"], SOLD, NOW + 8 * HOUR) == ["a"]

    # The player asked for new prices. Those from before that are old, however young they are.
    assert book.expired(["a"], SOLD, NOW + 60, since=NOW + 30) == ["a"]
    assert book.expired(["a"], SOLD, NOW + 60, since=NOW - 30) == []


@pytest.mark.parametrize(("code", "headers", "wait"), [(429, {"Retry-After": "30"}, 30), (509, {}, 900)])
def test_build_stops_at_the_limit_then_resumes(market: Market, code: int, headers: dict, wait: int) -> None:
    """Finished prices survive, and the next run asks only for the rest.

    Args:
        market: The made-up server.
        code: The status code that says we are over the limit.
        headers: The headers sent with it.
        wait: How long the build should tell us to wait.
    """
    result, _ = market.build(lambda name: httpx.Response(code, headers=headers) if name == "d" else good(name))
    assert (result.saved, result.left, result.problem, result.retry_after_s) == (3, 2, "prices_limited", wait)
    assert market.asked == ["a", "b", "c", "d"]

    market.asked.clear()
    result, _ = market.build(good)
    assert (result.saved, market.asked) == (2, ["d", "e"])


@pytest.mark.parametrize("bad", [httpx.Response(200, text="<html>"), httpx.Response(200, json={})])
def test_build_keeps_old_price_on_bad_reply(market: Market, bad: httpx.Response) -> None:
    """An error page changes nothing, and three in a row end the build.

    Args:
        market: The made-up server.
        bad: The broken reply.
    """
    market.build(good)
    market.time += 9 * HOUR
    market.asked.clear()
    result, book = market.build(lambda name: bad)
    assert (result.saved, result.problem, len(market.asked)) == (0, "prices_failed", 3)
    assert book.get("a") == Price(SOLD, 10, 5, NOW)


def test_no_request_when_a_screen_opens_during_the_wait() -> None:
    """A reward screen can open while a request waits for its turn. The request then waits for the screen too."""
    now, open_during = 0.0, []

    def sleep(seconds: float) -> None:
        """Move the time on.

        Args:
            seconds: How far.
        """
        nonlocal now
        now += seconds

    def is_open() -> bool:
        """Say whether the screen is open, which it is from 0.1 to 5 seconds.

        Returns:
            Whether it is.
        """
        return 0.1 < now < 5

    def answer(_: httpx.Request) -> httpx.Response:
        """Note whether the screen is open during a request.

        Returns:
            An empty page.
        """
        open_during.append(is_open())
        return httpx.Response(200)

    with create_client(httpx.MockTransport(answer), lambda: now, sleep, is_open) as client:
        client.get(MARKET_URL)
        client.get(MARKET_URL)
    assert open_during == [False, False]


def test_build_pauses_and_spaces_requests(market: Market) -> None:
    """Nothing is requested while a reward screen is open, and later requests stay under 3 per second."""
    market.build(good, lambda: market.time < NOW + 10)
    assert market.asked_at[0] >= NOW + 10
    assert all(later - earlier > 1 / 3 for earlier, later in zip(market.asked_at, market.asked_at[1:], strict=False))


def test_item_without_sales_is_not_asked_again(market: Market) -> None:
    """The check itself is kept for 8 hours, and the asking price shows in the meantime."""
    result, book = market.build(lambda name: httpx.Response(200, json=sales()) if name == "a" else good(name))
    assert (result.saved, book.get("a")) == (4, None)

    db = open_db(market.db_file)
    book.put(db, {"a": Price(ASKING, 7, 3, NOW)})
    db.close()
    assert book.get("a") == Price(ASKING, 7, 3, NOW)

    market.asked.clear()
    market.time += HOUR
    market.build(good)
    assert market.asked == []
    market.time += 8 * HOUR
    market.build(good)
    assert "a" in market.asked


def test_lost_connection_is_named(market: Market) -> None:
    """The player hears that the internet is gone, and not just that something failed.

    Args:
        market: The made-up server.
    """

    def fail(_: str) -> httpx.Response:
        """Be out of reach.

        Raises:
            ConnectError: Always.
        """
        raise httpx.ConnectError("no internet")

    assert market.build(fail)[0].problem == "prices_offline"


def test_refresh_only_when_it_helps(tmp_path: Path) -> None:
    """The player can ask for new prices, but not twice, not within minutes and not while the market wants a break.

    Args:
        tmp_path: A new folder from pytest.
    """
    now, book = time.time(), PriceBook()
    db = open_db(tmp_path / "test.db")
    book.put(db, {"a": Price(SOLD, 10, 5, now)})
    worker = PriceWorker(tmp_path, book, lambda: False, lambda _: None)
    assert worker.state(["a"]) == "running"
    worker._running = False
    worker.refresh(["a"])
    assert (worker.state(["a"]), worker._asked.is_set()) == ("young", False)

    book.put(db, {"a": Price(SOLD, 10, 5, now - YOUNG_S - 60)})
    db.close()
    assert worker.state(["a"]) == "ready"
    worker.problem = "prices_limited"
    worker.refresh(["a"])
    assert (worker.state(["a"]), worker._asked.is_set()) == ("limited", False)
    worker.problem = None
    worker.refresh(["a"])
    assert (worker.state(["a"]), worker._asked.is_set()) == ("running", True)
    assert book.expired(["a"], SOLD, now, worker._since) == ["a"]
