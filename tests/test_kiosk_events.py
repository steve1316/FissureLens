"""Check what the overlay is told about the tiles of the Ducat Kiosk."""

import time
from contextlib import closing
from pathlib import Path

import pytest

from api.capture.window import GameWindow
from api.catalog.catalog import Item
from api.kiosk.events import is_marked
from api.kiosk.events import make_kiosk_event
from api.kiosk.names import TileRead
from api.kiosk.places import Grid
from api.kiosk.places import Kiosk
from api.kiosk.places import Panel
from api.prices.book import SOLD
from api.prices.book import Price
from api.prices.book import PriceBook
from api.store.db import open_db
from api.store.settings import KIOSK_LIMITS

GAME = GameWindow(1, 0, 0, 2560, 1440)
KIOSK = Kiosk(4 / 3, Grid(129, 264, 237, 275, 281, 6, 3, 1308, 266), Panel(1820, 2430, 315, 51.2, 16, 1157))
CHEAP, DEAR = Item("Cheap Prime Barrel", "cheap", "1", 15, False), Item("Dear Prime Barrel", "dear", "2", 100, False)


@pytest.mark.parametrize(
    ("ducats", "platinum", "marked"),
    [(15, 4.4, False), (15, 4.5, True), (45, 9.4, False), (45, 9.5, True), (100, 19, False), (100, 19.5, True), (30, 19, False), (30, 20, True)],
)
def test_the_mark_follows_what_the_player_sees(ducats: int, platinum: float, marked: bool) -> None:
    """Every ducat value has its own limit, and the rounded price counts: 4.5 shows as 5. An unknown value takes the highest limit.

    Args:
        ducats: What the kiosk pays.
        platinum: The exact price.
        marked: Whether the part is marked.
    """
    assert is_marked(CHEAP._replace(ducats=ducats), Price(SOLD, platinum, 50, 0), KIOSK_LIMITS) is marked


def test_only_real_prices_are_marked() -> None:
    """A part that is unsure or has no price is never marked."""
    assert (is_marked(None, None, KIOSK_LIMITS), is_marked(DEAR, None, KIOSK_LIMITS)) == (False, False)


def test_every_name_gets_a_label_under_its_tile(tmp_path: Path) -> None:
    """A covered tile gets no label, an unsure one says so, and the oldest price that shows gives the age.

    Args:
        tmp_path: A new folder from pytest.
    """
    book, now = PriceBook(), time.time()
    with closing(open_db(tmp_path / "test.db")) as db:
        book.put(db, {CHEAP.name: Price(SOLD, 7, 50, now - 60), DEAR.name: Price(SOLD, 7, 50, now - 7200)})
    tiles = [TileRead(0, 0, CHEAP, False), TileRead(1, 0, None, True), TileRead(2, 0, None, False), TileRead(1, 2, DEAR, False)]
    event = make_kiosk_event(3, GAME, KIOSK, tiles, book, KIOSK_LIMITS)
    assert [(chip["row"], chip["column"], chip["platinum"], chip["ducats"], chip["note"], chip["amber"]) for chip in event["chips"]] == [
        (0, 0, 7, 15, None, True),
        (0, 2, None, None, "unsure", False),
        (2, 1, 7, 100, None, False),
    ]
    assert event["oldest"] == now - 7200
    last = event["chips"][-1]
    grid = KIOSK.grid
    assert grid and last["left"] == grid.left + grid.step_x
    # Between this tile's bottom and where the next row would begin.
    assert grid.top + 2 * grid.step_y + grid.tile < last["top"] < last["top"] + last["height"] < grid.top + 3 * grid.step_y


def test_an_empty_search_has_no_labels() -> None:
    """A search without results leaves no tile, but the kiosk is still there."""
    event = make_kiosk_event(1, GAME, KIOSK._replace(grid=None), [], PriceBook(), KIOSK_LIMITS)
    assert (event["type"], event["chips"], event["oldest"]) == ("kiosk_read", [], None)
    assert event["age_left"] > 0
