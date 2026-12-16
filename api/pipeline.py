"""Turn the title strip of a reward screen into items and prices.

Everything here works from memory: no network, no disk and no database. The price build and the catalog refresh fill that memory beforehand.
"""

from typing import NamedTuple

from api.catalog.catalog import Item
from api.catalog.match import Matcher
from api.layout.fit import Layout
from api.layout.fit import Window
from api.ocr.engine import OcrEngine
from api.ocr.engine import Strip
from api.ocr.titles import read_titles
from api.prices.book import Price
from api.prices.book import PriceBook


class Reward(NamedTuple):
    """One card on the reward screen."""

    # The card's place from the left, starting at 0.
    index: int
    # `None` means unsure, and then there is no price either.
    item: Item | None
    # How well the title fits the best item, 0 to 100.
    score: float
    # `None` when the item is unsure, cannot be traded or has no price yet.
    price: Price | None


class Reading(NamedTuple):
    """Everything read from one picture of the game."""

    # `None` when no cards were found.
    layout: Layout | None
    # One entry per card, or empty when this is not a reward screen.
    rewards: list[Reward]


def read_rewards(strip: Strip, window: Window, hud_guess: float, engine: OcrEngine, matcher: Matcher, book: PriceBook) -> Reading:
    """Read the rewards and look up their prices.

    Args:
        strip: The title strip, cut out at `strip_area`.
        window: The game window's size.
        hud_guess: The HUD scale from the game's config, where 1.0 is 100%.
        engine: The loaded OCR models.
        matcher: The list of possible rewards.
        book: Every known price.

    Returns:
        The layout and the rewards.
    """
    layout, titles = read_titles(engine, strip, window, hud_guess)
    matches = [matcher.match(title) for title in titles]
    # Menu text can look like a row of cards. If not one title is a reward, it is not a reward screen.
    if not any(match.item for match in matches):
        return Reading(layout, [])
    return Reading(layout, [Reward(index, match.item, match.score, book.get(match.item.name) if match.item else None) for index, match in enumerate(matches)])
