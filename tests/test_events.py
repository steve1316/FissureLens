"""Check which card is called the best, and what the overlay is told about weak prices."""

import pytest

from api.catalog.catalog import Item
from api.events import find_best
from api.events import make_cards
from api.layout.fit import Layout
from api.layout.fit import Window
from api.pipeline import Reading
from api.pipeline import Reward
from api.prices.book import ASKING
from api.prices.book import SOLD
from api.prices.book import Price
from api.store.settings import DUCATS
from api.store.settings import PLATINUM


def reward(index: int, platinum: float | None, ducats: int = 0, slug: str | None = "slug", name: str = "name", kind: str = SOLD, volume: int = 50) -> Reward:
    """Make a reward.

    Args:
        index: The card's place from the left.
        platinum: The price, or `None` for an item without one.
        ducats: What Baro's kiosk pays.
        slug: The item's name on the market, or `None` when the market does not list it.
        name: The item's name.
        kind: `sold` or `asking`.
        volume: How many copies are behind the price.

    Returns:
        The reward.
    """
    return Reward(index, Item(name, slug, slug, ducats, False), 100, None if platinum is None else Price(kind, platinum, volume, 0))


def unsure(index: int) -> Reward:
    """Make an unsure card.

    Args:
        index: The card's place from the left.

    Returns:
        The reward.
    """
    return Reward(index, None, 40, None)


@pytest.mark.parametrize(
    ("rewards", "by_platinum", "by_ducats"),
    [
        ([reward(0, 5, 100), reward(1, 12, 15)], 1, 0),
        ([reward(0, 5, 15), reward(1, 5, 45)], 1, 1),
        ([reward(0, 5, 45), reward(1, 9, 45)], 1, 1),
        ([reward(0, 5, 45), reward(1, 5, 45)], 0, 0),
        ([unsure(0), reward(1, None, 15)], 1, 1),
        ([unsure(0), reward(1, None, 0, slug=None)], None, None),
    ],
)
def test_best_pick(rewards: list[Reward], by_platinum: int | None, by_ducats: int | None) -> None:
    """The chosen rule decides, then the other one, then the leftmost card. An unsure or worthless card is never the best.

    Args:
        rewards: The cards.
        by_platinum: The place of the one to take when platinum counts first.
        by_ducats: The same when ducats count first.
    """
    assert (find_best(rewards, PLATINUM), find_best(rewards, DUCATS)) == (by_platinum, by_ducats)


def test_weak_prices_have_a_note() -> None:
    """Every reason to doubt a price gets its own note, and an unsure card shows no name and no price."""
    rewards = [reward(0, 12), reward(1, 12, volume=2), reward(2, 12, kind=ASKING), reward(3, None), reward(4, None, slug=None, name="Riven Sliver"), unsure(5)]
    cards = make_cards(Reading(Layout(1, 6), rewards), Window(1920, 1080), PLATINUM)
    assert [card.note for card in cards] == [None, "few_sales", "asking", "no_price", "not_tradable", "unsure"]
    assert (cards[5].name, cards[5].platinum, cards[5].ducats, cards[5].best) == (None, None, None, False)


def test_new_item_is_not_called_untradable() -> None:
    """The market can be late with a new item. Only the rewards that really cannot be traded say so."""
    rewards = [reward(0, None, slug=None, name="Newframe Prime Blueprint"), reward(1, None, slug=None, name="Forma Blueprint")]
    cards = make_cards(Reading(Layout(1, 2), rewards), Window(1920, 1080), PLATINUM)
    assert [card.note for card in cards] == ["no_price", "not_tradable"]
