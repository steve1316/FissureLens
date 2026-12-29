"""Check what counts as a change in the grid, and which tiles a tooltip covers. The pictures are made up."""

import time

import numpy as np
import pytest

from api.capture.window import GameWindow
from api.catalog.catalog import Item
from api.catalog.catalog import load_bundled
from api.kiosk.board import NO_SELL_LIST
from api.kiosk.board import Board
from api.kiosk.hover import find_tile
from api.kiosk.hover import find_tooltip
from api.kiosk.places import Grid
from api.kiosk.places import Panel
from api.kiosk.watch import Look
from api.kiosk.watch import Watcher

GAME = GameWindow(1, 50, 30, 2560, 1440)
GRID = Grid(129, 264, 237, 275, 281, 6, 3, 1308, 266)
PANEL = Panel(1820, 2430, 315, 51.2, 16, 1157)
ITEMS = load_bundled()
BLUEPRINT = next(item for item in ITEMS if item.name.endswith("Neuroptics Blueprint"))
BARREL = next(item for item in ITEMS if item.name.endswith("Barrel"))


def draw(moved: int = 0) -> np.ndarray:
    """Draw a kiosk with another pattern of bright strokes as the name of every tile.

    Args:
        moved: How many pixels the list is scrolled up.

    Returns:
        The game's window.
    """
    pixels = np.full((GAME.height, GAME.width, 3), 20, np.uint8)
    random = np.random.default_rng(1)
    for row in range(GRID.rows + 1):
        for column in range(GRID.columns):
            top, left = GRID.top + row * GRID.step_y - moved, GRID.left + column * GRID.step_x
            for line in (188, 217):
                strokes = np.repeat(random.random(50) < 0.5, 4)
                pixels[max(0, top + line - 9) : top + line + 9, left + 18 : left + 218][:, strokes] = 220
    return pixels


def look_at(watcher: Watcher, pixels: np.ndarray) -> list[Look]:
    """Look at every row once.

    Args:
        watcher: What looks.
        pixels: The game's window as it is now.

    Returns:
        One look per row.
    """
    return [watcher.look(lambda left, top, width, height: pixels[top - GAME.top :][:height, left - GAME.left :][:, :width], GAME) for _ in range(GRID.rows)]


@pytest.fixture
def watcher() -> Watcher:
    """Make a watcher that remembers the list at rest.

    Returns:
        The watcher.
    """
    watcher = Watcher(GRID)
    watcher.remember(draw())
    return watcher


def test_a_still_list_has_not_changed(watcher: Watcher) -> None:
    """Nothing is read again while nothing happens.

    Args:
        watcher: Remembers the list.
    """
    assert look_at(watcher, draw()) == [Look(0, False)] * GRID.rows


@pytest.mark.parametrize("moved", [12, 40, 140, GRID.step_y, 2000])
def test_a_moving_list_is_seen_in_every_row(watcher: Watcher, moved: int) -> None:
    """A scrolled list is noticed at the first look, however fast it goes. Even a whole row further shows other names at the same places.

    Args:
        watcher: Remembers the list.
        moved: How many pixels it scrolled.
    """
    assert all(look.wide for look in look_at(watcher, draw(moved)))


def test_one_new_tile_is_no_scroll(watcher: Watcher) -> None:
    """A tile that changes in its place has to be read again, but the other prices stay.

    Args:
        watcher: Remembers the list.
    """
    pixels = draw()
    pixels[GRID.top : GRID.top + GRID.tile, GRID.left : GRID.left + GRID.tile] = 90
    assert sorted(look_at(watcher, pixels)) == [Look(0, False), Look(0, False), Look(1, False)]


def test_a_tooltip_is_no_scroll(watcher: Watcher) -> None:
    """A tall tooltip changes two tiles in every row, and the tile under the mouse lights up. With the mouse there, that is no scroll.

    Args:
        watcher: Remembers the list.
    """
    pixels = draw()
    pixels[250:1300, GRID.left + GRID.step_x - 10 : GRID.left + 3 * GRID.step_x - 20] = 60
    watcher.excuse(0)
    assert not any(look.wide for look in look_at(watcher, pixels))
    assert all(look.wide for look in look_at(watcher, draw(140)))


def test_places_under_the_mouse() -> None:
    """The gaps between tiles and the space beside the grid belong to no tile."""
    assert find_tile(GRID, 130, 265) == (0, 0)
    assert find_tile(GRID, 129 + 5 * 275 + 100, 264 + 2 * 281 + 100) == (2, 5)
    assert [find_tile(GRID, x, y) for x, y in ((129 + 250, 300), (10, 300), (1900, 300))] == [None] * 3


@pytest.mark.parametrize(
    ("item", "column", "columns", "rows"),
    [(BARREL, 1, [2, 3], [1]), (BARREL, 4, [5], [1]), (BARREL, 5, [], [1]), (BLUEPRINT, 1, [2, 3], [0, 1, 2]), (None, 1, [2, 3], [1])],
)
def test_a_tiles_tooltip(item: Item | None, column: int, columns: list[int], rows: list[int]) -> None:
    """The tooltip covers the two tiles to the right. The one of a blueprint can be as tall as the whole grid.

    Args:
        item: The part under the mouse.
        column: Its column.
        columns: The columns that are covered.
        rows: The rows that are covered.
    """
    tooltip = find_tooltip(GRID, PANEL, 4 / 3, GRID.left + column * GRID.step_x + 50, GRID.top + GRID.step_y + 50, lambda *_: item, lambda _: (False, None))
    assert tooltip and (list(tooltip.columns), list(tooltip.rows)) == (columns, rows)


def test_a_rows_tooltip_opens_to_the_left() -> None:
    """The sell list's tooltip covers the last columns. A place without a row has none."""
    at = (2000, PANEL.first_y + 3 * PANEL.row)
    tooltip = find_tooltip(GRID, PANEL, 4 / 3, *at, lambda *_: None, lambda _: (True, BARREL))
    assert tooltip and tooltip.source == ("sell_list", 3, 0) and tooltip.columns[-1] == GRID.columns - 1 and tooltip.is_sure
    assert find_tooltip(GRID, PANEL, 4 / 3, *at, lambda *_: None, lambda _: (False, None)) is None


def test_the_two_halves_come_together() -> None:
    """Each thread changes its own half, and the overlay always hears the whole."""
    sent: list[dict] = []
    board = Board(sent.append)
    part = {**NO_SELL_LIST, "sell_list": [{"platinum": 5}], "oldest": time.time() - 7200}
    # Before the tiles were read once, the overlay does not know where the game is.
    assert (board.show_sell_list(part), sent) == (False, [])
    tiles = {"type": "kiosk_read", "session": 1, "chips": [1], "oldest": time.time() - 60}
    board.send_tiles(tiles)
    assert (board.show_sell_list(part), board.show_sell_list(part)) == (True, True)
    assert [(event["chips"], event["sell_list"]) for event in sent] == [([1], []), ([1], part["sell_list"])]
    # The sell list can hold older prices than the tiles in view, and the overlay has to say so.
    assert [event["price_age_s"] for event in sent] == [pytest.approx(60, abs=2), pytest.approx(7200, abs=2)]
    assert not any("oldest" in event for event in sent)
    # A scroll takes only the tiles' prices away.
    board.send_tiles({"type": "kiosk_hidden", "part": "grid"})
    board.show_sell_list(NO_SELL_LIST)
    assert (sent[-1]["chips"], sent[-1]["sell_list"]) == ([], [])
