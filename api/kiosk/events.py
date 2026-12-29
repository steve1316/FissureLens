"""Turn what was read at the Ducat Kiosk into the event that the overlay draws.

The overlay gets finished facts: where each chip goes, what it says and whether it is marked. `src/lib/types.ts` repeats these fields, so change
both together.
"""

from typing import NamedTuple

from api.capture.window import GameWindow
from api.catalog.catalog import Item
from api.events import find_note
from api.events import make_area
from api.kiosk.names import TileRead
from api.kiosk.places import GRID_LEFT
from api.kiosk.places import LIST_TOP
from api.kiosk.places import MEASURED
from api.kiosk.places import TILE
from api.kiosk.places import Grid
from api.kiosk.places import Kiosk
from api.pipeline import Reward
from api.prices.book import Price
from api.prices.book import PriceBook

# Height of a tile's chip, in units. The gap under a tile is 43 measured pixels tall.
CHIP_HEIGHT = 35 / MEASURED
# The line about old prices: how far right of the first tile's left edge it begins, and how far above the list its middle is, in units. The space
# there is free, between a button and the sort box.
AGE_RIGHT = 66 / MEASURED
AGE_ABOVE = 47 / MEASURED


class Chip(NamedTuple):
    """One price label under a tile."""

    # Which tile it belongs to. The overlay knows a label by it, so one that only shifts by a pixel is not drawn anew.
    row: int
    column: int
    # In physical pixels from the game window's top left corner.
    left: float
    top: float
    width: float
    height: float
    # `None` when there is no price.
    platinum: float | None
    # What the kiosk pays, or `None` when the part is unsure or the kiosk does not take it.
    ducats: int | None
    # Copies sold, or on offer when the note is `asking`.
    volume: int | None
    # What to be careful about: `unsure`, `not_tradable`, `no_price`, `asking` or `few_sales`.
    note: str | None
    # Whether the part is worth more in platinum, by the player's limit for its ducats.
    amber: bool


def is_marked(item: Item | None, price: Price | None, limits: dict[int, int]) -> bool:
    """Check whether a part is worth more in platinum than the player would give up for its ducats.

    Args:
        item: The part, or `None` when it is unsure.
        price: Its price, or `None` without one.
        limits: From how many platinum on a part is marked, by its ducats.

    Returns:
        Whether to mark it. The whole price counts, because that is what the player sees.
    """
    return bool(item and price and price.whole >= limits.get(item.ducats, max(limits.values())))


def make_chips(grid: Grid, tiles: list[TileRead], book: PriceBook, limits: dict[int, int]) -> tuple[list[Chip], list[Price]]:
    """Make the chips for the tiles whose names could be read.

    Args:
        grid: Where the tiles are.
        tiles: What each tile's name said.
        book: The saved prices.
        limits: From how many platinum on a part is marked, by its ducats.

    Returns:
        The chips, and the prices that they show.
    """
    height = CHIP_HEIGHT * grid.tile / TILE
    # Centered in the gap between this row and the next one.
    drop = grid.tile + (grid.step_y - grid.tile - height) / 2
    chips, prices = [], []
    for tile in tiles:
        if tile.blank:
            continue
        price = book.get(tile.item.name) if tile.item else None
        if price:
            prices.append(price)
        left, top = grid.left + tile.column * grid.step_x, grid.top + tile.row * grid.step_y + drop
        note = find_note(Reward(tile.column, tile.item, 0, price))
        ducats = (tile.item.ducats or None) if tile.item else None
        chips.append(Chip(tile.row, tile.column, left, top, grid.tile, height, price and price.platinum, ducats, price and price.volume, note, is_marked(tile.item, price, limits)))
    return chips, prices


def make_kiosk_event(session: int, game: GameWindow, kiosk: Kiosk, tiles: list[TileRead], book: PriceBook, limits: dict[int, int]) -> dict:
    """Describe everything of ours that belongs on the kiosk right now.

    Args:
        session: The session's number.
        game: The game's window.
        kiosk: Where the kiosk's parts are.
        tiles: What each tile's name said. Empty while the grid moves or is not in view.
        book: The saved prices.
        limits: From how many platinum on a part is marked, by its ducats.

    Returns:
        The `kiosk_read` event without the sell list's half. `Board` adds that, and turns `oldest` into the age of the prices.
    """
    chips, prices = make_chips(kiosk.grid, tiles, book, limits) if kiosk.grid else ([], [])
    return {
        "type": "kiosk_read",
        "session": session,
        "window": make_area(game),
        "scale": kiosk.scale,
        "oldest": min((price.fetched_at for price in prices), default=None),
        "age_left": (kiosk.grid.left if kiosk.grid else GRID_LEFT * kiosk.scale) + AGE_RIGHT * kiosk.scale,
        "age_top": game.height / 2 + (LIST_TOP - AGE_ABOVE) * kiosk.scale,
        "chips": [chip._asdict() for chip in chips],
    }
