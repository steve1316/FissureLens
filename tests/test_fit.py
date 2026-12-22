"""Check the layout math with made-up text boxes."""

import os
from pathlib import Path

import pytest

from api.layout.config import GameConfig
from api.layout.config import read_config
from api.layout.fit import BOTTOM_LINE
from api.layout.fit import CARD_PITCH
from api.layout.fit import TOP_LINE
from api.layout.fit import Box
from api.layout.fit import Layout
from api.layout.fit import Window
from api.layout.fit import fit_layout
from api.layout.fit import slot_offset
from api.layout.fit import split_merged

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


def wide_box(left: float, right: float, y: float) -> Box:
    """Make a text box with exact sides.

    Args:
        left: Its left edge in units right of the window's middle.
        right: Its right edge, counted the same way.
        y: Its center in units above the window's middle.

    Returns:
        The box in window pixels.
    """
    return Box(960 + left, 540 - y - 12, 960 + right, 540 - y + 12)


@pytest.mark.parametrize("guess", [0.9, 1.0])
def test_fit_joined_titles(guess: float) -> None:
    """Two long titles that were found as one box still count as two cards.

    Args:
        guess: The HUD scale from the config.
    """
    layout = fit_layout([box_at(-CARD_PITCH, BOTTOM_LINE), wide_box(-106, 360, BOTTOM_LINE)], WINDOW, guess)
    assert (layout.count, layout.scale) == (3, pytest.approx(1.0, abs=0.03))


def test_split_joined_titles() -> None:
    """A joined box is cut where the cards meet, and a single title stays whole."""
    boxes = [box_at(-CARD_PITCH, BOTTOM_LINE), wide_box(-106, 360, BOTTOM_LINE)]
    parts = split_merged(boxes, Layout(1.0, 3), WINDOW)
    assert [(box.left - 960, box.right - 960) for box in parts] == [(-302, -182), (-106, CARD_PITCH / 2), (CARD_PITCH / 2, 360)]


def test_fit_rarity_bar_is_not_two_titles() -> None:
    """The bar below a lone title is as wide as its card. At half the scale it sits where titles go, and it must not count as two of them."""
    layout = fit_layout([wide_box(-117, 118, 94.5), wide_box(-126, 117, 51.5)], WINDOW, 1.0)
    assert (layout.count, layout.scale) == (1, pytest.approx(1.0, abs=0.03))


def test_fit_no_boxes() -> None:
    """No text means no layout."""
    assert fit_layout([], WINDOW, 1.0) is None


def test_game_settings(tmp_path: Path) -> None:
    """The game's file says the HUD scale, the window mode and when it was saved. Anything that is missing has its default.

    Args:
        tmp_path: A new folder from pytest.
    """
    file = tmp_path / "EE.cfg"
    assert read_config(file) == GameConfig(1.0, None, 0)
    file.write_text("Flash.FlashDrawScale=0.69999999\nGraphics.WindowMode=MODE_BORDERLESS\n", encoding="utf-8")
    os.utime(file, (50, 50))
    assert read_config(file) == GameConfig(0.69999999, "MODE_BORDERLESS", 50)
