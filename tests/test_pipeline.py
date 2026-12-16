"""Check the whole reading pipeline on saved and drawn screens."""

import numpy as np
import pytest
from PIL import Image
from PIL import ImageDraw
from PIL import ImageFont

from api.catalog.catalog import load_bundled
from api.catalog.match import Matcher
from api.layout.fit import BOTTOM_LINE
from api.layout.fit import Box
from api.layout.fit import Layout
from api.layout.fit import Window
from api.layout.fit import slot_center
from api.ocr.engine import OcrEngine
from api.ocr.engine import Strip
from api.ocr.titles import crop_line
from api.prices.book import PriceBook
from tools.replay import Screen
from tools.replay import load_screens
from tools.replay import replay

MATCHER = Matcher(load_bundled())


@pytest.fixture(scope="module")
def engine() -> OcrEngine:
    """Load the models once, because it is slow.

    Returns:
        The engine.
    """
    return OcrEngine()


@pytest.mark.parametrize("screen", load_screens(), ids=lambda screen: screen.label)
def test_replay_fixtures(engine: OcrEngine, screen: Screen) -> None:
    """Every saved reward screen is read perfectly.

    Args:
        engine: The loaded models.
        screen: The saved screen.
    """
    reading, tally = replay(screen, engine, MATCHER, PriceBook())
    assert [reward.item and reward.item.name for reward in reading.rewards] == screen.names
    assert tally.layout_right


def test_menu_is_not_a_reward_screen(engine: OcrEngine) -> None:
    """Menu text where the titles would be gives no rewards, even though it fits the layout.

    Args:
        engine: The loaded models.
    """
    window = Window(1920, 1080)
    picture = Image.new("RGB", window, (28, 26, 40))
    draw = ImageDraw.Draw(picture)
    for index, text in enumerate(("Star Chart", "Arsenal", "Foundry", "Market")):
        draw.text((slot_center(Layout(1.0, 4), index, window), 540 - BOTTOM_LINE), text, "white", ImageFont.load_default(20), "mm")
    reading, _ = replay(Screen("menu", picture, 1.0, []), engine, MATCHER, PriceBook())
    assert reading.layout is not None
    assert reading.rewards == []


@pytest.mark.parametrize(("boxes", "half_width"), [([(10, 60)], 66), ([(-80, -40), (-30, 20), (30, 70)], 86)])
def test_crop_is_even(boxes: list[tuple[int, int]], half_width: int) -> None:
    """A crop covers every word and stays centered on the card, even when only half of a title was found.

    Args:
        boxes: Left and right edge of each text box, measured from the card's center.
        half_width: How far the crop should go to each side, in pixels.
    """
    # Only the card's center column is bright, so it has to end up in the middle of the crop.
    pixels = np.zeros((104, 980, 3), np.uint8)
    pixels[:, 489:491] = 255
    crop = crop_line(Strip(pixels, 0, 0), [Box(490 + left, 40, 490 + right, 60) for left, right in boxes], 490, 50.5, 1.0)
    grow = crop.shape[0] / 25
    assert crop.shape[1] == pytest.approx(2 * half_width * grow, abs=5)
    assert np.flatnonzero(crop[24, :, 0] > 100).mean() == pytest.approx(crop.shape[1] / 2, abs=3)
