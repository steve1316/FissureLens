"""Read the reward titles by cropping each line where the layout says it is.

Detection is only trusted to find the layout. At small sizes it drops lines and it can box every word alone, so each card's two title lines are
cropped by position and read in one batch.
"""

from typing import NamedTuple

import numpy as np

from api.layout.fit import BOTTOM_LINE
from api.layout.fit import TOP_LINE
from api.layout.fit import Box
from api.layout.fit import Layout
from api.layout.fit import Window
from api.layout.fit import fit_layout
from api.layout.fit import slot_center
from api.ocr.engine import READ_HEIGHT
from api.ocr.engine import Line
from api.ocr.engine import OcrEngine
from api.ocr.engine import Strip
from api.ocr.engine import resize

# Half the width of a card's title area, just inside the card's edge.
TITLE_HALF_WIDTH = 119
# Height of one cropped line.
LINE_HEIGHT = 25
# How far above or below the line's center a text box may sit and still belong to it.
LINE_REACH = 8
# Space kept on both sides of the text.
SIDE_PADDING = 6


class TitleText(NamedTuple):
    """The two title lines of one card."""

    # Empty for a one-line title, apart from stray marks read from the item's picture.
    top: Line
    bottom: Line


def title_half_width(boxes: list[Box], center_x: float, center_y: float, scale: float) -> float:
    """Work out how wide to crop a title line. The crop must stay even around the card's center, or a title can lose its first letters.

    Args:
        boxes: Text boxes in window pixels.
        center_x: The card's center in window pixels.
        center_y: The line's center in window pixels.
        scale: Pixels per unit.

    Returns:
        How far the crop goes to each side of `center_x`, in pixels.
    """
    reaches = [
        max(center_x - box.left, box.right - center_x)
        for box in boxes
        if abs((box.left + box.right) / 2 - center_x) < TITLE_HALF_WIDTH * scale and abs((box.top + box.bottom) / 2 - center_y) < LINE_REACH * scale
    ]
    if not reaches:
        return TITLE_HALF_WIDTH * scale
    return min(TITLE_HALF_WIDTH * scale, max(reaches) + SIDE_PADDING * scale)


def crop_line(strip: Strip, boxes: list[Box], center_x: float, center_y: float, scale: float) -> np.ndarray:
    """Cut one title line out of the strip, at the size the reader wants.

    Args:
        strip: The title strip.
        boxes: Text boxes in window pixels.
        center_x: The card's center in window pixels.
        center_y: The line's center in window pixels.
        scale: Pixels per unit.

    Returns:
        The line, `READ_HEIGHT` pixels tall.
    """
    half_width, half_height = title_half_width(boxes, center_x, center_y, scale), LINE_HEIGHT / 2 * scale
    x, y = center_x - strip.left, center_y - strip.top
    crop = strip.pixels[max(0, round(y - half_height)) : round(y + half_height), max(0, round(x - half_width)) : round(x + half_width)]
    height, width = crop.shape[:2]
    return resize(crop, int(width * READ_HEIGHT / height), READ_HEIGHT)


def read_titles(engine: OcrEngine, strip: Strip, window: Window, hud_guess: float) -> tuple[Layout | None, list[TitleText]]:
    """Find the cards and read their titles.

    Args:
        engine: The loaded OCR models.
        strip: The title strip, cut out at `strip_area`.
        window: The game window's size.
        hud_guess: The HUD scale from the game's config, where 1.0 is 100%.

    Returns:
        The layout and one title per card from left to right, or `None` and an empty list when there are no cards.
    """
    boxes = engine.find_boxes(strip)
    layout = fit_layout(boxes, window, hud_guess)
    if layout is None:
        return None, []
    crops = [crop_line(strip, boxes, slot_center(layout, index, window), window.height / 2 - line * layout.scale, layout.scale) for index in range(layout.count) for line in (TOP_LINE, BOTTOM_LINE)]
    lines = engine.read_lines(crops)
    return layout, [TitleText(top, bottom) for top, bottom in zip(lines[::2], lines[1::2], strict=True)]
