"""Watch the kiosk's grid with one cheap screen copy per look, and say when something changed.

Every copy of the screen costs about 5.5 ms however small it is, so a look is one band and not several strips. A band runs through the names of
one row of tiles, across all columns. The bands take turns, so every row is seen a few times a second, and a scroll is seen at once, because it
changes every band. Each band is split into one cell per tile, so that the mouse over one tile is told apart from the whole list moving.
"""

from collections.abc import Callable
from typing import NamedTuple

import numpy as np

from api.capture.window import GameWindow
from api.kiosk.names import LAST_LINE
from api.kiosk.names import LETTER_BRIGHT
from api.kiosk.names import LINE_STEP
from api.kiosk.names import is_filled
from api.kiosk.places import TILE
from api.kiosk.places import Grid
from api.kiosk.places import find_brightest

# How far a band reaches above and below the middle of a name's last line, in units. It takes in the last two lines.
BAND_ABOVE = LINE_STEP * 1.5
BAND_BELOW = LINE_STEP * 0.5
# A cell has changed when its pixels differ by more than this on average, 0 to 255. The kiosk's background is still, apart from small sparks.
CELL_CHANGED = 2.0
# A tooltip changes this many cells of a row at most: the tile under the mouse and the two tiles that it covers. More than that, and the whole
# list moved, was sorted, or something covers it.
TOOLTIP_CELLS = 3
# When the mouse's place is known, the cells that its tooltips can explain do not count. This many other changed cells may still be chance.
SPARE_CELLS = 1
# A list that moves takes every name along. When this many names of a row are where they were, only the mouse and its tooltips changed the rest.
STILL_NAMES = 2
# How many of a name's letter pixels may differ while it still counts as in its place. A list that moved by 2 pixels is over this for every name.
STILL_SHARE = 0.5

Grab = Callable[[int, int, int, int], np.ndarray]


class Look(NamedTuple):
    """What one look at the grid found."""

    # How many tiles' cells differ from the picture that was read last.
    changed: int
    # Whether so many changed that the list itself moved, and nothing under it can be trusted.
    wide: bool


class Watcher:
    """Looks at the names of one row per look and compares them with the picture that the chips were made from."""

    def __init__(self, grid: Grid) -> None:
        """Work out where the bands are.

        Args:
            grid: Where the tiles are.
        """
        scale = grid.tile / TILE
        self._grid = grid
        self._left = round(grid.left)
        self._width = round((grid.columns - 1) * grid.step_x + grid.tile)
        self._height = round((BAND_ABOVE + BAND_BELOW) * scale)
        # The top edge of every row's band, in window pixels.
        self._tops = [round(grid.top + row * grid.step_y + (LAST_LINE - BAND_ABOVE) * scale) for row in range(grid.rows)]
        self._cells = [(round(column * grid.step_x), round(column * grid.step_x + grid.tile)) for column in range(grid.columns)]
        # Each band as it was when the chips were made.
        self._reference: list[np.ndarray] = []
        self._turn = 0
        # The columns that the mouse and its tooltips have touched since the picture was remembered.
        self._excused: set[int] = set()

    @property
    def grid(self) -> Grid:
        """Where the tiles were when the picture was remembered."""
        return self._grid

    def remember(self, pixels: np.ndarray) -> None:
        """Take a picture of the whole window as the one that the chips were made from.

        Args:
            pixels: The whole game window: rows, columns, then blue, green and red.
        """
        self._reference = [pixels[top : top + self._height, self._left : self._left + self._width].astype(np.int16) for top in self._tops]

    def look(self, grab: Grab, game: GameWindow) -> Look:
        """Copy the next row's band and compare it with the remembered picture.

        Args:
            grab: Copies a part of the screen: left, top, width, height in screen pixels.
            game: Where the game's window is.

        Returns:
            How much differs.
        """
        if not self._reference:
            return Look(0, False)
        self._turn = (self._turn + 1) % len(self._tops)
        band = self._copy(grab, game, self._turn)
        differs = self._differ(band, self._reference[self._turn])
        changed = sum(differs)
        others = [differ for column, differ in enumerate(differs) if column not in self._excused]
        if self._excused and len(others) > SPARE_CELLS:
            # Moving the mouse from tile to tile changes many cells: one tile dims, another lights up, and the tooltip goes elsewhere.
            wide = sum(others) > SPARE_CELLS
        else:
            # In a narrow grid a tooltip can change every cell but one.
            wide = changed > min(TOOLTIP_CELLS, len(self._cells) - 1)
        # A mouse that swept over the grid leaves too few other cells to tell, so the names have the last word.
        return Look(changed, wide and self._count_still(band, self._reference[self._turn]) < STILL_NAMES)

    def excuse(self, column: int) -> None:
        """Take note that the mouse is on a tile. That tile lights up and its tooltip covers the next ones, in any row, now or a moment ago.

        Args:
            column: The tile's column.
        """
        self._excused.update(range(column, column + TOOLTIP_CELLS))

    def _copy(self, grab: Grab, game: GameWindow, row: int) -> np.ndarray:
        """Copy one row's band from the screen.

        Args:
            grab: Copies a part of the screen.
            game: Where the game's window is.
            row: Which row's band.

        Returns:
            The band as 16-bit numbers, so that two of them can be subtracted.
        """
        return grab(game.left + self._left, game.top + self._tops[row], self._width, self._height).astype(np.int16)

    def _differ(self, band: np.ndarray, other: np.ndarray) -> list[bool]:
        """Compare two copies of a band, tile by tile.

        Args:
            band: One copy.
            other: The other copy.

        Returns:
            For every column, whether its cell differs.
        """
        if band.shape != other.shape:
            return [True] * len(self._cells)
        apart = np.abs(band - other).mean(axis=(0, 2))
        return [bool(apart[left:right].mean() > CELL_CHANGED) for left, right in self._cells]

    def _count_still(self, band: np.ndarray, other: np.ndarray) -> int:
        """Count the names that are where they were. A tile under the mouse keeps its letters, and a tile without a name does not count.

        Args:
            band: What the screen shows.
            other: The same band of the remembered picture.

        Returns:
            How many names.
        """
        if band.shape != other.shape:
            return 0
        now, before = find_brightest(band) >= LETTER_BRIGHT, find_brightest(other) >= LETTER_BRIGHT
        still = 0
        for left, right in self._cells:
            name = before[:, left:right]
            letters = np.count_nonzero(name)
            still += is_filled(name) and np.count_nonzero(now[:, left:right] != name) <= STILL_SHARE * letters
        return int(still)
