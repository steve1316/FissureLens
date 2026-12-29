"""Read the names on the kiosk's tiles by their position.

A name is one to three centered lines at the bottom of its tile, and the last line is always in the same place. Every line place is cut out and the
ones that are new are read in one batch. A line whose letters look the same as a line read before in that column is not read again. The tiles are
see-through and the scene behind them moves, so "the same" means the same letter shapes and not the same pixels.
"""

import itertools
from typing import NamedTuple

import numpy as np

from api.catalog.catalog import Item
from api.catalog.match import EXACT
from api.catalog.match import Matcher
from api.kiosk.places import MEASURED
from api.kiosk.places import TILE
from api.kiosk.places import Grid
from api.kiosk.places import find_brightest
from api.kiosk.places import is_free
from api.ocr.engine import READ_HEIGHT
from api.ocr.engine import Line
from api.ocr.engine import OcrEngine
from api.ocr.engine import resize

# How far the center of a name's last line is below its tile's top, and how far apart the lines are, in units.
LAST_LINE = 217 / MEASURED
LINE_STEP = 29 / MEASURED
# Height of one cut-out line. A little less than the step, so that the next line's letters stay out.
LINE_HEIGHT = 28 / MEASURED
# How much a line is cut taller at the top and at the bottom when its name is read again, in units.
MORE_HEIGHT = 2.4 / MEASURED
# How many lines a name can have.
LINES = 3
# Space left out at both sides of a tile, in units. The border would read as a letter.
SIDE_GAP = 3 / MEASURED
# Space kept at both sides of the letters, in units. A short word in a wide cut-out is not read.
SIDE_PADDING = 8 / MEASURED
# Letters are at least this bright, 0 to 255, and a line has at least this share of such pixels. Anything less is not read at all.
LETTER_BRIGHT = 150
LETTER_SHARE = 0.01
# Two cut-outs show the same line when at most this share of their letter pixels differ. Measured on saved pictures: the same line in the same
# column differs by under 0.01, and two different lines by 0.5 or more.
SAME_SHARE = 0.05
# How far a cut-out may be off, in pixels down and across. The rows are found to about a pixel after every scroll.
REACH_DOWN = 2
REACH_ACROSS = 1
# How many lines are remembered per column. A session rarely sees more than a few hundred.
KEPT_LINES = 400
# A line read while the list moves is only remembered when the models are at least this sure of it, 0 to 1. A bad read must not stick.
SURE = 0.95

NOTHING = Line("", 0.0)
# Every shift to try, the likeliest first.
SHIFTS = sorted(itertools.product(range(-REACH_DOWN, REACH_DOWN + 1), range(-REACH_ACROSS, REACH_ACROSS + 1)), key=lambda shift: abs(shift[0]) + abs(shift[1]))


class TileRead(NamedTuple):
    """What one tile's name says."""

    column: int
    # 0 is the first whole row.
    row: int
    # `None` means unsure.
    item: Item | None
    # No name could be read at all: the place is covered, dimmed or empty.
    blank: bool


class Known(NamedTuple):
    """A line that was read, and what its letters looked like."""

    # Which pixels of the cut-out were bright enough to be letters.
    letters: np.ndarray
    # How many those are.
    count: int
    # What the line said.
    line: Line


class Unread(NamedTuple):
    """A line that no memory knows, so the models have to read it."""

    # The lines of its tile, where the answer goes.
    lines: list[Line]
    # Which of those lines it is.
    line: int
    # The tile's column.
    column: int
    # Which pixels of the cut-out are letters.
    letters: np.ndarray
    # The picture for the models.
    picture: np.ndarray
    # The line's place again, a little taller, for a second look.
    tall: np.ndarray


class Scan(NamedTuple):
    """The names of some tiles, as far as they are known without the models."""

    # The row and column of each tile.
    places: list[tuple[int, int]]
    # The lines of each tile, in the same order. One that has to be read is empty until then.
    names: list[list[Line]]
    # The lines that have to be read.
    unread: list[Unread]
    # How many pixels one unit is.
    scale: float


def is_same(one: np.ndarray, two: np.ndarray, limit: float) -> bool:
    """Check whether two cut-outs show the same letters, allowing for a shift of a pixel or two.

    Args:
        one: Which pixels of a cut-out are letters.
        two: The same for another cut-out of the same size.
        limit: How many pixels may differ.

    Returns:
        Whether some small shift makes them alike.
    """
    middle = one[REACH_DOWN:-REACH_DOWN, REACH_ACROSS:-REACH_ACROSS]
    height, width = middle.shape
    for down, across in SHIFTS:
        other = two[REACH_DOWN + down : REACH_DOWN + down + height, REACH_ACROSS + across : REACH_ACROSS + across + width]
        if np.count_nonzero(middle != other) <= limit:
            return True
    return False


def is_filled(letters: np.ndarray) -> bool:
    """Check whether a cut-out holds text.

    Args:
        letters: Which pixels are letters.

    Returns:
        Whether there are enough of them.
    """
    return bool(np.count_nonzero(letters) >= LETTER_SHARE * letters.size)


def cut_line(crop: np.ndarray, letters: np.ndarray, padding: int) -> np.ndarray:
    """Cut a line close to its letters and make it as tall as the models want. A short word in a wide picture is not read.

    Args:
        crop: The line's place.
        letters: Which of its pixels are letters. There is at least one.
        padding: How many pixels to keep on both sides.

    Returns:
        The picture to read.
    """
    lit = np.flatnonzero(letters.any(axis=0))
    cut = np.ascontiguousarray(crop[:, max(0, lit[0] - padding) : lit[-1] + padding + 1])
    return resize(cut, max(1, int(cut.shape[1] * READ_HEIGHT / cut.shape[0])), READ_HEIGHT)


class LineMemory:
    """Remembers lines that were read, by the shape of their letters."""

    def __init__(self) -> None:
        """Start with nothing remembered."""
        # The lines read so far, the latest last. Only lines with the same key are compared, such as those of one column.
        self._seen: dict[int | str, list[Known]] = {}

    def add(self, key: int | str, letters: np.ndarray, line: Line) -> None:
        """Remember a line.

        Args:
            key: What kind of line it is.
            letters: Which pixels of its cut-out are letters.
            line: What the models said.
        """
        kept = self._seen.setdefault(key, [])
        kept.append(Known(letters, np.count_nonzero(letters), line))
        del kept[:-KEPT_LINES]

    def recall(self, key: int | str, letters: np.ndarray) -> Line | None:
        """Look for a line that was read before and whose letters look the same.

        Args:
            key: What kind of line it is.
            letters: Which pixels of the cut-out are letters.

        Returns:
            What that line said, or `None` when this one has to be read.
        """
        kept, count = self._seen.get(key, []), np.count_nonzero(letters)
        for index in range(len(kept) - 1, -1, -1):
            known = kept[index]
            limit = SAME_SHARE * max(known.count, count)
            if known.letters.shape == letters.shape and abs(known.count - count) <= limit and is_same(known.letters, letters, limit):
                # The latest stay the longest, and are found the fastest.
                kept.append(kept.pop(index))
                return known.line
        return None


class NameReader:
    """Reads tile names and remembers every line it has read."""

    def __init__(self, engine: OcrEngine, matcher: Matcher) -> None:
        """Start with nothing remembered.

        Args:
            engine: The loaded OCR models.
            matcher: Finds the item that a name means.
        """
        self._engine = engine
        self._matcher = matcher
        # The lines read so far, by column. A column's tiles share how their letters fall on the pixels, and other columns do not.
        self._memory = LineMemory()
        # How many lines the last call had to read, and how many it knew already.
        self.read_count = 0
        self.known_count = 0

    def read(self, pixels: np.ndarray, grid: Grid, moving: bool = False) -> list[TileRead]:
        """Read the names of all tiles.

        Args:
            pixels: The whole game window: rows, columns, then blue, green and red.
            grid: Where the tiles are in that picture.
            moving: Whether the list is moving, so that only lines that are surely right are remembered.

        Returns:
            One entry per tile, row by row.
        """
        return self.finish(self.scan(pixels, grid), moving)

    def scan(self, pixels: np.ndarray, grid: Grid) -> Scan:
        """Cut out the names of all tiles and look them up in the memory. This is quick, because no model runs.

        Args:
            pixels: The whole game window: rows, columns, then blue, green and red.
            grid: Where the tiles are in that picture.

        Returns:
            The lines that are known, and the ones that have to be read.
        """
        scale = grid.tile / TILE
        gap, padding = SIDE_GAP * scale, round(SIDE_PADDING * scale)
        # Every cut-out of a session has the same size, so that two of them can be laid over each other.
        height, width = round(LINE_HEIGHT * scale), round(grid.tile - 2 * gap)
        more = max(1, round(MORE_HEIGHT * scale))
        places = [(row, column) for row in range(grid.rows) for column in range(grid.columns)]
        names: list[list[Line]] = []
        unread: list[Unread] = []
        self.known_count = 0
        for row, column in places:
            left, top = round(grid.left + column * grid.step_x + gap), grid.top + row * grid.step_y
            lines = [NOTHING] * LINES
            names.append(lines)
            # A tooltip's own text would be read as a name, and cost more time than all the names.
            if not is_free(pixels, grid, row, column):
                continue
            for line in range(LINES):
                # The last line of a name comes last in `lines`, and it is the one whose place never changes.
                above = round(top + (LAST_LINE - (LINES - 1 - line) * LINE_STEP) * scale - height / 2)
                crop = pixels[above : above + height, left : left + width] if above >= 0 and left >= 0 else pixels[:0]
                if crop.shape[:2] != (height, width):
                    continue
                letters = find_brightest(crop) >= LETTER_BRIGHT
                if not is_filled(letters):
                    continue
                known = self._memory.recall(column, letters)
                if known is not None:
                    lines[line] = known
                    self.known_count += 1
                    continue
                tall = pixels[max(0, above - more) : above + height + more, left : left + width]
                unread.append(Unread(lines, line, column, letters, cut_line(crop, letters, padding), tall))
        self.read_count = len(unread)
        return Scan(places, names, unread, scale)

    def list_known(self, scan: Scan) -> list[TileRead]:
        """List the tiles of a scan before its other lines are read.

        Args:
            scan: The answer of `scan`.

        Returns:
            One entry per tile. A tile with a line that has to be read is blank.
        """
        # Every tile has its own list of lines, so the list itself says which tile it is.
        waiting = {id(line.lines) for line in scan.unread}
        return self._match(scan.places, [[NOTHING] * LINES if id(lines) in waiting else lines for lines in scan.names])

    def finish(self, scan: Scan, moving: bool = False) -> list[TileRead]:
        """Read the lines of a scan that the memory did not know.

        Args:
            scan: The answer of `scan`.
            moving: Whether the list is moving, so that only lines that are surely right are remembered.

        Returns:
            One entry per tile, row by row.
        """
        for new, said in zip(scan.unread, self._engine.read_lines([line.picture for line in scan.unread]) if scan.unread else [], strict=True):
            new.lines[new.line] = said
        reads = self._match(scan.places, scan.names)
        unsure = {id(lines) for lines, read in zip(scan.names, reads, strict=True) if not read.item and not read.blank}
        again = [new for new in scan.unread if id(new.lines) in unsure]
        if again and not moving:
            self._read_again(again, round(SIDE_PADDING * scan.scale))
            reads = self._match(scan.places, scan.names)
        for new in scan.unread:
            # A line of an unsure name waits for its second look, which only happens at rest.
            if not moving or (new.lines[new.line].score >= SURE and id(new.lines) not in unsure):
                self._memory.add(new.column, new.letters, new.lines[new.line])
        return reads

    def _read_again(self, again: list[Unread], padding: int) -> None:
        """Read the lines of unsure names from taller cut-outs. The models can lose a letter that touches the item's picture.

        A second reading only counts when it completes a name exactly, so this never lowers how sure a name has to be.

        Args:
            again: The lines. The ones that turn out better are replaced in their names.
            padding: How many pixels to keep on both sides of the letters.
        """
        names: dict[int, list[tuple[Unread, Line]]] = {}
        for new, said in zip(again, self._engine.read_lines([cut_line(new.tall, new.letters, padding) for new in again]), strict=True):
            names.setdefault(id(new.lines), []).append((new, said))
        for seconds in names.values():
            lines = seconds[0][0].lines
            choices = [[line] for line in lines]
            for new, said in seconds:
                choices[new.line].append(said)
            exact = {}
            for choice in itertools.product(*choices):
                match = self._matcher.match_lines(list(choice))
                if match.item and match.score == EXACT:
                    exact[match.item.name] = choice
            if len(exact) == 1:
                lines[:] = exact.popitem()[1]

    def _match(self, places: list[tuple[int, int]], names: list[list[Line]]) -> list[TileRead]:
        """Find the item that each tile's name means.

        Args:
            places: The row and column of each tile.
            names: The lines of each one.

        Returns:
            One entry per tile.
        """
        reads = []
        for (row, column), lines in zip(places, names, strict=True):
            blank = not lines[-1].text.strip()
            reads.append(TileRead(column, row, None if blank else self._matcher.match_lines(lines).item, blank))
        return reads
