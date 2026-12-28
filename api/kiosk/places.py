"""Find the Ducat Kiosk in a picture of the game: its title, its grid of tiles and its sell list.

The title says whether this is the kiosk at all. The tiles are found by their borders, because the grid has another number of columns at another
HUD scale and the end of the list does not rest on a whole row. Sizes below are in units: pixels of a 1920x1080 window at 100% HUD scale, as in
`api/layout/fit.py`. They were measured on a 2560x1440 window, so each one is written as its measured pixels divided by `MEASURED`.
"""

import hashlib
import math
from typing import NamedTuple

import numpy as np
from rapidfuzz import fuzz

from api.layout.fit import Window
from api.layout.fit import base_scale
from api.ocr.engine import READ_HEIGHT
from api.ocr.engine import OcrEngine
from api.ocr.engine import resize

# Pixels per unit of the window that everything here was measured on.
MEASURED = 4 / 3
# The window that everything here was measured on.
MEASURED_WIDTH = 2560
MEASURED_HEIGHT = 1440

# A tile's side.
TILE = 237 / MEASURED
# From one row to the next, as a share of a tile's side. Unlike the columns, the rows are never spread out.
ROW_STEP = 1.1844
# The space between the last column and the sell list, in units. It holds the scrollbar. Measured: 73 to 87 pixels at 100%. It is searched in steps.
GRID_SPARE = (66 / MEASURED, 94 / MEASURED)
GRID_SPARE_STEP = 2 / MEASURED
# The gap between two columns, as a share of a tile's side. Measured: 0.16 at a HUD scale of 100% and 90%, and 0.22 at 80%.
GAPS = (0.1, 0.45)
# A grid never has more columns than this.
MAX_COLUMNS = 16
# Where the first column's left edge is, in units. It is the same at every HUD scale and window size.
GRID_LEFT = 129 / MEASURED
# Where the list is cut off at the bottom, measured from the window's middle.
LIST_BOTTOM = (1308 - MEASURED_HEIGHT / 2) / MEASURED
# The same for the top.
LIST_TOP = (266 - MEASURED_HEIGHT / 2) / MEASURED
# How far below a tile's top its name can begin. A row that is cut off above that still shows its whole names and the place for our chips. The end
# of the list rests like that.
NAME_TOP = 144 / MEASURED

# How much of a tile's height may hang below the list's end. A row that is cut off there shows neither its whole names nor the place for our chips.
CUT_SHARE = 0.05
# A new look at rows that did not move can find them this many pixels away. The old places are kept then, or every chip would be drawn anew.
SAME_PLACE = 1.5

# The part of the title that says `DUCAT KIOSK`, measured from the window's top left corner.
TITLE_LEFT = 610 / MEASURED
TITLE_RIGHT = 1030 / MEASURED
TITLE_TOP = 54 / MEASURED
TITLE_BOTTOM = 122 / MEASURED
TITLE_TEXT = "DUCATKIOSK"
# How alike the read title must be, 0 to 100. The letters are far apart, so the reader may drop or split one.
TITLE_SCORE = 80
# How bright the title's letters must be, 0 to 255. Under a dialog the game dims them to about 35.
TITLE_BRIGHT = 120

# The sell list's panel, measured from the window's right edge and its middle.
PANEL_LEFT = (1820 - MEASURED_WIDTH) / MEASURED
PANEL_RIGHT = (2430 - MEASURED_WIDTH) / MEASURED
PANEL_FIRST_Y = (315 - MEASURED_HEIGHT / 2) / MEASURED
PANEL_ROW = 51.2 / MEASURED
PANEL_ROWS = 16
PANEL_TOTAL_Y = (1157 - MEASURED_HEIGHT / 2) / MEASURED

# How many pixels the first column and the list's top may be off their measured places.
START_REACH = 3
LIST_REACH = 5
# A border is a step in brightness of at least this much, 0 to 255.
EDGE_MIN = 3
# A border is straight. This share of a tile's side must be steps in a row, or it is dust, a picture or a name.
LINE_LENGTH = 0.2
LINE_FULL = 0.8
# How far a border may be from where it should be, in pixels, and still count.
EDGE_REACH = 2
# The share of one tile's side that must be a border for a column or a row of tiles to be there.
EDGE_SHARE = 0.45
# A tile is free when this share of its right and of its bottom border shows, looked for this many pixels to each side.
FRAME_SHARE = 0.7
FRAME_REACH = 4
# The HUD scales that are tried, first roughly and then finely around the best one.
HUD_RANGE = (0.5, 1.03)
HUD_STEP = 0.005
HUD_FINE = 0.0005
# A grid needs at least this many tile sides' worth of borders along one direction, or it is not a grid.
MIN_BORDERS = 1.2
# How many title pictures are remembered.
KEPT_TITLES = 64

# Whether a title picture said `DUCAT KIOSK`, by the picture's hash. The same picture is never read twice.
_titles: dict[bytes, bool] = {}


class Grid(NamedTuple):
    """Where the tiles are, in window pixels."""

    # Left edge of the first column's tiles.
    left: float
    # Top edge of the first whole row of tiles.
    top: float
    # Side of a tile.
    tile: float
    # Column to column.
    step_x: float
    # Row to row.
    step_y: float
    columns: int
    # Whole rows only. A cut row at the top or the bottom is not counted.
    rows: int
    # Where the list is cut off.
    bottom: float
    # The same for the top.
    list_top: float


class Panel(NamedTuple):
    """Where the sell list is, in window pixels."""

    # The panel's left edge.
    left: float
    # Its right edge. Our sell list chips start right of it.
    right: float
    # Center of the first row.
    first_y: float
    # Row height.
    row: float
    # How many rows fit.
    rows: int
    # Center of the TOTAL line.
    total_y: float


class Kiosk(NamedTuple):
    """The kiosk as it is on screen."""

    # Pixels per unit.
    scale: float
    # `None` when no tile is in view, for example after a search without results.
    grid: Grid | None
    panel: Panel


class Run(NamedTuple):
    """Tiles in a row along one direction, found by their borders."""

    # Where the first tile starts, in pixels.
    start: float
    # First edge to first edge, in pixels.
    step: float
    # How many tiles follow each other without a hole.
    tiles: int
    # How strong the borders are. Higher is better.
    score: float


def to_gray(pixels: np.ndarray) -> np.ndarray:
    """Turn a picture grey. Adding the colors one by one is several times faster than a sum over them.

    Args:
        pixels: Rows, columns, then blue, green and red.

    Returns:
        The usual brightness of every pixel, 0 to 255, as 16-bit numbers that can be subtracted.
    """
    gray = pixels[:, :, 0].astype(np.int16)
    gray += pixels[:, :, 1]
    gray += pixels[:, :, 2]
    gray //= 3
    return gray


def find_brightest(pixels: np.ndarray) -> np.ndarray:
    """Find every pixel's strongest color. This is several times faster than `max` over the colors.

    Args:
        pixels: Rows, columns, then blue, green and red.

    Returns:
        One number per pixel.
    """
    return np.maximum(np.maximum(pixels[:, :, 0], pixels[:, :, 1]), pixels[:, :, 2])


def count_edges(gray: np.ndarray, axis: int, length: int) -> np.ndarray:
    """Count the pixels of straight borders on every line across a picture.

    Args:
        gray: The picture in grey, as 16-bit numbers.
        axis: 0 to count along every row (for horizontal borders), 1 to count down every column (for vertical ones).
        length: How many pixels in a row make a straight border.

    Returns:
        One count per row or column. Each is the best of its `EDGE_REACH` neighbours, so a border that is a pixel off still counts.
    """
    steps = np.abs(np.diff(gray, axis=axis)) >= EDGE_MIN
    # Look along the border: rows for horizontal borders, columns for vertical ones.
    along = 1 - axis
    sums = np.cumsum(steps, axis=along, dtype=np.int32)
    head, tail = [slice(None)] * 2, [slice(None)] * 2
    head[along], tail[along] = slice(length, None), slice(None, -length)
    straight = (sums[tuple(head)] - sums[tuple(tail)]) >= LINE_FULL * length
    counts = straight.sum(axis=along).astype(np.float32)
    padded = np.pad(counts, EDGE_REACH)
    return np.max([padded[shift : shift + len(counts)] for shift in range(2 * EDGE_REACH + 1)], axis=0)


def pair_edges(edges: np.ndarray, tile: float, step: float) -> np.ndarray:
    """Work out, for every place, how well a tile could start there. A tile is there when both of its edges are, so the weaker edge decides.

    Args:
        edges: Border counts from `count_edges`.
        tile: A tile's side in pixels.
        step: First edge to first edge in pixels. The answer gets this many zeros at its end, so that looking past the picture finds nothing.

    Returns:
        One number per place, and zeros after the last place where a whole tile fits.
    """
    reach = max(0, len(edges) - round(tile))
    both = np.minimum(edges[:reach], edges[round(tile) : round(tile) + reach])
    return np.concatenate([both, np.zeros(int(step) + 2, np.float32)])


def find_phase(both: np.ndarray, step: float, start: float | None = None) -> tuple[int, float]:
    """Find where a row of tiles at a known step fits the borders best.

    Args:
        both: From `pair_edges`.
        step: First edge to first edge in pixels.
        start: Where the first tile starts, when that is known to a few pixels.

    Returns:
        Where the first tile starts, in pixels below one step, and the sum of the borders that this start hits.
    """
    reach = len(both) - int(step) - 2
    if reach <= 0:
        return 0, 0.0
    jumps = np.round(np.arange(0, reach, step)).astype(int)
    starts = np.arange(int(step)) if start is None else np.arange(max(0, round(start) - START_REACH), round(start) + START_REACH + 1)
    sums = both[np.minimum(starts[:, None] + jumps[None, :], len(both) - 1)].sum(axis=1)
    best = int(sums.argmax())
    return int(starts[best]), float(sums[best])


def find_run(edges: np.ndarray, tile: float, step: float, holes: bool, start: float | None = None) -> Run | None:
    """Find tiles that follow each other at a known size and step.

    Args:
        edges: Border counts from `count_edges`.
        tile: A tile's side in pixels.
        step: First edge to first edge in pixels.
        holes: Whether tiles may be missing in the middle. A tooltip hides whole columns, but never a whole row.
        start: Where the first tile starts, when that is known to a few pixels.

    Returns:
        The tiles from the first to the last one found, or the longest run without a hole. `None` when there is no tile.
    """
    both = pair_edges(edges, tile, step)
    phase, score = find_phase(both, step, start)
    places = np.round(np.arange(phase, len(both) - int(step) - 2, step)).astype(int)
    there = both[places] >= EDGE_SHARE * tile
    if holes and there.any():
        found = np.flatnonzero(there)
        return Run(float(places[found[0]]), step, int(found[-1] - found[0] + 1), score)
    # The longest stretch of tiles without a hole.
    first, tiles, at = 0, 0, 0
    while at < len(there):
        end = at
        while end < len(there) and there[end]:
            end += 1
        if end - at > tiles:
            first, tiles = at, end - at
        at = end + 1
    if tiles == 0:
        return None
    return Run(float(places[first]), step, tiles, score)


def sharpen(edges: np.ndarray, run: Run, tile: float, keep_step: bool = False) -> Run:
    """Move a run onto the borders that are really there, and measure its step from them.

    The HUD scale is only tried in small steps, and a tile is not exactly as wide as the step says. Both would put the last column pixels off.

    Args:
        edges: Border counts from `count_edges`.
        run: The run as `find_run` saw it.
        tile: A tile's side in pixels.
        keep_step: Whether the step is already known well, so that only the start is fitted. Three rows are too few to measure a step.

    Returns:
        The run with its start and step fitted to the first edges of its tiles. A run with one tile only gets a better start.
    """
    reach = 2 * EDGE_REACH + 1
    at, found = [], []
    for index in range(run.tiles):
        guess = round(run.start + index * run.step)
        low = max(0, guess - reach)
        nearby = edges[low : guess + reach + 1]
        # A column behind a tooltip has no border and must not pull the fit.
        if nearby.size == 0 or nearby.max() < EDGE_SHARE * tile:
            continue
        # The counts are widened, so a border is a flat top. Its middle is the border.
        at.append(index)
        found.append(low + float(np.flatnonzero(nearby == nearby.max()).mean()))
    if keep_step or len(at) < 2:
        return run._replace(start=float(np.median([place - index * run.step for index, place in zip(at, found, strict=True)]))) if at else run
    step, start = np.polyfit(at, found, 1)
    return Run(float(start), float(step), run.tiles, run.score)


def clear_above(edges: np.ndarray, top: float) -> np.ndarray:
    """Drop the borders above the list. The buttons and boxes there can look like one more row of tiles.

    Args:
        edges: Border counts of the pixel rows, from `count_edges`.
        top: Where the list begins, in pixels.

    Returns:
        The counts, with zeros above the list.
    """
    edges = edges.copy()
    edges[: max(0, round(top) - LIST_REACH)] = 0
    return edges


def fit_ends(grid: Grid) -> Grid:
    """Add the row above the first whole one, when only its pictures are cut off, and drop the ones that the list's end cuts off.

    Args:
        grid: The grid with the rows that were found.

    Returns:
        The grid with every row that can be read, and no other.
    """
    room = grid.bottom + CUT_SHARE * grid.tile - grid.top - grid.tile
    grid = grid._replace(rows=max(1, min(grid.rows, int(room // grid.step_y) + 1)))
    top = grid.top - grid.step_y
    return grid._replace(top=top, rows=grid.rows + 1) if top + NAME_TOP / TILE * grid.tile >= grid.list_top else grid


def find_grid(pixels: np.ndarray, window: Window) -> Grid | None:
    """Find the tiles in a picture of the game's window. The HUD scale is measured from them, because the saved one can be old.

    Args:
        pixels: The whole window: rows, columns, then blue, green and red.
        window: The window's size.

    Returns:
        The grid, or `None` when no regular rows and columns of tiles are in view.
    """
    base = base_scale(window)
    gray = to_gray(pixels)
    length = max(8, round(LINE_LENGTH * TILE * base * HUD_RANGE[0]))
    # A column's count does not depend on its neighbours, so one pass serves every HUD scale. The sell list starts further left at a bigger scale.
    everywhere = count_edges(gray, 1, length)

    def cut(hud: float) -> int:
        """Find where the grid's side of the window ends.

        Args:
            hud: The HUD scale, where 1.0 is 100%.

        Returns:
            The sell list's left edge in pixels.
        """
        return round(window.width + PANEL_LEFT * base * hud)

    def fit(hud: float) -> tuple[float, float]:
        """Score one HUD scale by the columns of tiles it would give.

        Args:
            hud: The HUD scale to try, where 1.0 is 100%.

        Returns:
            The sum of the borders that its best columns hit, and the step between those columns.
        """
        tile, start = TILE * base * hud, GRID_LEFT * base * hud
        both, steps = pair_edges(everywhere[: cut(hud)], tile, tile), []
        # The game puts as many columns as fit and widens the gaps until they fill the space, so the step does not follow from the size of a tile.
        for spare in np.arange(GRID_SPARE[0], GRID_SPARE[1], GRID_SPARE_STEP):
            wide = cut(hud) - start - spare * base * hud - tile
            steps += [wide / (count - 1) for count in range(2, MAX_COLUMNS + 1) if GAPS[0] <= wide / (count - 1) / tile - 1 <= GAPS[1]]
        if not steps:
            return 0.0, 0.0
        places = round(start) + np.arange(-START_REACH, START_REACH + 1)[:, None, None] + np.round(np.arange(MAX_COLUMNS)[None, None, :] * np.array(steps)[None, :, None]).astype(int)
        hits = np.where(places < len(both), both[np.clip(places, 0, len(both) - 1)], 0).sum(axis=2)
        best = np.unravel_index(int(hits.argmax()), hits.shape)
        return float(hits[best]), float(steps[best[1]])

    rough = max(map(float, np.arange(HUD_RANGE[0], HUD_RANGE[1] + HUD_STEP / 2, HUD_STEP)), key=fit)
    hud = max(map(float, np.arange(rough - HUD_STEP, rough + HUD_STEP + HUD_FINE / 2, HUD_FINE)), key=fit)
    found = base * hud
    tile, step_x = TILE * found, fit(hud)[1]
    if not step_x:
        return None
    columns = find_run(everywhere[: cut(hud)], tile, step_x, True, GRID_LEFT * found)
    if columns is None or columns.score < MIN_BORDERS * tile:
        return None
    columns = sharpen(everywhere, columns, tile)
    step_y = ROW_STEP * tile
    middle = window.height / 2
    across = clear_above(count_edges(gray[:, : cut(hud)], 0, length), middle + LIST_TOP * found)
    rows = find_run(across, tile, step_y, False)
    if rows is None:
        return None
    rows = sharpen(across, rows, tile, True)
    # A step between two pixels is counted at the first one, so the border itself is half a pixel further.
    return fit_ends(Grid(columns.start + 0.5, rows.start + 0.5, tile, columns.step, rows.step, columns.tiles, rows.tiles, middle + LIST_BOTTOM * found, middle + LIST_TOP * found))


def refit_rows(pixels: np.ndarray, grid: Grid, first: int = 0) -> Grid | None:
    """Find the rows again after the list moved, with everything else as it was. It looks at two columns only, which is quick.

    Args:
        pixels: The whole window: rows, columns, then blue, green and red.
        grid: The grid as it was found before.
        first: The left one of the two columns. A tooltip over them would hide the rows.

    Returns:
        The grid with its new top edge and number of whole rows, or `None` when no whole row is in view.
    """
    start = grid.left + first * grid.step_x
    left, right = max(0, round(start) - EDGE_REACH), round(start + grid.step_x * min(grid.columns - 1 - first, 1) + grid.tile) + EDGE_REACH
    gray = to_gray(pixels[:, left:right])
    across = clear_above(count_edges(gray, 0, max(8, round(LINE_LENGTH * grid.tile))), grid.list_top)
    rows = find_run(across, grid.tile, grid.step_y, False)
    if rows is None:
        return None
    rows = sharpen(across, rows, grid.tile, True)
    new = fit_ends(grid._replace(top=rows.start + 0.5, rows=rows.tiles))
    return grid if new.rows == grid.rows and abs(new.top - grid.top) <= SAME_PLACE else new


def is_free(pixels: np.ndarray, grid: Grid, row: int, column: int) -> bool:
    """Check whether a tile's frame can be seen. A tooltip or a dialog over the tile hides it.

    Only the right and the bottom border count. The tooltip opens to the right of the tile under the mouse and grows downward, and the bottom
    border is next to both the name and our chip. Measured on saved pictures: a free tile shows 0.9 or more of each, a covered one 0.4 or less.

    Args:
        pixels: The whole window: rows, columns, then blue, green and red.
        grid: Where the tiles are.
        row: The tile's row, where 0 is the first whole row.
        column: The tile's column.

    Returns:
        Whether nothing lies over the tile's right and bottom border.
    """
    # Only the part beside the name counts. Above it the tile can be cut off by the list's edge, or lie under a tooltip that leaves the name free.
    left, top = round(grid.left + column * grid.step_x), round(grid.top + row * grid.step_y + NAME_TOP / TILE * grid.tile)
    # Rounded from the exact places. Rounding the rounded ones again could end a pixel off, next to a border that is one pixel wide.
    right, bottom = round(grid.left + column * grid.step_x + grid.tile), round(grid.top + row * grid.step_y + grid.tile)
    reach = FRAME_REACH
    if left < 0 or top < 0 or bottom + reach >= pixels.shape[0] or right + reach >= pixels.shape[1]:
        return False
    beside = to_gray(pixels[top:bottom, right - reach - 1 : right + reach + 1])
    below = to_gray(pixels[bottom - reach - 1 : bottom + reach + 1, left:right])
    # The border is one of the lines in each band, so the best line speaks for it.
    seen_beside = (np.abs(np.diff(beside, axis=1)) >= EDGE_MIN).mean(axis=0).max()
    seen_below = (np.abs(np.diff(below, axis=0)) >= EDGE_MIN).mean(axis=1).max()
    return bool(min(seen_beside, seen_below) >= FRAME_SHARE)


def place_panel(window: Window, scale: float) -> Panel:
    """Work out where the sell list is. It hangs on the window's right edge and its middle.

    Args:
        window: The window's size.
        scale: Pixels per unit.

    Returns:
        The sell list's places.
    """
    middle = window.height / 2
    return Panel(window.width + PANEL_LEFT * scale, window.width + PANEL_RIGHT * scale, middle + PANEL_FIRST_Y * scale, PANEL_ROW * scale, PANEL_ROWS, middle + PANEL_TOTAL_Y * scale)


def title_corner(scale: float) -> tuple[int, int]:
    """Work out how much of the window's top left corner holds the title. A copy of just that corner is enough for `reads_title`.

    Args:
        scale: Pixels per unit.

    Returns:
        The corner's width and height in pixels.
    """
    return math.ceil(TITLE_RIGHT * scale), math.ceil(TITLE_BOTTOM * scale)


def reads_title(engine: OcrEngine, pixels: np.ndarray, scale: float) -> bool:
    """Check whether the window's title says `DUCAT KIOSK` in full brightness.

    Args:
        engine: The loaded OCR models.
        pixels: The whole window: rows, columns, then blue, green and red.
        scale: Pixels per unit.

    Returns:
        Whether this is the kiosk and nothing dims or covers its title.
    """
    crop = pixels[round(TITLE_TOP * scale) : round(TITLE_BOTTOM * scale), round(TITLE_LEFT * scale) : round(TITLE_RIGHT * scale)]
    if crop.size == 0 or crop.max() < TITLE_BRIGHT:
        return False
    key = hashlib.blake2b(crop.tobytes(), digest_size=16).digest()
    if key not in _titles:
        if len(_titles) >= KEPT_TITLES:
            _titles.clear()
        height, width = crop.shape[:2]
        text = engine.read_lines([resize(np.ascontiguousarray(crop), int(width * READ_HEIGHT / height), READ_HEIGHT)])[0].text
        _titles[key] = fuzz.partial_ratio(TITLE_TEXT, "".join(text.upper().split())) >= TITLE_SCORE
    return _titles[key]


def find_kiosk(engine: OcrEngine, pixels: np.ndarray, window: Window, hud_guess: float) -> Kiosk | None:
    """Find the kiosk in a picture of the game's window.

    The grid is not part of the test, because a search can leave it with two tiles or none, and other inventory screens have the same grid.

    Args:
        engine: The loaded OCR models.
        pixels: The whole window: rows, columns, then blue, green and red.
        window: The window's size.
        hud_guess: The HUD scale from the game's settings, where 1.0 is 100%.

    Returns:
        The kiosk, or `None` when the title does not say so.
    """
    expected = base_scale(window) * hud_guess
    grid = find_grid(pixels, window)
    # The tiles say how big the game really draws. The saved HUD scale can be old.
    scale = grid.tile / TILE if grid else expected
    if not reads_title(engine, pixels, scale):
        return None
    return Kiosk(scale, grid, place_panel(window, scale))
