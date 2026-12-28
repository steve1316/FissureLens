"""Tell at once which tiles the game's tooltip covers, from where the mouse is and one thin screen copy.

The tooltip opens to the right of the tile under the mouse. It covers the two tiles beside that one, over as many rows as it is tall. Reading the
names again finds that out too, but only a moment later. A covered tile's frame is gone at once, so one strip down the next column's right border
says which rows the tooltip covers. The mouse's place comes from Windows, as it does for a screen reader, and only says which strip to look at.
"""

from collections.abc import Callable
from typing import NamedTuple

import numpy as np

from api.capture.window import GameWindow
from api.catalog.catalog import Item
from api.kiosk.names import TileRead
from api.kiosk.places import MEASURED
from api.kiosk.places import Grid
from api.kiosk.places import Panel
from api.kiosk.places import to_gray

# How many tiles beside the one under the mouse the tooltip covers. It is 559 pixels wide where the columns are 275 apart.
TOOLTIP_TILES = 2
# The part of a tile's right border that is looked at: from this share of the tile's height down to its bottom. That part is next to the name and
# to our chip. A tooltip that ends higher up leaves both free.
LOWER = 0.6
# The same for a tooltip that can begin in the middle of a tile: only this share of the tile, at its bottom.
LOWEST = 0.15
# How many pixels to each side of the border are copied. The grid is found to about a pixel.
REACH = 3
# A border's strength is the usual step in brightness across it, 0 to 255. Measured on saved pictures: 4 to 77 for a free tile, 0 for a covered one.
# A border is hidden when it has less than this share of the strength it had when its tile was last read, so a tooltip that fades in counts early.
HIDDEN_SHARE = 0.5
# Without a remembered strength, and at the very least, a border under this is hidden.
HIDDEN_BELOW = 2.0
# A border is back when it has at least this share of its strength. Less than all of it, because the scene behind the tiles moves.
BACK_SHARE = 0.8
# What the name of a part with a tall tooltip ends with. A blueprint's tooltip lists what it costs to build. It is up to 1030 pixels tall on a
# 1440 pixel window, and it slides up when there is no room below, so it can cover every row.
TALL_ENDING = "Blueprint"


# A row of the sell list opens its tooltip to the left, over the last columns of tiles. It reaches this far left of the panel, and a short one
# begins this far above the row's center and ends this far below it, in units.
SELL_LIST_REACH = 557 / MEASURED
SELL_LIST_ABOVE = 26 / MEASURED
SELL_LIST_BELOW = 226 / MEASURED


class Tooltip(NamedTuple):
    """Where the tooltip of the thing under the mouse goes."""

    # What it belongs to: `tile` with its row and column, or `sell_list` with its row and 0.
    source: tuple[str, int, int]
    # The columns of tiles that the mouse and the tooltip can change.
    touched: range
    # The columns that the tooltip covers.
    columns: range
    # The rows of tiles that it is expected to cover. A tall one can cover all of them.
    rows: range
    # Whether those rows are sure for as long as the mouse stays. Otherwise they only count until the tooltip can be seen.
    is_sure: bool


def find_tile(grid: Grid, x: float, y: float) -> tuple[int, int] | None:
    """Find the tile at a place in the game's window.

    Args:
        grid: Where the tiles are.
        x: The place, in pixels from the window's left edge.
        y: The same from its top edge.

    Returns:
        The tile's row and column, or `None` for a place between tiles or beside the grid. The rows that are cut off above and below count too.
    """
    column, across = divmod(x - grid.left, grid.step_x)
    row, down = divmod(y - grid.top, grid.step_y)
    if 0 <= column < grid.columns and -1 <= row <= grid.rows and across <= grid.tile and down <= grid.tile:
        return int(row), int(column)
    return None


def find_tooltip(grid: Grid, panel: Panel, scale: float, x: float, y: float, get_tile: Callable[[int, int], Item | None], get_row: Callable[[int], tuple[bool, Item | None]]) -> Tooltip | None:
    """Work out which tiles the tooltip covers, before it can be seen.

    Args:
        grid: Where the tiles are.
        panel: Where the sell list is.
        scale: Pixels per unit.
        x: The mouse's place, in pixels from the window's left edge.
        y: The same from its top edge.
        get_tile: Gives the part on a tile, or `None` when it is not known.
        get_row: Gives whether the sell list has a row at a place in view, and its part.

    Returns:
        The tooltip, or `None` when the mouse is on nothing that has one.
    """
    under = find_tile(grid, x, y)
    if under:
        row, column = under
        item = get_tile(row, column)
        tall = item is not None and item.name.endswith(TALL_ENDING)
        columns = range(column + 1, min(column + 1 + TOOLTIP_TILES, grid.columns))
        return Tooltip(("tile", row, column), range(column, column + 1 + TOOLTIP_TILES), columns, range(grid.rows) if tall else range(row, row + 1), False)
    row = round((y - panel.first_y) / panel.row)
    if not panel.left <= x < panel.right or not 0 <= row < panel.rows:
        return None
    there, item = get_row(row)
    if not there:
        return None
    edge = panel.left - SELL_LIST_REACH * scale
    first = next((column for column in range(grid.columns) if grid.left + column * grid.step_x + grid.tile > edge), grid.columns)
    rows, is_short = range(grid.rows), item is not None and not item.name.endswith(TALL_ENDING)
    if is_short:
        center = panel.first_y + row * panel.row
        top, bottom = center - SELL_LIST_ABOVE * scale, center + SELL_LIST_BELOW * scale
        # From the name down to the end of the chip.
        meets = [at for at in rows if grid.top + at * grid.step_y + LOWER * grid.tile < bottom and grid.top + (at + 1) * grid.step_y > top]
        rows = range(meets[0], meets[-1] + 1) if meets else range(0)
    return Tooltip(("sell_list", row, 0), range(first, grid.columns), range(first, grid.columns), rows, is_short)


def measure_border(band: np.ndarray) -> float:
    """Measure how clearly a border that runs down a narrow picture can be seen.

    Args:
        band: A few columns around the border: rows, columns, then blue, green and red.

    Returns:
        The usual step in brightness across the border, 0 to 255. The clearest of the columns speaks for it.
    """
    if band.shape[0] == 0 or band.shape[1] < 2:
        return 0.0
    gray = to_gray(band)
    return float(np.median(np.abs(np.diff(gray, axis=1)), axis=0).max())


class Hover:
    """Knows how clear every tile's border was at the last read, and looks whether the tooltip hides some now."""

    def __init__(self, grid: Grid) -> None:
        """Start with nothing remembered.

        Args:
            grid: Where the tiles are.
        """
        self._grid = grid
        self._strengths: dict[tuple[int, int], float] = {}

    def remember(self, pixels: np.ndarray, tiles: list[TileRead], before: "Hover | None") -> None:
        """Take in the picture that the names were just read from.

        Args:
            pixels: The whole game window: rows, columns, then blue, green and red.
            tiles: What each tile's name said. Only a tile with a name is surely free.
            before: The one from the last read, if the list has not moved since. It still knows the tiles that are covered now.
        """
        self._strengths = dict(before._strengths) if before else {}
        for tile in tiles:
            if tile.item:
                left, top, bottom = self._place(tile.row, tile.column)
                if left >= 0 and top >= 0:
                    self._strengths[(tile.row, tile.column)] = measure_border(pixels[top:bottom, left : left + 2 * REACH + 1])

    def find_back(self, grab: Callable[[int, int, int, int], np.ndarray], game: GameWindow, tiles: frozenset[tuple[int, int]]) -> frozenset[tuple[int, int]]:
        """Look which tiles a tooltip has left, by their borders.

        Args:
            grab: Copies a part of the screen: left, top, width and height in screen pixels.
            game: The game's window.
            tiles: The row and column of the tiles that a tooltip covered a moment ago.

        Returns:
            Those of them that can be seen again. One column answers for its neighbours, because one tooltip covered them all.
        """
        column = min(beside for _, beside in tiles)
        strip = self._copy(grab, game, column)
        back = set()
        for row in {row for row, _ in tiles}:
            known = self._strengths.get((row, column), 0.0)
            if strip is not None and known >= HIDDEN_BELOW and self._measure(strip, row) >= BACK_SHARE * known:
                back.add(row)
        return frozenset(tile for tile in tiles if tile[0] in back)

    def look(self, grab: Callable[[int, int, int, int], np.ndarray], game: GameWindow, tooltip: Tooltip | None) -> frozenset[tuple[int, int]]:
        """Look which tiles the tooltip covers right now.

        Args:
            grab: Copies a part of the screen: left, top, width and height in screen pixels.
            game: The game's window.
            tooltip: Where it goes, or `None` when there is none.

        Returns:
            The row and column of every covered tile. It is empty when the tooltip opens beside the grid.
        """
        if tooltip is None or not tooltip.columns:
            return frozenset()
        column = tooltip.columns[0]
        strip = self._copy(grab, game, column)
        if strip is None:
            return frozenset()
        covered = set()
        for row in range(self._grid.rows):
            hidden = self._measure(strip, row) < max(HIDDEN_BELOW, HIDDEN_SHARE * self._strengths.get((row, column), 0.0))
            if tooltip.source[0] == "sell_list" and not hidden:
                # The tooltip of a sell list row can begin anywhere, so one that covers just the tile's lowest part counts too.
                bottom = round(row * self._grid.step_y + self._grid.tile)
                hidden = measure_border(strip[bottom - round(LOWEST * self._grid.tile) : bottom]) < HIDDEN_BELOW
            if hidden:
                covered.update((row, beside) for beside in tooltip.columns)
        return frozenset(covered)

    def _copy(self, grab: Callable[[int, int, int, int], np.ndarray], game: GameWindow, column: int) -> np.ndarray | None:
        """Copy a thin strip down the right border of a column's tiles.

        Args:
            grab: Copies a part of the screen.
            game: The game's window.
            column: Which column.

        Returns:
            The strip, from the first row's top edge on, or `None` when it is not all inside the window.
        """
        grid = self._grid
        left, top = self._place(0, column)[0], round(grid.top)
        height = round((grid.rows - 1) * grid.step_y + grid.tile)
        if left < 0 or top < 0 or left + 2 * REACH + 1 > game.width or top + height > game.height:
            return None
        return grab(game.left + left, game.top + top, 2 * REACH + 1, height)

    def _measure(self, strip: np.ndarray, row: int) -> float:
        """Measure one tile's border in a strip from `_copy`.

        Args:
            strip: The strip.
            row: The tile's row.

        Returns:
            Its strength.
        """
        start = row * self._grid.step_y
        return measure_border(strip[round(start + LOWER * self._grid.tile) : round(start + self._grid.tile)])

    def _place(self, row: int, column: int) -> tuple[int, int, int]:
        """Work out where the looked-at part of a tile's right border is.

        Args:
            row: The tile's row, where 0 is the first whole row.
            column: The tile's column.

        Returns:
            The left edge of the copied columns, and the top and bottom of the looked-at part, in window pixels.
        """
        grid = self._grid
        right, top = round(grid.left + column * grid.step_x + grid.tile), round(grid.top) + row * grid.step_y
        return right - REACH - 1, round(top + LOWER * grid.tile), round(top + grid.tile)
