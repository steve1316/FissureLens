"""Work out which reward the player picked, from the bright corner that the game draws on the picked card.

The game fills the upper right half of a small square in the card's top right corner. The first look keeps that square free, and the overlay says when
the player's own look does not. This file only does the math. `api.history.recorder` does the looking.
"""

import numpy as np

from api.history.store import ASSUMED_BEST
from api.history.store import ASSUMED_LEFT
from api.history.store import SEEN
from api.layout.fit import Box

# The corner square's side in units.
CORNER = 30
# How much brighter the filled half is than the other half, from 0 to 255. Thirteen screenshots gave 108 or more with a mark, and 11 or less without.
MARK_CONTRAST = 60
# How long the cards have to be watched before "no mark" means "no pick". A shorter watch could have missed it.
LEFT_AFTER_S = 2.0


def corner_boxes(cards: list[dict], scale: float) -> list[Box]:
    """Get where each card's mark would be.

    Args:
        cards: The cards of a `rewards_read` event.
        scale: Physical pixels per unit, from the same event.

    Returns:
        One square per card, in whole window pixels.
    """
    side = round(CORNER * scale)
    corners = [(round(card["left"] + card["width"]), round(card["top"])) for card in cards]
    return [Box(right - side, top, right, top + side) for right, top in corners]


def find_marked(band: np.ndarray, boxes: list[Box]) -> int | None:
    """Find the card with the mark.

    Args:
        band: The pixels from the first corner to the last one, in rows, columns and colours.
        boxes: Where the corners are, from `corner_boxes`. The band starts at the first one's top left corner.

    Returns:
        The card's place from the left, starting at 0. `None` when no card or more than one looks marked.
    """
    marked = []
    for index, box in enumerate(boxes):
        left, side = box.left - boxes[0].left, box.right - box.left
        square = band[:side, left : left + side].mean(axis=2)
        rows, columns = np.indices(square.shape)
        if square[columns > rows].mean() - square[columns < rows].mean() > MARK_CONTRAST:
            marked.append(index)
    return marked[0] if len(marked) == 1 else None


def decide_pick(last_seen: int | None, always_in_view: bool, watched_s: float, best: int) -> tuple[int, str]:
    """Settle a screen's pick once it has closed.

    Args:
        last_seen: The last card that had the mark, or `None`.
        always_in_view: Whether every look could see all corners.
        watched_s: How long the cards were watched.
        best: The place of the card that the overlay called the best one.

    Returns:
        The card's place from the left, and how it is known.
    """
    if last_seen is not None:
        return last_seen, SEEN
    # The player picked nothing, and then the game takes the far left one.
    if always_in_view and watched_s >= LEFT_AFTER_S:
        return 0, ASSUMED_LEFT
    return best, ASSUMED_BEST
