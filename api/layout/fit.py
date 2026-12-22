"""Work out the size and number of reward cards from where text was found.

All lengths are for a 1920x1080 window at 100% HUD scale and are called units. Multiply them by the layout's scale to get pixels. The row of cards is
centered in the window and shrinks toward the window's middle, so the same numbers hold at every HUD scale. This file is pure math and reads nothing.
"""

from itertools import pairwise
from typing import NamedTuple

# `src/overlay/place.ts` has the same pitch, size and top edge, so change both together.
# Distance between the centers of two neighboring cards.
CARD_PITCH = 242
# The card's art: its size, and how far its top edge sits above the window's middle.
CARD_WIDTH = 240
CARD_HEIGHT = 238
CARD_TOP = 316.5
# How far the title lines' centers sit above the window's middle. A one-line title uses the bottom line.
BOTTOM_LINE = 94
TOP_LINE = 115.5

# The strip that can hold titles at any HUD scale: half its width, then its top and bottom edge above the middle.
STRIP_HALF_WIDTH = 490
STRIP_TOP = 140
STRIP_BOTTOM = 36

# HUD scales to try, in percent. The game allows 50 to 100, so this leaves 2 to spare on each side.
HUD_PERCENTS = range(48, 103)
# The game shows one card per player.
MAX_REWARDS = 4
# How far a text box may be from where a title line belongs.
SLOT_TOLERANCE = 14
LINE_TOLERANCE = 7
# No text belongs between this height and the bottom line. A box there means the scale took the wrong line for the bottom one.
GAP_BOTTOM = 68
# A box wider than this holds the titles of neighboring cards. The longest title nearly fills its card, and two joined ones are over 1.5 cards wide.
MERGED_WIDTH = 1.3 * CARD_PITCH


class Window(NamedTuple):
    """The game window's client area."""

    # Physical pixels.
    width: int
    height: int


class Box(NamedTuple):
    """A rectangle in window pixels, measured from the window's top left corner."""

    left: float
    top: float
    right: float
    bottom: float


class Layout(NamedTuple):
    """How big the cards are and how many there are."""

    # Pixels per unit.
    scale: float
    # Number of reward cards, 1 to 4.
    count: int


def base_scale(window: Window) -> float:
    """Get the scale of a window at 100% HUD.

    Args:
        window: The game window's size.

    Returns:
        Pixels per unit.
    """
    return min(window.width / 1920, window.height / 1080)


def strip_area(window: Window) -> Box:
    """Get the part of the window that can hold reward titles. Player names start just below it.

    Args:
        window: The game window's size.

    Returns:
        The strip, in whole pixels.
    """
    base, middle_x, middle_y = base_scale(window), window.width / 2, window.height / 2
    return Box(int(middle_x - STRIP_HALF_WIDTH * base), int(middle_y - STRIP_TOP * base), int(middle_x + STRIP_HALF_WIDTH * base), int(middle_y - STRIP_BOTTOM * base))


def slot_offset(index: int, count: int) -> float:
    """Get how far a card's center is from the window's middle.

    Args:
        index: The card's place from the left, starting at 0.
        count: How many cards there are.

    Returns:
        The distance in units. Cards left of the middle are negative.
    """
    return (index - (count - 1) / 2) * CARD_PITCH


def slot_center(layout: Layout, index: int, window: Window) -> float:
    """Get the x position of a card's center.

    Args:
        layout: The fitted layout.
        index: The card's place from the left, starting at 0.
        window: The game window's size.

    Returns:
        The position in window pixels.
    """
    return window.width / 2 + slot_offset(index, layout.count) * layout.scale


def card_box(layout: Layout, index: int, window: Window) -> Box:
    """Get where a card's art is.

    Args:
        layout: The fitted layout.
        index: The card's place from the left, starting at 0.
        window: The game window's size.

    Returns:
        The art's rectangle in window pixels.
    """
    left = slot_center(layout, index, window) - CARD_WIDTH / 2 * layout.scale
    top = window.height / 2 - CARD_TOP * layout.scale
    return Box(left, top, left + CARD_WIDTH * layout.scale, top + CARD_HEIGHT * layout.scale)


def split_merged(boxes: list[Box], layout: Layout, window: Window) -> list[Box]:
    """Cut boxes that hold several titles where the cards meet. Long titles nearly touch, and then the detector returns them as one box.

    Args:
        boxes: Text boxes found in the title strip.
        layout: The card size and count to cut for.
        window: The game window's size.

    Returns:
        The boxes, with every merged one replaced by its parts. They stay whole when the scale is too small to be true.
    """
    title_top = window.height / 2 - (TOP_LINE + LINE_TOLERANCE) * layout.scale
    # Text above the title lines never spans a card. If it does, these are the real titles, and the wide box is the rarity bar below them.
    if any((box.top + box.bottom) / 2 < title_top and box.right - box.left > CARD_WIDTH * layout.scale for box in boxes):
        return boxes
    borders = [slot_center(layout, index, window) + CARD_PITCH / 2 * layout.scale for index in range(layout.count - 1)]
    parts = []
    for box in boxes:
        is_merged = box.right - box.left > MERGED_WIDTH * layout.scale
        cuts = [border for border in borders if is_merged and box.left < border < box.right]
        parts += [box._replace(left=left, right=right) for left, right in pairwise([box.left, *cuts, box.right])]
    return parts


def fit_layout(boxes: list[Box], window: Window, hud_guess: float) -> Layout | None:
    """Find the card size and count that best explain where text was found.

    Args:
        boxes: Text boxes found in the title strip.
        window: The game window's size.
        hud_guess: The HUD scale from the game's config, where 1.0 is 100%. It only breaks ties, so a wrong guess is corrected.

    Returns:
        The best layout, or `None` when no box sits where a title could be.
    """
    base = base_scale(window)
    guess = base * hud_guess
    best_key, best = None, None
    for scale in [guess] + [base * percent / 100 for percent in HUD_PERCENTS]:
        for count in range(1, MAX_REWARDS + 1):
            layout = Layout(scale, count)
            # Each title's center, measured from the window's middle. y is positive upward.
            centers = [((box.left + box.right - window.width) / 2, (window.height - box.top - box.bottom) / 2) for box in split_merged(boxes, layout, window)]
            errors, top_lines, strays = [], 0, 0
            for index in range(count):
                slot = slot_offset(index, count)
                in_slot = [(abs(x / scale - slot), y / scale) for x, y in centers if abs(x / scale - slot) < SLOT_TOLERANCE]
                near = [off + abs(y - BOTTOM_LINE) for off, y in in_slot if abs(y - BOTTOM_LINE) < LINE_TOLERANCE]
                if near:
                    errors.append(min(near))
                    top_lines += any(abs(y - TOP_LINE) < LINE_TOLERANCE for _, y in in_slot)
                    strays += any(GAP_BOTTOM < y <= BOTTOM_LINE - LINE_TOLERANCE for _, y in in_slot)
            if not errors:
                continue
            # Most filled slots wins, then most two-line titles explained, then fewest cards with text where none belongs.
            # After that fewer rewards wins, then the closest fit, then the config's own scale.
            key = (len(errors), top_lines, -strays, -count, -round(sum(errors) / len(errors), 1), scale == guess)
            if best_key is None or key > best_key:
                best_key, best = key, layout
    return best
