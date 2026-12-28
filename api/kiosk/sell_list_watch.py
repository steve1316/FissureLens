"""Read the kiosk's sell list and keep its labels right while the player picks parts and scrolls.

This runs in a thread of its own, so that it never holds up the labels under the tiles. Each look copies only the panel. The letters are told from
the see-through panel by their brightness: a row's name is white, its ducats are gold, and the hint in an empty sell list is gold where names would
be.
"""

import logging
import re
import threading
import time
from collections.abc import Callable
from typing import NamedTuple

import numpy as np

from api.capture.grab import grab_screen
from api.capture.window import GameWindow
from api.capture.window import is_hidden
from api.catalog.catalog import Item
from api.catalog.match import Matcher
from api.kiosk.board import NO_SELL_LIST
from api.kiosk.board import Board
from api.kiosk.names import LETTER_BRIGHT
from api.kiosk.names import LETTER_SHARE
from api.kiosk.names import SIDE_PADDING
from api.kiosk.names import LineMemory
from api.kiosk.names import cut_line
from api.kiosk.names import is_filled
from api.kiosk.places import MEASURED
from api.kiosk.places import Kiosk
from api.kiosk.places import find_brightest
from api.kiosk.sell_list import SellList
from api.kiosk.sell_list import SellListRow
from api.kiosk.sell_list import hide_sum
from api.kiosk.sell_list import make_sell_list_part
from api.kiosk.session import Session
from api.ocr.engine import Line
from api.ocr.engine import OcrEngine
from api.prices.book import PriceBook

log = logging.getLogger("fissurelens")

# Where things are in the panel, in units from its left edge: the names, the ducats and the scrollbar.
NAMES = (20 / MEASURED, 510 / MEASURED)
DUCATS = (515 / MEASURED, 580 / MEASURED)
BAR = (601 / MEASURED, 604 / MEASURED)
# The game's total ends where the ducats do, and this is how far left a long one can begin. An icon stands before it.
TOTAL_LEFT = 420 / MEASURED
# That icon is wider than this, and every digit is narrower. The gaps do not tell them apart, because a 1 leaves a wide one too.
ICON_WIDTH = 22 / MEASURED
# In a small window the icon falls apart into pieces. Below this scale the number is found by where the icon begins, and this is how far away it is.
ICON_BROKEN_SCALE = 0.75
ICON_REACH = 32 / MEASURED
# How much is copied: from this far above the first row's center to this far below the total's, in units.
COPY_ABOVE = 25 / MEASURED
COPY_BELOW = 25 / MEASURED
# Height of a cut-out row, in units. The line that marks the row under the mouse stays out.
ROW_CUT = 34 / MEASURED
# The scrollbar's track: how far it begins above the first row's center and ends below the last one's, in units.
TRACK_ABOVE = 23 / MEASURED
TRACK_BELOW = 24 / MEASURED
# The scrollbar's handle is at least this bright. It is at an end of its track when it is this close to it, in units.
HANDLE_BRIGHT = 140
HANDLE_NEAR = 4 / MEASURED
# The numbers of a sell list at rest are this close to the middle of their rows, in units.
OFF_CENTER = 5 / MEASURED
# The darkest color of a name's letters is at least this bright. Measured: 210 for a plain row, 165 for one that the mouse lights up, and about
# 100 for the gold hint of an empty sell list.
WHITE = 135
# A cut-out shows something else when more than this share of its letter pixels differ.
CHANGED_SHARE = 0.15
# And another name when more than this share differs. Measured: a row that the mouse lights up changes by 0.11 to 0.21, and a sell list that moved by
# 2 pixels or more changes most names by 0.7 or more.
OTHER_SHARE = 0.4
# The same for a row's ducats, which only count while a tooltip hides the names. Two numbers can share most of their digits.
OTHER_DUCATS = 0.3
# When this many names are others at once, the sell list has moved, wherever the mouse is.
MOVED_ROWS = 2
# How often the panel is looked at while nothing happens, and while it changes or the mouse is on it.
CALM_S = 0.05
BUSY_S = 0.03
# How long a changed panel must stay the same before it is read. The game moves rows for about 0.28 s.
STILL_S = 0.03
# A row stays lit for a moment after the mouse left it, and a tooltip needs a moment to go.
FADE_S = 0.3
# A tooltip ends this far right of its tile, in units. It is measured with its gap to the tile.
TOOLTIP_REACH = 578 / MEASURED
# How many lines are read before the models are free for the tiles again, and for how long.
READ_AT_ONCE = 3
YIELD_S = 0.005
# How long to wait when the kiosk is out of sight.
LOST_S = 0.2

COPIES = re.compile(r"^\s*(\d{1,3})\s*[xX]\s+(.+)$")


class SellListLook(NamedTuple):
    """The letters of the panel at one moment."""

    # Which pixels are letters, for each place of a row: its name and its ducats.
    names: list[np.ndarray]
    ducats: list[np.ndarray]
    # The same for the game's total.
    total: np.ndarray
    # The end of the total's line, up to three digits. No tooltip reaches that far.
    tail: np.ndarray
    # Where the scrollbar's handle begins and ends, in pixels of the copy, or `None` without a scrollbar.
    handle: tuple[int, int] | None


def differs(one: np.ndarray, two: np.ndarray, share: float = CHANGED_SHARE) -> bool:
    """Check whether two cut-outs of the same place show different letters.

    Args:
        one: Which pixels of the first are letters.
        two: The same for the second.
        share: How many of the letter pixels may differ.

    Returns:
        Whether more of them do.
    """
    return bool(np.count_nonzero(one != two) > share * max(np.count_nonzero(one), np.count_nonzero(two), LETTER_SHARE * one.size))


class SellListReader:
    """Finds the panel's parts in a copy of it and reads them."""

    def __init__(self, engine: OcrEngine, engine_lock: threading.Lock, matcher: Matcher) -> None:
        """Start with nothing remembered.

        Args:
            engine: The loaded OCR models.
            engine_lock: Held around every use of the models.
            matcher: Finds the item that a name means.
        """
        self._engine = engine
        self._engine_lock = engine_lock
        self._matcher = matcher
        self._memory = LineMemory()
        # How many lines the last call had to read.
        self.read_count = 0

    def find_box(self, kiosk: Kiosk) -> tuple[int, int, int, int]:
        """Work out what has to be copied.

        Args:
            kiosk: Where the kiosk's parts are.

        Returns:
            Left, top, width and height in window pixels.
        """
        panel, scale = kiosk.panel, kiosk.scale
        left, top = round(panel.left), round(panel.first_y - COPY_ABOVE * scale)
        return left, top, round(panel.right) - left, round(panel.total_y + COPY_BELOW * scale) - top

    def look(self, pixels: np.ndarray, kiosk: Kiosk) -> SellListLook:
        """Find the letters in a copy of the panel.

        Args:
            pixels: The copy that `find_box` describes.
            kiosk: Where the kiosk's parts are.

        Returns:
            The letters.
        """
        panel, scale = kiosk.panel, kiosk.scale
        bright, white = find_brightest(pixels), np.minimum(np.minimum(pixels[:, :, 0], pixels[:, :, 1]), pixels[:, :, 2])
        names, ducats = [], []
        for row in range(panel.rows):
            place = self._find_row(kiosk, row)
            names.append(white[place, round(NAMES[0] * scale) : round(NAMES[1] * scale)] >= WHITE)
            ducats.append(bright[place, round(DUCATS[0] * scale) : round(DUCATS[1] * scale)] >= LETTER_BRIGHT)
        line = bright[self._find_total(kiosk)] >= LETTER_BRIGHT
        total, tail = line[:, round(TOTAL_LEFT * scale) : round(DUCATS[1] * scale)], line[:, round(DUCATS[0] * scale) : round(DUCATS[1] * scale)]
        # The number is what follows the icon.
        edges = np.flatnonzero(np.diff(np.concatenate(([False], total.any(axis=0), [False])).astype(np.int8)))
        wide = [int(end) for begin, end in zip(edges[::2], edges[1::2], strict=True) if end - begin > ICON_WIDTH * scale]
        begin = wide[-1] if wide else total.shape[1]
        if not wide and edges.size and scale < ICON_BROKEN_SCALE:
            begin = int(edges[0]) + round(ICON_REACH * scale)
        total = total.copy()
        total[:, :begin] = False
        top, bottom = self._find_track(kiosk)
        rail = (bright[top:bottom, round(BAR[0] * scale) : round(BAR[1] * scale)] >= HANDLE_BRIGHT).any(axis=1)
        handle = np.flatnonzero(rail)
        return SellListLook(names, ducats, total, tail, (top + int(handle[0]), top + int(handle[-1]) + 1) if handle.size > ROW_CUT * scale else None)

    def is_at_rest(self, look: SellListLook, kiosk: Kiosk, veiled: bool = False) -> bool:
        """Check whether the rows are in their places, by their numbers. While the sell list scrolls they are between them.

        Args:
            look: The letters.
            kiosk: Where the kiosk's parts are.
            veiled: Whether a tooltip can lie over the names, so that only the numbers count.

        Returns:
            Whether every number is in the middle of its row, and no row is missing between two others.
        """
        # The hint in an empty sell list has no white letters, so it is no row.
        filled = [is_filled(ducats) and (veiled or is_filled(name)) for name, ducats in zip(look.names, look.ducats, strict=True)]
        if filled != sorted(filled, reverse=True):
            return False
        for letters, there in zip(look.ducats, filled, strict=True):
            if there:
                lines = np.flatnonzero(letters.any(axis=1))
                # One pixel more, because every place is rounded. In a small window that is a good part of what is allowed.
                if abs((lines[0] + lines[-1] + 1) / 2 - letters.shape[0] / 2) > OFF_CENTER * kiosk.scale + 1:
                    return False
        return True

    def read_total(self, pixels: np.ndarray, look: SellListLook, kiosk: Kiosk) -> int | None:
        """Read the game's own total.

        Args:
            pixels: The copy.
            look: Its letters.
            kiosk: Where the kiosk's parts are.

        Returns:
            The number, or `None` when it cannot be seen.
        """
        crop = pixels[self._find_total(kiosk), round(TOTAL_LEFT * kiosk.scale) : round(DUCATS[1] * kiosk.scale)]
        # Two totals can differ by one digit, which the memory may take for the same. One line is quick to read.
        said = self._read([("total", crop, look.total)], kiosk.scale, fresh=True)
        return self._to_number(said[0]) if said else None

    def read_tail(self, pixels: np.ndarray, look: SellListLook, kiosk: Kiosk) -> str:
        """Read the end of the game's total, for when a tooltip lies over its beginning.

        Args:
            pixels: The copy.
            look: Its letters.
            kiosk: Where the kiosk's parts are.

        Returns:
            Its last digits, empty when they cannot be read.
        """
        crop = pixels[self._find_total(kiosk), round(DUCATS[0] * kiosk.scale) : round(DUCATS[1] * kiosk.scale)]
        said = self._read([("tail", crop, look.tail)], kiosk.scale, fresh=True)
        return re.sub(r"\D", "", said[0]) if said else ""

    def read_rows(self, pixels: np.ndarray, look: SellListLook, kiosk: Kiosk, is_same: Callable[[], bool] = lambda: True, first: int = 0) -> list[SellListRow] | None:
        """Read the rows in view.

        Args:
            pixels: The copy.
            look: Its letters.
            kiosk: Where the kiosk's parts are.
            is_same: Asked after every few lines whether the panel still shows the same rows.
            first: The row to begin with. The ones above it are known.

        Returns:
            One entry per row, top to bottom, or `None` when the rows changed in the meantime.
        """
        scale, lines = kiosk.scale, []
        for row in range(first, kiosk.panel.rows):
            if not is_filled(look.ducats[row]):
                break
            band = pixels[self._find_row(kiosk, row)]
            lines.append(("name", band[:, round(NAMES[0] * scale) : round(NAMES[1] * scale)], look.names[row]))
            lines.append(("ducats", band[:, round(DUCATS[0] * scale) : round(DUCATS[1] * scale)], look.ducats[row]))
        said = self._read(lines, scale, is_same)
        if said is None:
            return None
        rows = [self._to_row(name, number) for name, number in zip(said[::2], said[1::2], strict=True)]
        # Another number of copies barely changes a long line, so the memory can take `3 X` for `2 X`. The game's own number tells.
        doubtful = [row for row, (_, agrees) in enumerate(rows) if not agrees]
        if doubtful:
            again = self._read([line for row in doubtful for line in lines[2 * row : 2 * row + 2]], scale, is_same, fresh=True)
            if again is None:
                return None
            for row, name, number in zip(doubtful, again[::2], again[1::2], strict=True):
                rows[row] = self._to_row(name, number)
        # A name that was read wrong would show the price of another part.
        return [row if agrees else row._replace(item=None) for row, agrees in rows]

    def _to_row(self, name: str, number: str) -> tuple[SellListRow, bool]:
        """Make a row of what its two parts say.

        Args:
            name: Such as `2 X Sevagoth Prime Chassis Blueprint`.
            number: Its ducats, for all copies.

        Returns:
            The row, and whether its part is worth that many ducats. A row without a known part has nothing to disagree with.
        """
        copies = COPIES.match(name)
        count, title = (int(copies[1]), copies[2]) if copies else (1, name)
        item, ducats = self._matcher.match_lines([Line(title, 1.0)]).item if title.strip() else None, self._to_number(number)
        return SellListRow(count, item, ducats), not item or not item.ducats or ducats == item.ducats * count

    def find_ends(self, look: SellListLook, kiosk: Kiosk) -> tuple[bool, bool]:
        """Work out from the scrollbar whether the sell list's first and last rows are in view.

        Args:
            look: The letters.
            kiosk: Where the kiosk's parts are.

        Returns:
            Whether the first one is, and whether the last one is. Without a scrollbar both are.
        """
        if look.handle is None:
            return True, True
        top, bottom = self._find_track(kiosk)
        near = HANDLE_NEAR * kiosk.scale
        return look.handle[0] - top <= near, bottom - look.handle[1] <= near

    def _find_row(self, kiosk: Kiosk, row: int) -> slice:
        """Work out which lines of the copy hold a row.

        Args:
            kiosk: Where the kiosk's parts are.
            row: The row's place in view.

        Returns:
            The lines.
        """
        height = round(ROW_CUT * kiosk.scale)
        start = round(kiosk.panel.first_y + row * kiosk.panel.row - self.find_box(kiosk)[1] - height / 2)
        return slice(start, start + height)

    def _find_total(self, kiosk: Kiosk) -> slice:
        """Work out which lines of the copy hold the game's total.

        Args:
            kiosk: Where the kiosk's parts are.

        Returns:
            The lines.
        """
        middle, half = kiosk.panel.total_y - self.find_box(kiosk)[1], ROW_CUT * kiosk.scale / 2
        return slice(round(middle - half), round(middle + half))

    def _find_track(self, kiosk: Kiosk) -> tuple[int, int]:
        """Work out where the scrollbar's track is in the copy.

        Args:
            kiosk: Where the kiosk's parts are.

        Returns:
            Its first line, and the one after its last.
        """
        panel, above = kiosk.panel, self.find_box(kiosk)[1]
        return round(panel.first_y - TRACK_ABOVE * kiosk.scale - above), round(panel.first_y + (panel.rows - 1) * panel.row + TRACK_BELOW * kiosk.scale - above)

    def _read(self, lines: list[tuple[str, np.ndarray, np.ndarray]], scale: float, is_same: Callable[[], bool] = lambda: True, fresh: bool = False) -> list[str] | None:
        """Read some cut-outs, from memory where the same letters were read before.

        Args:
            lines: What kind each one is, its pixels and which of them are letters. Only cut-outs of one kind are compared.
            scale: Pixels per unit.
            is_same: Asked after every few lines whether going on makes sense.
            fresh: Whether to read every line, whatever the memory says.

        Returns:
            What each one says, empty when it holds nothing. `None` when `is_same` said no.
        """
        said, new, pictures = [""] * len(lines), [], []
        padding = round(SIDE_PADDING * scale)
        for index, (kind, crop, letters) in enumerate(lines):
            if not letters.any():
                continue
            known = None if fresh else self._memory.recall(kind, letters)
            if known:
                said[index] = known.text
                continue
            pictures.append(cut_line(crop, letters, padding))
            new.append(index)
        self.read_count = len(new)
        if new:
            for start in range(0, len(new), READ_AT_ONCE):
                if start:
                    # The tiles wait for the same models, and they go first.
                    time.sleep(YIELD_S)
                with self._engine_lock:
                    answers = self._engine.read_lines(pictures[start : start + READ_AT_ONCE])
                for index, line in zip(new[start : start + READ_AT_ONCE], answers, strict=True):
                    said[index] = line.text
                    self._memory.add(lines[index][0], lines[index][2], line)
                if not is_same():
                    return None
        return said

    def _to_number(self, text: str) -> int | None:
        """Turn what a number says into a number.

        Args:
            text: Such as `2,495`.

        Returns:
            The number, or `None` when it is not one.
        """
        digits = re.sub(r"[\s.,]", "", text)
        return int(digits) if digits.isascii() and digits.isdigit() else None


class SellListWatch:
    """Looks at the sell list for as long as one session lasts."""

    def __init__(self, reader: SellListReader, board: Board, book: PriceBook) -> None:
        """Set up one session's watch.

        Args:
            reader: Reads the panel.
            board: Shows the labels.
            book: The saved prices.
        """
        self._reader = reader
        self._board = board
        self._book = book
        self._sell_list = SellList()
        # The letters that the labels on screen were made from, or `None` when there are none.
        self._read_look: SellListLook | None = None
        # The rows that those labels belong to, and the labels themselves.
        self._rows: list[SellListRow] = []
        self._part: dict = NO_SELL_LIST
        # From how many platinum on a part is marked in them.
        self._limits: dict[int, int] = {}
        # The game's total that goes with them.
        self._total = 0
        # Whether the last read made no sense, so that our log says it once.
        self._is_puzzled = False
        # When the mouse was last on each row, and last on a tile whose tooltip reaches the panel.
        self._touched: dict[int, float] = {}
        self._veiled_at = 0.0
        # The row under the mouse at the last look, or `None`.
        self._on_row: int | None = None

    def run(
        self,
        session: Session,
        get_place: Callable[[], tuple[GameWindow, Kiosk] | None],
        get_limits: Callable[[], dict[int, int]],
        get_pointer: Callable[[], tuple[int, int] | None],
    ) -> None:
        """Watch the sell list until the session ends.

        Args:
            session: The session to follow.
            get_place: Gives the game's window and the kiosk's parts, or `None` while the kiosk is not in sight.
            get_limits: Gives from how many platinum on a part is marked, by its ducats.
            get_pointer: Gives where the mouse is, in screen pixels, or `None` when Windows does not say.
        """
        number = session.number
        # The letters at the last look, and since when they are the same.
        last: SellListLook | None = None
        still_since = 0.0
        while session.is_open and session.number == number:
            started = time.monotonic()
            wait = LOST_S
            try:
                place = get_place()
                if place is None or self._is_covered(*place):
                    self._drop()
                    last = None
                else:
                    game, kiosk = place
                    left, top, width, height = self._reader.find_box(kiosk)
                    pixels = grab_screen(game.left + left, game.top + top, width, height)
                    look = self._reader.look(pixels, kiosk)
                    on_panel, veiled = self._follow_mouse(game, kiosk, get_pointer(), started)
                    if last is None or self._compare(look, last, veiled, started)[1]:
                        still_since = started
                    last = look
                    moved, changed = self._compare(look, self._read_look, veiled, started) if self._read_look else (False, True)
                    if moved:
                        # A label beside the wrong row is worse than none.
                        self._drop()
                    # Another number in the settings marks other rows. Under a tooltip that waits, because the names cannot be read.
                    changed = changed or (get_limits() != self._limits and not veiled)
                    if not changed:
                        # Whatever was taken back for a moment is right again.
                        self._board.show_sell_list(self._part)
                    if changed and started - still_since >= STILL_S and self._reader.is_at_rest(look, kiosk, veiled):
                        self._read(pixels, look, game, kiosk, get_limits(), veiled)
                    wait = BUSY_S if changed or on_panel else CALM_S
            except Exception:
                log.exception("The look at the sell list broke")
                self._drop()
                wait = LOST_S
            time.sleep(max(0.005, wait - (time.monotonic() - started)))

    def _read(self, pixels: np.ndarray, look: SellListLook, game: GameWindow, kiosk: Kiosk, limits: dict[int, int], veiled: bool) -> None:
        """Read a sell list at rest and show its labels.

        Args:
            pixels: The copy of the panel.
            look: Its letters.
            game: The game's window.
            kiosk: Where the kiosk's parts are.
            limits: From how many platinum on a part is marked, by its ducats.
            veiled: Whether a tooltip can lie over the names.
        """
        started = time.monotonic()
        # With labels up and a tooltip over the names, only rows that came at the end are new. The others have not moved, or the labels would be gone.
        known = len(self._rows) if veiled and self._read_look else 0
        total = self._reader.read_total(pixels, look, kiosk)
        rows = self._reader.read_rows(pixels, look, kiosk, lambda: self._is_same(look, game, kiosk, veiled), known)
        if rows is None:
            self._drop()
            return
        if known:
            tail = self._reader.read_tail(pixels, look, kiosk)
            total = self._total + sum(row.ducats or 0 for row in rows)
            if not rows or any(row.item is None for row in rows) or not tail or not str(total).endswith(tail):
                # The change cannot be read before the mouse moves on. The labels beside the rows are right, but the sum is not.
                self._board.show_sell_list(hide_sum(self._part))
                return
            rows = [*self._rows, *rows]
        elif total is None or (total == 0) != (not rows):
            # Something dims or covers the panel, or one of the two was read wrong. An empty sell list says 0 and has no rows.
            if not self._is_puzzled:
                log.info("Sell list: total %s does not go with %d rows in view", total, len(rows))
            self._is_puzzled = True
            self._drop()
            return
        elif veiled and any(row.item is None for row in rows):
            # The tooltip hides some names. The rows may have moved, so there are none from before to go by.
            return
        self._is_puzzled = False
        at_top, at_bottom = self._reader.find_ends(look, kiosk) if total else (True, True)
        view = self._sell_list.update(rows, total, at_top, at_bottom, self._book, limits)
        part = make_sell_list_part(view, kiosk.panel, game.width, kiosk.scale, self._book, limits)
        if self._board.show_sell_list(part):
            if known and self._read_look:
                # The names under the tooltip are the ones from before, and so are their letters.
                look = look._replace(names=[*self._read_look.names[:known], *look.names[known:]])
            is_news = part != self._part or self._read_look is None
            self._read_look, self._rows, self._part, self._total, self._limits = look, view.rows, part, total, limits
            if not is_news:
                return
            log.info(
                "Sell list: %d rows in view, %d unsure, whole sell list known: %s, read in %d ms with %d new lines",
                len(rows),
                sum(row.item is None for row in view.rows),
                view.trusted,
                round((time.monotonic() - started) * 1000),
                self._reader.read_count,
            )

    def _is_same(self, look: SellListLook, game: GameWindow, kiosk: Kiosk, veiled: bool) -> bool:
        """Look again while the names are read.

        Args:
            look: The letters that are being read.
            game: The game's window.
            kiosk: Where the kiosk's parts are.
            veiled: Whether a tooltip can lie over the names, so that only the numbers count.

        Returns:
            Whether every row is still in its place.
        """
        left, top, width, height = self._reader.find_box(kiosk)
        now = self._reader.look(grab_screen(game.left + left, game.top + top, width, height), kiosk)
        return not self._compare(now, look, veiled, time.monotonic())[0]

    def _drop(self) -> None:
        """Take the labels away. What is known about the sell list stays."""
        self._read_look = None
        self._board.hide_sell_list()

    def _is_covered(self, game: GameWindow, kiosk: Kiosk) -> bool:
        """Check whether another program's window lies over the panel. Then nothing is copied, because it is none of our business.

        Args:
            game: The game's window.
            kiosk: Where the kiosk's parts are.

        Returns:
            Whether something covers one of the checked points.
        """
        left, top, width, height = self._reader.find_box(kiosk)
        # The corners count too. A tall notification reaches the panel's last line from below.
        return is_hidden(game, [(left + (width - 1) * x // 4, top + (height - 1) * y // 8) for x in range(5) for y in range(9)])

    def _follow_mouse(self, game: GameWindow, kiosk: Kiosk, pointer: tuple[int, int] | None, now: float) -> tuple[bool, bool]:
        """Take note of where the mouse is, because it lights up rows and opens tooltips over the names.

        Args:
            game: The game's window.
            kiosk: Where the kiosk's parts are.
            pointer: Where the mouse is, in screen pixels, or `None`.
            now: The time.

        Returns:
            Whether the mouse is on the panel, and whether a tooltip can lie over it.
        """
        on_panel = False
        last_row, self._on_row = self._on_row, None
        if pointer:
            x, y = pointer[0] - game.left, pointer[1] - game.top
            panel, grid = kiosk.panel, kiosk.grid
            on_panel = panel.left <= x < panel.right and 0 <= y < game.height
            if on_panel:
                # The pointer is about a row tall, so it covers a part of the next one as well.
                row = round((y - panel.first_y) / panel.row)
                # A quick mouse skips rows between two looks, and those light up as well.
                before = row if last_row is None else last_row
                self._touched.update(dict.fromkeys(range(min(row, before), max(row, before) + 2), now))
                self._on_row = row
            elif grid and grid.left <= x < panel.left:
                right = grid.left + int((x - grid.left) // grid.step_x) * grid.step_x + grid.tile
                if right + TOOLTIP_REACH * kiosk.scale > panel.left + NAMES[0] * kiosk.scale:
                    self._veiled_at = now
        return on_panel, now - self._veiled_at < FADE_S

    def _compare(self, look: SellListLook, before: SellListLook, veiled: bool, now: float) -> tuple[bool, bool]:
        """Compare two looks at the panel.

        Args:
            look: The new one.
            before: The older one.
            veiled: Whether a tooltip can lie over the names, so that only the numbers count.
            now: The time.

        Returns:
            Whether a row that was there is another one now or gone, and whether anything changed at all.
        """
        totals = (look.tail, before.tail) if veiled else (look.total, before.total)
        moved, changed = False, differs(*totals) or (look.handle is None) != (before.handle is None)
        others = 0
        for row, (name, ducats, old_name, old_ducats) in enumerate(zip(look.names, look.ducats, before.names, before.ducats, strict=True)):
            # Without the names the numbers have to do. The mouse is on a tile then, so it lights up no row.
            other = is_filled(old_ducats) and (differs(ducats, old_ducats, OTHER_DUCATS) if veiled else differs(name, old_name, OTHER_SHARE))
            others += other
            if now - self._touched.get(row, 0.0) < FADE_S:
                continue
            changed = changed or differs(ducats, old_ducats) or (not veiled and differs(name, old_name))
            moved = moved or other
        if others >= MOVED_ROWS:
            moved = changed = True
        return moved, changed

    def find_item(self, row: int) -> tuple[bool, Item | None]:
        """Tell what a row in view holds. The thread of the tiles asks, because a row opens a tooltip over them.

        Args:
            row: The row's place in view.

        Returns:
            Whether there can be such a row, and its part when that is known.
        """
        rows, is_read = self._rows, self._read_look is not None
        if is_read:
            return 0 <= row < len(rows), rows[row].item if 0 <= row < len(rows) else None
        return True, None
