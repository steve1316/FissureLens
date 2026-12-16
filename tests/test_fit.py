"""Check the layout math with made-up text boxes."""

import pytest

from api.layout.fit import BOTTOM_LINE
from api.layout.fit import TOP_LINE
from api.layout.fit import Box
from api.layout.fit import Layout
from api.layout.fit import Window
from api.layout.fit import fit_layout
from api.layout.fit import slot_offset

WINDOW = Window(1920, 1080)


def box_at(x: float, y: float, scale: float = 1.0) -> Box:
    """Make a text box.

    Args:
        x: Its center in units right of the window's middle.
        y: Its center in units above the window's middle.
        scale: Pixels per unit.

    Returns:
        The box in window pixels.
    """
    center_x, center_y = 960 + x * scale, 540 - y * scale
    return Box(center_x - 60 * scale, center_y - 9 * scale, center_x + 60 * scale, center_y + 9 * scale)


@pytest.mark.parametrize("hud", [0.5, 0.65, 0.8, 1.0])
@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_fit_every_count_and_scale(count: int, hud: float) -> None:
    """A wrong HUD guess is corrected for every number of cards.

    Args:
        count: How many cards there are.
        hud: The real HUD scale.
    """
    layout = fit_layout([box_at(slot_offset(index, count), BOTTOM_LINE, hud) for index in range(count)], WINDOW, 0.9)
    assert layout.count == count
    assert layout.scale == pytest.approx(hud, rel=0.04)


def test_fit_ignores_tooltip() -> None:
    """The tooltip that repeats a title under the cards changes nothing."""
    titles = [box_at(slot_offset(index, 4), BOTTOM_LINE) for index in range(4)]
    assert fit_layout([*titles, box_at(307, 47.6)], WINDOW, 1.0) == Layout(1.0, 4)


@pytest.mark.parametrize("guess", [1.0, 0.8])
def test_fit_lone_two_line_title(guess: float) -> None:
    """The top line of a lone title is not taken for its bottom line.

    Args:
        guess: The HUD scale from the config.
    """
    assert fit_layout([box_at(0, BOTTOM_LINE), box_at(0, TOP_LINE)], WINDOW, guess) == Layout(1.0, 1)


@pytest.mark.parametrize("centers", [[(0.5, 92.5), (0.5, 75.0), (0.0, 49.5)], [(-0.4, 112.1), (-1.1, 93.0), (-1.5, 75.8), (-1.9, 49.5)]])
def test_fit_lone_title_at_80_percent(centers: list[tuple[float, float]]) -> None:
    """Two real cases that went wrong. The second also has a piece of the item's picture that was taken for text.

    Args:
        centers: Where each text box was, in units right of and above the window's middle.
    """
    layout = fit_layout([box_at(x, y) for x, y in centers], WINDOW, 1.0)
    assert layout.count == 1
    assert layout.scale == pytest.approx(0.8, rel=0.04)


def test_fit_no_boxes() -> None:
    """No text means no layout."""
    assert fit_layout([], WINDOW, 1.0) is None
