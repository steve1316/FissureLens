"""Run one Ducat Kiosk session: watch the game, hide our chips when something moves, and put them back when it is read again.

One thread runs `Runner.run` from the moment a session opens until it closes. At rest it takes one cheap look many times a second. A big change
hides the chips at once and waits until the screen is still. A small one, such as the mouse over a tile, only reads again. Everything here uses
memory and the screen only. It never touches the disk, the database or the network, and it never sends anything to the game.
"""

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import NamedTuple

import numpy as np

from api.capture.grab import grab_screen
from api.capture.window import GameWindow
from api.capture.window import is_hidden
from api.catalog.catalog import Item
from api.catalog.match import Matcher
from api.kiosk.board import Board
from api.kiosk.events import make_kiosk_event
from api.kiosk.hover import Hover
from api.kiosk.hover import Tooltip
from api.kiosk.hover import find_tooltip
from api.kiosk.names import NameReader
from api.kiosk.names import TileRead
from api.kiosk.places import Grid
from api.kiosk.places import Kiosk
from api.kiosk.places import find_grid
from api.kiosk.places import find_kiosk
from api.kiosk.places import is_free
from api.kiosk.places import reads_title
from api.kiosk.places import refit_rows
from api.kiosk.places import title_corner
from api.kiosk.sell_list_watch import SellListReader
from api.kiosk.sell_list_watch import SellListWatch
from api.kiosk.session import Session
from api.kiosk.watch import TOOLTIP_CELLS
from api.kiosk.watch import Watcher
from api.layout.fit import Window
from api.layout.fit import base_scale
from api.ocr.engine import OcrEngine
from api.prices.book import PriceBook

# How long one look at a still kiosk may take with its pause, which makes 20 looks a second.
LOOK_S = 0.05
# How often the screen is copied while it moves or fades.
MOVING_S = 0.025
# The same while the mouse moves over the tiles, and for this long after it stops. A tooltip has to take our chips out of its way at once.
HOVER_S = 0.025
HOVER_FOR_S = 1.0
# While the mouse moves, a small change waits this long for its read. A tooltip that fades in would otherwise be read over and over, and each
# read keeps the quick look at its border waiting.
HOVER_SETTLE_S = 0.15
# With every name in view known, such a read finds nothing new, and the mouse may be on its way to the next tile. It waits until the mouse has
# been on one tile for this long.
REST_S = 0.4
# The place of a tooltip is kept free for this long after the mouse enters a tile. By then the tooltip can be seen, or there is none.
EXPECT_S = 0.4
# And for up to this long after the tooltip was last seen or expected there, because it fades out. A border that is back ends it sooner.
LEAVE_S = 0.15
# The screen is still when a band of it is the same as this long ago. Comparing with the copy just before would call a slow fade still.
STILL_SPAN_S = 0.1
# With the tiles known this is enough, because every read is checked against the screen once more before its chips are drawn.
STILL_SHORT_S = 0.05
# Two copies further apart than this do not tell whether the list moves right now. It may have stopped in between, during a read.
MOVING_SPAN_S = 0.08
# A band is the same when its parts differ by less than this on average, 0 to 255.
STILL_DIFF = 0.8
# How many parts the band is cut into. A small thing that moves must not drown in a long band.
STILL_PARTS = 8
# After this long without stillness the screen is read anyway.
STILL_LIMIT_S = 3.0
# With the tiles known, the band is compared column by column instead. The mouse's tile and the tiles under its tooltip do not count, because a
# tooltip fades in there after every scroll. This many of the other columns may differ, such as from a spark in the background.
SPARE_COLUMNS = 1
# The band that says whether the screen is still: across the grid's side of the window, around its middle.
STILL_LEFT = 0.05
STILL_RIGHT = 0.68
STILL_HEIGHT = 0.04
# The game's own messages pop up over a tile for about 5 seconds. A tile that loses its name keeps its chip for this long.
MESSAGE_S = 8.0
# And its name is looked for again this often.
MESSAGE_LOOK_S = 1.0
# This many other tiles must still say what they said before. Then the list is the same, and so is the tile below the message.
MESSAGE_PROOF = 2
# How often a kiosk that cannot be seen is looked for: quickly at first, because it may only be fading in, then rarely.
LOST_FAST_S = 0.1
LOST_SLOW_S = 0.5
LOST_FAST_FOR_S = 3.0
# After its tiles were read, it is most likely behind the dialog for the number of copies, so the quick looks go on for longer.
DIALOG_S = 60.0
# When it is back, this share of the tiles must still say what they said. The others wait for the next read.
BACK_TILES = 0.5
# The game's window is looked up again after this many looks.
GAME_EVERY = 10
# How many points across and down are checked for another program's window on top of the game.
COVER_GRID = (8, 6)
# The part of a tile that holds the item's picture, as shares of the tile's side, and how coarsely it is compared.
ART_BOX = (0.1, 0.1, 0.9, 0.55)
ART_STEP = 4
# A tile's picture is the same when it differs by less than this on average, 0 to 255.
ART_SAME = 3.0

log = logging.getLogger("fissurelens")


class Kept(NamedTuple):
    """What the kiosk showed before a dialog dimmed it, or something else took it out of sight."""

    kiosk: Kiosk
    # The part on every tile that was read, by row and column.
    items: dict[tuple[int, int], Item]


def grab_title(game: GameWindow, scale: float) -> np.ndarray:
    """Copy the corner of the game's window that holds the title.

    Args:
        game: The game's window.
        scale: Pixels per unit.

    Returns:
        The corner: rows, columns, then blue, green and red.
    """
    width, height = title_corner(scale)
    return grab_screen(game.left, game.top, min(width, game.width), min(height, game.height))


class Runner:
    """Watches and reads the kiosk for as long as one session lasts."""

    def __init__(self, engine: OcrEngine, engine_lock: threading.Lock, matcher: Matcher, book: PriceBook, send: Callable[[dict], None], seen: Callable[[bool], None]) -> None:
        """Set up one session's reader.

        Args:
            engine: The loaded OCR models. The reward reader uses the same ones.
            engine_lock: Held around every use of the models, because two threads share them.
            matcher: Finds the item that a name means.
            book: The saved prices.
            send: Delivers an event to the overlay. It must drop events of a session that has ended.
            seen: Tells the session whether the kiosk could just be seen on screen.
        """
        self._engine = engine
        self._engine_lock = engine_lock
        self._names = NameReader(engine, matcher)
        self._book = book
        self._board = Board(send)
        self._send = self._board.send_tiles
        self._sell_list = SellListWatch(SellListReader(engine, engine_lock, matcher), self._board, book)
        # The game's window and the kiosk's parts for the sell list's thread, or `None` while the kiosk is not in sight.
        self._place: tuple[GameWindow, Kiosk] | None = None
        self._seen = seen
        # Set when the tiles may have changed and everything has to be read again.
        self._again = threading.Event()
        # Set when the next read has to send its chips even if they are the ones on screen. The hotkey empties the overlay before it asks.
        self._resend = False
        # Whether the last look had the game in plain view and still did not find the kiosk's title. The service tells the player when that goes on.
        self.is_puzzled = False
        self._number = 0
        self._kiosk: Kiosk | None = None
        self._watcher: Watcher | None = None
        self._hover: Hover | None = None
        # The tiles that the tooltip covers right now, by row and column. Their chips are not drawn.
        self._covered: frozenset[tuple[int, int]] = frozenset()
        # When each of them was last in the tooltip's way.
        self._covered_at: dict[tuple[int, int], float] = {}
        # What under the mouse opens a tooltip, a tile or a row of the sell list, and since when.
        self._on: tuple[str, int, int] | None = None
        self._on_since = 0.0
        # The tiles as the overlay was last told, or `None` when it shows no chips.
        self._sent: list[TileRead] | None = None
        # From how many platinum on a part was marked in what was sent last.
        self._sent_limits: dict[int, int] = {}
        # What the chips on screen say, or `None` when there are none.
        self._shown: list[TileRead] | None = None
        # The item and the picture of every tile whose name was read, by row and column. A name under the mouse cannot be read, but its picture can.
        self._arts: dict[tuple[int, int], tuple[Item, np.ndarray]] = {}
        # What to put back when the kiosk returns, and whether it has just returned.
        self._kept: Kept | None = None
        self._is_back = False
        # Since when a tile's name is hidden by something that is not the tooltip, by row and column.
        self._hidden_since: dict[tuple[int, int], float] = {}
        # The last copies of the stillness band with their times.
        self._bands: deque[tuple[float, np.ndarray]] = deque()
        self._asked_at = 0.0
        # How long the last wait for a still screen took, for our log.
        self._settled_ms = 0
        # Where the mouse is, in screen pixels, or `None` when Windows does not say.
        self._pointer: tuple[int, int] | None = None

    def read_again(self) -> None:
        """Ask for a fresh read, because the game filled its grid or the player pressed the hotkey."""
        self._resend = True
        self._again.set()

    def run(
        self,
        session: Session,
        get_game: Callable[[], GameWindow | None],
        get_hud: Callable[[], float],
        get_limits: Callable[[], dict[int, int]],
        get_pointer: Callable[[], tuple[int, int] | None],
    ) -> None:
        """Watch the kiosk until the session ends.

        Args:
            session: The session to follow. The loop ends when it closes or another one begins.
            get_game: Finds the game's window, or `None` when it is closed or minimized.
            get_hud: Gives the HUD scale from the game's settings, where 1.0 is 100%.
            get_limits: Gives from how many platinum on a part is marked, by its ducats.
            get_pointer: Gives where the mouse is, in screen pixels, or `None` when Windows does not say.
        """
        self._number = number = session.number
        threading.Thread(target=self._sell_list.run, args=(session, lambda: self._place, get_limits, get_pointer), name="kiosk sell list", daemon=True).start()
        # Where the mouse was at the last look, when it last moved, and when the names were last looked at.
        pointer: tuple[int, int] | None = None
        # The column of the tile that the mouse was on at the last look, or `None`.
        on_column: int | None = None
        moved_at, looked_at = 0.0, 0.0
        # When a small change was seen that has not been read yet, or 0 for none.
        changed_at = 0.0
        # When a small change was last read.
        read_at = 0.0
        game: GameWindow | None = None
        # Whether the screen is moving or fading, so that it has to be still before it is read.
        settling, settling_since, looks, lost_since = True, time.monotonic(), 0, 0.0
        self._asked_at = time.monotonic()
        while session.is_open and session.number == number:
            started = time.monotonic()
            try:
                if self._again.is_set():
                    self._again.clear()
                    self._asked_at, settling, settling_since = started, True, started
                if looks % GAME_EVERY == 0 or game is None:
                    found = get_game()
                    if found != game:
                        # The window moved, changed its size or is gone. Everything has to be found again.
                        self._forget(hide=game is not None)
                        game, settling, settling_since = found, True, started
                looks += 1
                if game is None:
                    # A game that crashed sends no closing line, so the pause has to end the session.
                    self._seen(False)
                    self.is_puzzled = False
                    time.sleep(LOST_SLOW_S)
                    continue
                if session.is_paused:
                    lost_since = lost_since or started
                    time.sleep(LOST_FAST_S if started - lost_since < (DIALOG_S if self._kept else LOST_FAST_FOR_S) else LOST_SLOW_S)
                    covered = self._is_covered(game)
                    self.is_puzzled = not covered and not self._title_shows(game, get_hud())
                    if covered or self.is_puzzled:
                        continue
                    self._seen(True)
                    self._is_back = self._kept is not None
                    lost_since, settling, settling_since = 0.0, True, time.monotonic()
                    continue
                lost_since = 0.0
                if self._is_covered(game):
                    self._lose("another window covers the game")
                    continue
                self._pointer = here = get_pointer()
                if settling and self._is_back and self._put_back(game, get_limits()):
                    # The next read checks the tiles once more and adds those that were not clear yet.
                    settling, changed_at = False, started
                    continue
                if settling:
                    still, moving = self._look_still(game)
                    if not still and started - settling_since < STILL_LIMIT_S:
                        if moving and self._kiosk and self._kiosk.grid:
                            self._read_ahead(game, self._kiosk.grid)
                        else:
                            time.sleep(MOVING_S)
                        continue
                    self._settled_ms = round((time.monotonic() - self._asked_at) * 1000)
                    self._is_back = False
                    settling = not self._read(game, get_hud(), get_limits())
                    continue
                if self._watcher is None:
                    # No tile is in view, for example after a search without results. Only a fresh read can find new ones.
                    time.sleep(LOST_SLOW_S)
                    self._read(game, get_hud(), get_limits())
                    continue
                if self._sent and get_limits() != self._sent_limits:
                    # The player picked another number in the settings.
                    self._show(game, get_limits())
                if here != pointer:
                    pointer, moved_at = here, started
                # The watcher's picture may be from before the mouse came here, so the tile it just left counts as well.
                tooltip = self._find_tooltip(game, self._watcher.grid)
                for column in (on_column, tooltip.touched[0] if tooltip and tooltip.touched else None):
                    if column is not None:
                        self._watcher.excuse(column)
                on_column = tooltip.touched[0] if tooltip and tooltip.touched else None
                # After a scroll another tile lies under a mouse that rests, and its tooltip opens too.
                hovering = started - max(moved_at, self._on_since) < HOVER_FOR_S
                if hovering and self._hover:
                    # A mouse that rests changes nothing, so only one that moves is worth a look.
                    # On a new tile the place of its tooltip is known already, so the chips there go before the screen is copied.
                    entered = tooltip is not None and tooltip.source != self._on
                    covered = self._shade(game, frozenset() if entered else self._hover.look(grab_screen, game, tooltip))
                    if covered != self._covered:
                        uncovered = bool(self._covered - covered) and self._has_gap(covered)
                        self._covered = covered
                        self._show(game, get_limits())
                        log.info("Kiosk %d: the tooltip covers %d tiles", number, len(covered))
                        if uncovered:
                            # The last read found one of those tiles covered and its name was never read, so only a new one brings its chip.
                            changed_at = changed_at or started
                    if entered:
                        continue
                if hovering and started - looked_at < LOOK_S:
                    time.sleep(max(0.0, HOVER_S - (time.monotonic() - started)))
                    continue
                looked_at = started
                look = self._watcher.look(grab_screen, game)
                if look.wide:
                    # The list moved, was sorted or is covered. Nothing under it can be trusted, so the chips go first.
                    changed_at = 0.0
                    self._hide()
                    settling, settling_since = True, time.monotonic()
                    self._asked_at = settling_since
                    continue
                # A tile under a message is looked at again until its name is back or its time is up.
                waiting = any(started - since < MESSAGE_S + MESSAGE_LOOK_S for since in self._hidden_since.values())
                if (look.changed or (waiting and started - read_at >= MESSAGE_LOOK_S)) and not changed_at:
                    changed_at = started
                # A scroll begins as a small change too. The next look tells, and a read before it would keep old chips on a list that moves.
                if hovering:
                    rested = started - self._on_since >= (HOVER_SETTLE_S if self._has_gap(self._covered) else REST_S)
                    due = rested and started - changed_at >= HOVER_SETTLE_S
                else:
                    due = started - changed_at >= MOVING_S
                if changed_at and due:
                    self._asked_at, changed_at, self._settled_ms, read_at = changed_at, 0.0, 0, started
                    if not self._read(game, get_hud(), get_limits()):
                        settling, settling_since = True, time.monotonic()
                        continue
                time.sleep(max(0.0, (HOVER_S if hovering else LOOK_S) - (time.monotonic() - started)))
            except Exception:
                log.exception("Kiosk %d: the watch tripped", number)
                time.sleep(LOST_SLOW_S)

    def _forget(self, hide: bool) -> None:
        """Drop everything that was found, because the game's window changed.

        Args:
            hide: Whether chips may be on screen that have to go.
        """
        self._place, self._kept, self._is_back = None, None, False
        if hide:
            self._send({"type": "kiosk_hidden", "session": self._number, "part": "all"})
        self._kiosk, self._watcher = None, None
        self._drop_tiles()

    def _hide(self) -> None:
        """Take the grid's chips away at once, and forget which tile is where."""
        self._keep()
        if self._shown:
            self._send({"type": "kiosk_hidden", "session": self._number, "part": "grid"})
            log.info("Kiosk %d: chips hidden", self._number)
        self._drop_tiles()

    def _lose(self, why: str) -> None:
        """Say that the kiosk cannot be seen. The session pauses, and the service takes everything of ours away.

        Args:
            why: The reason, for our log. It never names the other window.
        """
        log.info("Kiosk %d: out of sight, %s", self._number, why)
        self._keep()
        self._place, self._is_back = None, False
        self._board.clear()
        self._drop_tiles()
        self._seen(False)

    def _drop_tiles(self) -> None:
        """Forget which tile is where, and everything that was seen on them. Only `_keep` can save some of it, so that comes first."""
        self._shown, self._sent, self._hover = None, None, None
        self._uncover()
        self._arts.clear()
        self._hidden_since.clear()
        self._bands.clear()

    def _keep(self) -> None:
        """Remember what the tiles say before it is forgotten. What was remembered before stays when no tile is known now."""
        if self._kiosk and self._kiosk.grid and self._arts:
            self._kept = Kept(self._kiosk, {place: item for place, (item, _) in self._arts.items()})

    def _put_back(self, game: GameWindow, limits: dict[int, int]) -> bool:
        """Show the chips from before again, if the tiles still say the same. No model runs, so this works while the screen is still getting brighter.

        Args:
            game: The game's window.
            limits: From how many platinum on a part is marked, by its ducats.

        Returns:
            Whether they are back.
        """
        kept = self._kept
        if not kept or not kept.kiosk.grid:
            return False
        grid = kept.kiosk.grid
        self._kiosk = kept.kiosk
        pixels = self._copy(game)
        # A tile only counts when its letters are the ones that were read before in this very place.
        tiles = [
            tile if tile.item and tile.item == kept.items.get((tile.row, tile.column)) else tile._replace(item=None, blank=True) for tile in self._names.list_known(self._names.scan(pixels, grid))
        ]
        same = sum(not tile.blank for tile in tiles)
        if same < BACK_TILES * len(kept.items) or not self._draw(pixels, tiles, game, limits)[0]:
            return False
        self._is_back = False
        log.info("Kiosk %d: %d of %d chips are back without a read", self._number, same, len(kept.items))
        return True

    def _is_covered(self, game: GameWindow) -> bool:
        """Check whether another program's window lies over the part of the game that gets copied. Then nothing is copied: it is not our business.

        Args:
            game: The game's window.

        Returns:
            Whether something covers one of the checked points.
        """
        across, down = COVER_GRID
        side = self._find_side(game)
        return is_hidden(game, [(round(side * x / across), round(game.height * y / down)) for x in range(1, across) for y in range(1, down)])

    def _find_side(self, game: GameWindow) -> int:
        """Work out how much of the window matters: its left side with the title and the tiles. Windows shows its notifications right of that.

        Args:
            game: The game's window.

        Returns:
            The width in pixels. It is the whole window while the kiosk has not been found yet.
        """
        return min(game.width, round(self._kiosk.panel.left)) if self._kiosk else game.width

    def _copy(self, game: GameWindow) -> np.ndarray:
        """Copy the side of the game's window that matters.

        Args:
            game: The game's window.

        Returns:
            A picture as big as the window, black where nothing was copied.
        """
        side = self._find_side(game)
        pixels = grab_screen(game.left, game.top, side, game.height)
        return pixels if side == game.width else np.pad(pixels, ((0, 0), (0, game.width - side), (0, 0)))

    def _title_shows(self, game: GameWindow, hud: float) -> bool:
        """Copy the window's corner with the title and check whether it says that this is the kiosk.

        Args:
            game: The game's window.
            hud: The HUD scale from the game's settings.

        Returns:
            Whether the kiosk can be seen.
        """
        found = self._kiosk or (self._kept.kiosk if self._kept else None)
        # The scale that was measured is the better one, unless the player has changed it in the meantime.
        scales = {found.scale if found else 0.0, base_scale(Window(game.width, game.height)) * hud} - {0.0}
        pixels = grab_title(game, max(scales))
        with self._engine_lock:
            return any(reads_title(self._engine, pixels, scale) for scale in scales)

    def _find_tooltip(self, game: GameWindow, grid: Grid) -> Tooltip | None:
        """Find where the tooltip of the thing under the mouse goes.

        Args:
            game: The game's window.
            grid: Where the tiles are.

        Returns:
            The tooltip, or `None` when the mouse is on nothing that has one.
        """
        if not self._pointer or not self._kiosk:
            return None
        x, y = self._pointer[0] - game.left, self._pointer[1] - game.top
        # The tile can have been under the last tooltip, so its name comes from memory and not from the last read.
        known = {place: item for place, (item, _) in self._arts.items()}
        return find_tooltip(grid, self._kiosk.panel, self._kiosk.scale, x, y, lambda row, column: known.get((row, column)), self._sell_list.find_item)

    def _find_clear(self, game: GameWindow, grid: Grid) -> int:
        """Pick two columns next to each other that the tooltip of the tile under the mouse cannot cover.

        Args:
            game: The game's window.
            grid: Where the tiles are. Only its columns count, because the list may be moving.

        Returns:
            The left one of the two.
        """
        across = int((self._pointer[0] - game.left - grid.left) // grid.step_x) if self._pointer else -1
        # The tooltip opens to the right, so the columns up to the mouse are clear. With the mouse in the first one, those past the tooltip are.
        return min(TOOLTIP_CELLS, max(0, grid.columns - 2)) if across == 0 else 0

    def _look_still(self, game: GameWindow) -> tuple[bool, bool]:
        """Copy a band across the grid's side of the window and compare it with earlier copies.

        Args:
            game: The game's window.

        Returns:
            Whether the band has been the same for long enough, and whether it moves right now.
        """
        left, width = round(game.width * STILL_LEFT), round(game.width * (STILL_RIGHT - STILL_LEFT))
        height = max(8, round(game.height * STILL_HEIGHT))
        band = grab_screen(game.left + left, game.top + (game.height - height) // 2, width, height).astype(np.int16)
        now = time.monotonic()
        recent = bool(self._bands) and now - self._bands[-1][0] < MOVING_SPAN_S
        moving = recent and not self._is_same(band, self._bands[-1][1], game, left)
        self._bands.append((now, band))
        # Keep one copy that is old enough, and drop the ones before it.
        span = STILL_SHORT_S if self._kiosk and self._kiosk.grid else STILL_SPAN_S
        while len(self._bands) > 1 and now - self._bands[1][0] >= span:
            self._bands.popleft()
        at, before = self._bands[0]
        return now - at >= span and self._is_same(band, before, game, left), moving

    def _is_same(self, band: np.ndarray, before: np.ndarray, game: GameWindow, left: int) -> bool:
        """Compare two copies of the stillness band.

        Args:
            band: The new copy.
            before: The earlier one.
            game: The game's window.
            left: The band's left edge in the window.

        Returns:
            Whether nothing moved or faded, apart from what the mouse explains.
        """
        if band.shape != before.shape:
            return False
        apart = np.abs(band - before).mean(axis=(0, 2))
        grid = self._kiosk.grid if self._kiosk else None
        if grid is None:
            return all(part.mean() < STILL_DIFF for part in np.array_split(apart, STILL_PARTS))
        # Only the column counts, because the row that the mouse is on changes while the list moves.
        across = (self._pointer[0] - game.left - grid.left) // grid.step_x if self._pointer else -1
        excused = range(int(across), int(across) + TOOLTIP_CELLS) if 0 <= across < grid.columns else range(0)
        tooltip = self._find_tooltip(game, grid)
        if tooltip and tooltip.source[0] == "sell_list":
            excused = tooltip.touched
        moved = []
        for column in range(grid.columns):
            start = max(0, round(grid.left + column * grid.step_x) - left)
            if column not in excused:
                moved.append(apart[start : start + round(grid.tile)].mean() >= STILL_DIFF)
        # With few columns left to tell by, every one of them has to be still.
        return sum(moved) <= (SPARE_COLUMNS if len(moved) > 2 * SPARE_COLUMNS else 0) if moved else bool(apart.mean() < STILL_DIFF)

    def _read_ahead(self, game: GameWindow, grid: Grid) -> None:
        """Read the names in view while the list moves, so that they are known when it stops. Nothing is shown from this read.

        Args:
            game: The game's window.
            grid: Where the tiles were before the move.
        """
        pixels = self._copy(game)
        rows = refit_rows(pixels, grid, self._find_clear(game, grid))
        if rows:
            scan = self._names.scan(pixels, rows)
            if scan.unread:
                with self._engine_lock:
                    self._names.finish(scan, moving=True)

    def _read(self, game: GameWindow, hud: float, limits: dict[int, int]) -> bool:
        """Copy the game's window, read every whole tile, and send the chips if they are not the ones on screen.

        Args:
            game: The game's window.
            hud: The HUD scale from the game's settings.
            limits: From how many platinum on a part is marked, by its ducats.

        Returns:
            Whether the kiosk could be seen, was read, and had not moved again by then.
        """
        # When the first chips were sent, counted from the change, and how many they were. Stays 0 when all came at once.
        early_ms, early = 0, 0
        watch_over, moved = threading.Event(), threading.Event()
        guard = self._start_guard(game, watch_over, moved) if self._sent and self._watcher else None
        try:
            started = time.monotonic()
            pixels = self._copy(game)
            copied = time.monotonic()
            window = Window(game.width, game.height)
            # The sell list waits for the same models, so the lock is only held while they are needed.
            if self._kiosk is None:
                with self._engine_lock:
                    self._kiosk = find_kiosk(self._engine, pixels, window, hud)
            else:
                with self._engine_lock:
                    is_there = reads_title(self._engine, pixels, self._kiosk.scale)
                if is_there:
                    # After a scroll only the rows are somewhere else. A sort or a search can also change how many tiles there are.
                    grid = (refit_rows(pixels, self._kiosk.grid, self._find_clear(game, self._kiosk.grid)) if self._kiosk.grid else None) or find_grid(pixels, window)
                    self._kiosk = self._kiosk._replace(grid=grid)
                else:
                    self._kiosk = None
            found = time.monotonic()
            grid = self._kiosk.grid if self._kiosk else None
            scan = self._names.scan(pixels, grid) if grid else None
            known = self._names.list_known(scan) if scan and scan.unread and not self._sent else []
            if any(tile.item for tile in known):
                # The overlay is empty, so the chips whose names are known do not wait for the names that have to be read.
                self._seen(True)
                if not self._draw(pixels, known, game, limits)[0]:
                    return False
                early_ms, early = round((time.monotonic() - self._asked_at) * 1000), sum(tile.item is not None for tile in known)
                guard = self._start_guard(game, watch_over, moved)
            with self._engine_lock:
                tiles = self._names.finish(scan) if scan else []
        finally:
            watch_over.set()
            if guard:
                guard.join()
        if moved.is_set():
            self._hide()
            return False
        if self._kiosk is None:
            self._lose("its title cannot be read")
            self.is_puzzled = True
            return False
        self._seen(True)
        drawn, event = self._draw(pixels, tiles, game, limits)
        if not drawn:
            return False
        if event:
            done = time.monotonic()
            times = [round((later - earlier) * 1000) for earlier, later in ((started, copied), (copied, found), (found, done))]
            counts = (len(event["chips"]), sum(tile.item is not None for tile in self._shown or []), sum(tile.blank for tile in self._shown or []))
            waited = round((done - self._asked_at) * 1000)
            lines = (self._names.read_count, self._names.read_count + self._names.known_count) if grid else (0, 0)
            log.info(
                "Kiosk %d: %d chips (%d named, %d blank) %d ms after the change, still after %d ms. This read took %d ms: copy %d, find %d, read %d for %d of %d lines",
                self._number,
                *counts,
                waited,
                self._settled_ms,
                sum(times),
                *times,
                *lines,
            )
            if early:
                log.info("Kiosk %d: the first %d of them came %d ms after the change", self._number, early, early_ms)
        return True

    def _draw(self, pixels: np.ndarray, tiles: list[TileRead], game: GameWindow, limits: dict[int, int]) -> tuple[bool, dict | None]:
        """Send the chips for some names, unless the list has moved since their picture was taken.

        Args:
            pixels: The game window that the names were read from.
            tiles: What each tile's name said.
            game: The game's window.
            limits: From how many platinum on a part is marked, by its ducats.

        Returns:
            Whether the list was still there, and the event that was sent, or `None` when the overlay shows exactly this already.
        """
        grid = self._kiosk.grid if self._kiosk else None
        if grid:
            tiles = self._keep_known(tiles, pixels, grid, game)
        watcher = Watcher(grid) if grid else None
        if watcher and grid:
            watcher.remember(pixels)
            tooltip = self._find_tooltip(game, grid)
            if tooltip and tooltip.touched:
                watcher.excuse(tooltip.touched[0])
            if watcher.look(grab_screen, game).wide:
                # The list began to move during the read, so these places are old already.
                self._hide()
                return False, None
        self._shown = tiles
        hover = Hover(grid) if grid else None
        if hover:
            hover.remember(pixels, tiles, self._hover)
        self._hover = hover
        if not self._sent:
            # The first chips after a move must not land where the tooltip of the tile that is now under the mouse opens.
            self._covered = self._shade(game, frozenset())
        event = self._show(game, limits, self._resend)
        self._resend = False
        self._place = (game, self._kiosk) if self._kiosk else None
        self._watcher = watcher
        return True, event

    def _uncover(self) -> None:
        """Forget the tooltip and the tile under the mouse, because the chips are gone."""
        self._covered, self._on, self._on_since = frozenset(), None, 0.0
        self._covered_at.clear()

    def _shade(self, game: GameWindow, seen: frozenset[tuple[int, int]]) -> frozenset[tuple[int, int]]:
        """Work out which tiles get no chip because of the tooltip: those it covers, those it is about to cover, and those it just left.

        Args:
            game: The game's window.
            seen: The tiles that the tooltip was just seen to cover.

        Returns:
            The row and column of each one.
        """
        if not self._hover or not self._kiosk or not self._kiosk.grid:
            return frozenset()
        now = time.monotonic()
        tooltip = self._find_tooltip(game, self._kiosk.grid)
        source = tooltip.source if tooltip else None
        if source != self._on:
            self._on, self._on_since = source, now
        if tooltip and (tooltip.is_sure or now - self._on_since < EXPECT_S):
            seen |= {(row, column) for row in tooltip.rows for column in tooltip.columns}
        self._covered_at.update(dict.fromkeys(seen, now))
        left = frozenset(tile for tile, at in self._covered_at.items() if tile not in seen)
        # Chips under a new tooltip go first. Looking for tiles that are free again takes another copy, so that waits for the next look.
        if left and seen <= self._covered:
            back = self._hover.find_back(grab_screen, game, left)
            self._recall(back)
            self._covered_at = {tile: at for tile, at in self._covered_at.items() if tile not in back and now - at < LEAVE_S}
        return frozenset(self._covered_at)

    def _recall(self, places: frozenset[tuple[int, int]]) -> None:
        """Take the names of tiles that a tooltip has just left from memory. The list has not moved since, or that memory would be empty.

        Args:
            places: The row and column of each tile.
        """
        for index, tile in enumerate(self._shown or []):
            known = self._arts.get((tile.row, tile.column))
            if tile.blank and known and (tile.row, tile.column) in places:
                self._shown[index] = TileRead(tile.column, tile.row, known[0], False)

    def _has_gap(self, covered: frozenset[tuple[int, int]]) -> bool:
        """Check whether a tile that can be seen has no name yet because it was covered during the last read.

        Args:
            covered: The row and column of each tile that is covered now.

        Returns:
            Whether a new read can find more names.
        """
        return any(tile.blank and (tile.row, tile.column) not in covered for tile in self._shown or [])

    def _start_guard(self, game: GameWindow, over: threading.Event, moved: threading.Event) -> threading.Thread:
        """Start a thread that runs `_guard` with the picture that the chips on screen were made from.

        Args:
            game: The game's window.
            over: Set when the read is done.
            moved: Set by the thread when the list moved.

        Returns:
            The running thread.
        """
        guard = threading.Thread(target=self._guard, args=(self._watcher, game, over, moved), name="kiosk guard", daemon=True)
        guard.start()
        return guard

    def _guard(self, watcher: Watcher, game: GameWindow, over: threading.Event, moved: threading.Event) -> None:
        """Keep watching the list while the names are read, and take the chips away as soon as it moves. A thread runs this for one read.

        Args:
            watcher: The watcher with the picture that the chips on screen were made from.
            game: The game's window.
            over: Set when the read is done.
            moved: Set by this method when the list moved.
        """
        try:
            while not over.wait(MOVING_S):
                if watcher.look(grab_screen, game).wide:
                    self._send({"type": "kiosk_hidden", "session": self._number, "part": "grid"})
                    moved.set()
                    return
        except OSError:
            log.exception("Kiosk %d: the guard tripped", self._number)

    def _show(self, game: GameWindow, limits: dict[int, int], again: bool = False) -> dict | None:
        """Send the chips of the tiles that were read last, without the ones that the tooltip covers right now.

        Args:
            game: The game's window.
            limits: From how many platinum on a part is marked, by its ducats.
            again: Whether to send them even if the overlay was told the same before. The hotkey empties the overlay before it asks.

        Returns:
            The event that was sent, or `None` when the overlay shows exactly this already.
        """
        tiles = [tile._replace(item=None, blank=True) if (tile.row, tile.column) in self._covered else tile for tile in self._shown or []]
        if tiles == self._sent and limits == self._sent_limits and not again:
            return None
        self._sent, self._sent_limits = tiles, limits
        event = make_kiosk_event(self._number, game, self._kiosk, tiles, self._book, limits)
        self._send(event)
        return event

    def _keep_known(self, tiles: list[TileRead], pixels: np.ndarray, grid: Grid, game: GameWindow) -> list[TileRead]:
        """Settle the tiles whose name cannot be read right now. The list has not moved since the last read, so each one is still the same tile.

        A tile whose picture is still the one it had keeps its item, because only its name is hidden. So does the tile under the mouse, and for a
        while one under a message from the game. Any other one that had a name before, or whose frame is hidden, is covered by the tooltip, the
        mouse or a dialog. It gets no chip at all, because "unsure" would be wrong for it.
        Only a tile that is free and never had a name stays unsure.

        Args:
            tiles: What each tile's name said.
            pixels: The whole game window that the names were read from.
            grid: Where the tiles are.
            game: The game's window.

        Returns:
            The tiles, with the known item put back where only the name was unreadable, and covered ones marked as blank.
        """
        left_share, top_share, right_share, bottom_share = ART_BOX
        tooltip = self._find_tooltip(game, grid)
        under = tooltip.source[1:] if tooltip and tooltip.source[0] == "tile" else None
        now = time.monotonic()
        agrees = [tile.item == self._arts[tile.row, tile.column][0] for tile in tiles if tile.item and (tile.row, tile.column) in self._arts]
        same = all(agrees) and len(agrees) >= MESSAGE_PROOF
        kept = []
        for tile in tiles:
            left, top = grid.left + tile.column * grid.step_x, grid.top + tile.row * grid.step_y
            rows = slice(round(top + top_share * grid.tile), round(top + bottom_share * grid.tile), ART_STEP)
            columns = slice(round(left + left_share * grid.tile), round(left + right_share * grid.tile), ART_STEP)
            art = pixels[rows, columns].astype(np.int16)
            place = (tile.row, tile.column)
            known = self._arts.get(place)
            if tile.item:
                self._arts[place] = (tile.item, art)
                self._hidden_since.pop(place, None)
            elif known and known[1].shape == art.shape and np.abs(art - known[1]).mean() < ART_SAME:
                tile = TileRead(tile.column, tile.row, known[0], False)
            elif place == under and known and is_free(pixels, grid, *place):
                # The mouse hides part of the name or the picture, and the list has not moved since. This is the part the player looks at.
                tile = TileRead(tile.column, tile.row, known[0], False)
            elif known and same and is_free(pixels, grid, *place) and not self._is_near(place, tooltip) and now - self._hidden_since.setdefault(place, now) < MESSAGE_S:
                # A message from the game lies there. It is see-through, so the frame still shows. A place that a sold part left has no frame.
                tile = TileRead(tile.column, tile.row, known[0], False)
            elif not tile.blank and (known or place == under or not is_free(pixels, grid, tile.row, tile.column)):
                tile = tile._replace(blank=True)
            kept.append(tile)
        return kept

    def _is_near(self, place: tuple[int, int], tooltip: Tooltip | None) -> bool:
        """Check whether the mouse or its tooltip can be what covers a tile.

        Args:
            place: The tile's row and column.
            tooltip: Where the tooltip goes, or `None` when there is none.

        Returns:
            Whether the tile is in their reach, or was a moment ago.
        """
        return place in self._covered or (tooltip is not None and place[1] in tooltip.touched)
