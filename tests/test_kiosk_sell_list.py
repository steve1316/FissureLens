"""Check what is known about the sell list while the player scrolls and changes it. No picture is involved."""

import time
from contextlib import closing
from pathlib import Path

import pytest

from api.catalog.catalog import Item
from api.catalog.catalog import load_bundled
from api.kiosk.board import NO_SELL_LIST
from api.kiosk.places import Panel
from api.kiosk.sell_list import SellList
from api.kiosk.sell_list import SellListRow
from api.kiosk.sell_list import SellListView
from api.kiosk.sell_list import hide_sum
from api.kiosk.sell_list import make_sell_list_part
from api.prices.book import Price
from api.prices.book import PriceBook
from api.store.db import open_db
from api.store.settings import KIOSK_LIMITS

PANEL = Panel(1820, 2430, 315, 51.2, 16, 1157)
# Four parts for 100 ducats and one for 15.
PARTS: list[Item] = [item for item in load_bundled() if item.ducats == 100][:4]
CHEAP: Item = next(item for item in load_bundled() if item.ducats == 15)
ROWS = [SellListRow(1, item, 100) for item in PARTS]


@pytest.fixture
def book(tmp_path: Path) -> PriceBook:
    """Make a price book where the first part is worth 24.5 platinum, the others 10 and the cheap one 5.

    Args:
        tmp_path: A new folder from pytest.

    Returns:
        The book.
    """
    book = PriceBook()
    prices = {item.name: Price("sold", 10, 50, time.time()) for item in PARTS}
    prices |= {PARTS[0].name: Price("sold", 24.5, 50, time.time()), CHEAP.name: Price("sold", 5, 50, time.time())}
    with closing(open_db(tmp_path / "test.db")) as db:
        book.put(db, prices)
    return book


def look(known: SellList, rows: list[SellListRow], total: int, ends: str, book: PriceBook) -> SellListView:
    """Show some rows to the sell list.

    Args:
        known: The sell list.
        rows: The rows in view.
        total: The game's `TOTAL`.
        ends: `top`, `bottom`, `all` or an empty text: which ends of the list are in view.
        book: The prices.

    Returns:
        What is known now.
    """
    return known.update(rows, total, ends in ("top", "all"), ends in ("bottom", "all"), book, KIOSK_LIMITS)


def test_the_sum_needs_every_row(book: PriceBook) -> None:
    """A long list only has a platinum total once it was scrolled from its first to its last row.

    Args:
        book: The prices.
    """
    known = SellList()
    first = look(known, ROWS[:3], 400, "top", book)
    assert (first.trusted, first.platinum, first.marked) == (False, None, 1)
    last = look(known, ROWS[1:], 400, "bottom", book)
    assert (last.trusted, last.platinum, last.rows) == (True, 25 + 3 * 10, ROWS[1:])


def test_rows_that_do_not_add_up_are_not_trusted(book: PriceBook) -> None:
    """The game's own total decides. A row that was read wrong would give a wrong sum.

    Args:
        book: The prices.
    """
    view = look(SellList(), ROWS, 445, "all", book)
    assert (view.trusted, view.platinum) == (False, None)


def test_a_change_in_view_keeps_the_rest(book: PriceBook) -> None:
    """A row that is taken out in front of the player explains the new total, so the rows out of view still count.

    Args:
        book: The prices.
    """
    known = SellList()
    look(known, ROWS[:3], 400, "top", book)
    look(known, ROWS[1:], 400, "bottom", book)
    view = look(known, [ROWS[0], ROWS[2]], 300, "top", book)
    assert (view.trusted, view.platinum) == (True, 25 + 2 * 10)


def test_a_change_out_of_view_ends_the_trust(book: PriceBook) -> None:
    """The total went down and every row in view is still there, so an unknown row is gone and no sum is right.

    Args:
        book: The prices.
    """
    known = SellList()
    look(known, ROWS[:3], 400, "top", book)
    look(known, ROWS[1:], 400, "bottom", book)
    view = look(known, ROWS[:2], 300, "top", book)
    assert (view.trusted, view.platinum) == (False, None)


def test_a_covered_name_is_remembered(book: PriceBook) -> None:
    """The mouse or a tooltip can hide a name for a moment. The row is still the one from before.

    Args:
        book: The prices.
    """
    known = SellList()
    look(known, ROWS, 400, "all", book)
    assert look(known, [ROWS[0]._replace(item=None), *ROWS[1:]], 400, "all", book).rows == ROWS


def test_copies_and_limits(book: PriceBook) -> None:
    """Two copies count twice, prices are whole, and every row follows the limit of its own ducats: 5 is enough for 15 ducats, 10 is not for 100.

    Args:
        book: The prices.
    """
    rows = [SellListRow(2, PARTS[0], 200), ROWS[1], SellListRow(1, CHEAP, 15)]
    part = make_sell_list_part(look(SellList(), rows, 315, "all", book), PANEL, 2560, 4 / 3, book, KIOSK_LIMITS)
    assert [(chip["platinum"], chip["amber"]) for chip in part["sell_list"]] == [(50, True), (10, False), (5, True)]
    assert (part["total"]["state"], part["total"]["platinum"]) == ("sum", 65)
    assert part["oldest"] == min(book.get(row.item.name).fetched_at for row in rows if row.item)
    assert (part["warning"]["kind"], part["warning"]["count"]) == ("exact", 2)


def test_a_row_without_a_price_gives_no_sum(book: PriceBook) -> None:
    """A sum without one of its rows would be a guess, so the overlay says how many rows are missing.

    Args:
        book: The prices.
    """
    unknown = next(item for item in load_bundled() if item.ducats == 45)
    part = make_sell_list_part(look(SellList(), [ROWS[0], SellListRow(1, unknown, 45)], 145, "all", book), PANEL, 2560, 4 / 3, book, KIOSK_LIMITS)
    assert (part["total"]["state"], part["total"]["platinum"], part["total"]["missing"]) == ("no_price", None, 1)
    assert (part["warning"]["kind"], part["warning"]["missing"]) == ("at_least", 1)


def test_a_new_row_takes_the_sum_back(book: PriceBook) -> None:
    """A row came that is not read yet. The old sum is wrong at once, and the warning promises no more than it knows.

    Args:
        book: The prices.
    """
    part = make_sell_list_part(look(SellList(), ROWS, 400, "all", book), PANEL, 2560, 4 / 3, book, KIOSK_LIMITS)
    hidden = hide_sum(part)
    assert (hidden["total"]["state"], hidden["total"]["platinum"], hidden["warning"]["kind"], hidden["sell_list"]) == ("not_all_read", None, "at_least", part["sell_list"])
    assert hide_sum(NO_SELL_LIST) == NO_SELL_LIST
