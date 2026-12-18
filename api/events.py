"""Turn a reading into the event that the overlay draws.

The overlay gets finished facts: where each card is, what it is worth, why a price is weak and which card is best. `src/lib/types.ts` repeats these
fields, so change both together.
"""

import time
from typing import NamedTuple

from api.capture.window import GameWindow
from api.catalog.catalog import NOT_TRADABLE
from api.layout.fit import Window
from api.layout.fit import base_scale
from api.layout.fit import card_box
from api.pipeline import Reading
from api.pipeline import Reward
from api.prices.book import ASKING
from api.store.settings import DUCATS


class Card(NamedTuple):
    """One reward card as the overlay sees it."""

    # The card's art, in physical pixels from the game window's top left corner.
    left: float
    top: float
    width: float
    height: float
    # `None` when the title was not read well enough.
    name: str | None
    # `None` when there is no price.
    platinum: float | None
    # `None` when the item is unsure.
    ducats: int | None
    # Copies sold, or on offer when the note is `asking`.
    volume: int | None
    # What to be careful about: `unsure`, `not_tradable`, `no_price`, `asking` or `few_sales`.
    note: str | None
    # Whether the item has stopped dropping. `False` when the item is unsure.
    vaulted: bool
    # Whether this is the one to take.
    best: bool


def find_best(rewards: list[Reward], rule: str) -> int | None:
    """Pick the reward that is worth the most.

    Args:
        rewards: The rewards, left to right.
        rule: What counts first: `platinum` or `ducats`.

    Returns:
        The place of the one with the most of that, then the most of the other, then the leftmost. `None` when nothing is worth anything.
    """
    worth = [(reward.price.platinum if reward.price else 0, reward.item.ducats if reward.item else 0) for reward in rewards]
    if rule == DUCATS:
        worth = [(ducats, platinum) for platinum, ducats in worth]
    best = max(worth, default=(0, 0))
    return worth.index(best) if any(best) else None


def find_note(reward: Reward) -> str | None:
    """Find what the player should know about a price.

    Args:
        reward: The reward.

    Returns:
        One of the notes in `Card`, or `None` for a solid price.
    """
    if not reward.item:
        return "unsure"
    if not reward.price:
        return "not_tradable" if reward.item.name in NOT_TRADABLE else "no_price"
    if reward.price.kind == ASKING:
        return "asking"
    return "few_sales" if reward.price.thin else None


def make_cards(reading: Reading, window: Window, rule: str) -> list[Card]:
    """Describe every card of a reading.

    Args:
        reading: The layout and the rewards.
        window: The game window's size.
        rule: What makes a reward the best one: `platinum` or `ducats`.

    Returns:
        One card per reward, left to right.
    """
    best, cards = find_best(reading.rewards, rule), []
    for reward in reading.rewards:
        box = card_box(reading.layout, reward.index, window)
        item, price = reward.item, reward.price
        name, ducats = (item.name, item.ducats) if item else (None, None)
        platinum, volume = (price.platinum, price.volume) if price else (None, None)
        vaulted = item is not None and item.vaulted
        cards.append(Card(box.left, box.top, box.right - box.left, box.bottom - box.top, name, platinum, ducats, volume, find_note(reward), vaulted, reward.index == best))
    return cards


def make_area(game: GameWindow | None) -> dict | None:
    """Describe where the game is.

    Args:
        game: The game's window, or `None` when it was not found.

    Returns:
        Its left and top edge, width and height in physical screen pixels, or `None`.
    """
    return {"left": game.left, "top": game.top, "width": game.width, "height": game.height} if game else None


def make_read_event(screen: int, from_hotkey: bool, reading: Reading | None, reason: str | None, game: GameWindow | None, rule: str) -> dict:
    """Describe how a read ended.

    Args:
        screen: The screen's number.
        from_hotkey: Whether the player asked for the read, and so expects an answer.
        reading: The layout and the rewards, or `None` when the read failed.
        reason: Why it failed, if it did.
        game: The game's window, or `None` when it was not found.
        rule: What makes a reward the best one: `platinum` or `ducats`.

    Returns:
        A `rewards_read` or `read_failed` event.
    """
    place = make_area(game)
    window = Window(game.width, game.height) if game else None
    if not reading:
        scale = base_scale(window) if window else None
        return {"type": "read_failed", "screen": screen, "from_hotkey": from_hotkey, "reason": reason, "window": place, "scale": scale}
    oldest = min((reward.price.fetched_at for reward in reading.rewards if reward.price), default=None)
    return {
        "type": "rewards_read",
        "screen": screen,
        "window": place,
        "scale": reading.layout.scale,
        "price_age_s": None if oldest is None else round(time.time() - oldest),
        "cards": [card._asdict() for card in make_cards(reading, window, rule)],
    }
