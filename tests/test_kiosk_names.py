"""Check how a name's lines are read again and remembered. The OCR models are replaced by answers from a list."""

import numpy as np

from api.catalog.catalog import load_bundled
from api.catalog.match import Matcher
from api.kiosk.names import LAST_LINE
from api.kiosk.names import LINE_STEP
from api.kiosk.names import NameReader
from api.kiosk.places import TILE
from api.kiosk.places import Grid
from api.ocr.engine import Line

MATCHER = Matcher(load_bundled())
SIDE = 240
GRID = Grid(20, 20, SIDE, 280, 284, 1, 1, 400, 20)
LOST = ["naros Prime", "Neuroptics", "Blueprint"]
RIGHT = ["Inaros Prime", "Neuroptics", "Blueprint"]


class FakeEngine:
    """Gives prepared answers in place of the OCR models."""

    def __init__(self, *answers: list[str]) -> None:
        """Prepare the answers.

        Args:
            answers: The lines of each reading, in order.
        """
        self.left = list(answers)

    def read_lines(self, pictures: list[np.ndarray]) -> list[Line]:
        """Give the next answer.

        Args:
            pictures: The lines to read.

        Returns:
            One line per picture.
        """
        texts = self.left.pop(0)
        assert len(texts) == len(pictures)
        return [Line(text, 0.99) for text in texts]


def draw() -> np.ndarray:
    """Draw one tile with a frame and three lines of bright strokes.

    Returns:
        The game's window.
    """
    pixels = np.full((420, 320, 3), 20, np.uint8)
    end = 20 + SIDE
    pixels[20:end, [20, end - 1]] = pixels[[20, end - 1], 20:end] = 90
    for line in range(3):
        middle = round(20 + (LAST_LINE - line * LINE_STEP) * SIDE / TILE)
        pixels[middle - 7 : middle + 7, 60 + 10 * line : 200 : 8] = 220
    return pixels


def test_the_second_look_completes_a_name() -> None:
    """A name with a lost letter is read once more, and after that it is known."""
    engine = FakeEngine(LOST, RIGHT)
    reader = NameReader(engine, MATCHER)
    assert [reader.read(draw(), GRID)[0].item.name for _ in range(2)] == ["Inaros Prime Neuroptics Blueprint"] * 2
    assert engine.left == []


def test_the_second_look_never_guesses() -> None:
    """A second reading that is only nearly right leaves the name unsure. It is not read a third time."""
    engine = FakeEngine(LOST, ["1naros Prime", "Neuroptics", "Blueprint"])
    reader = NameReader(engine, MATCHER)
    assert [(tile.item, tile.blank) for tile in (reader.read(draw(), GRID)[0], reader.read(draw(), GRID)[0])] == [(None, False)] * 2


def test_a_moving_list_leaves_nothing_unsure_behind() -> None:
    """While the list moves there is no time for a second look, so an unsure name is read anew at rest."""
    engine = FakeEngine(LOST, LOST, RIGHT)
    reader = NameReader(engine, MATCHER)
    assert reader.read(draw(), GRID, moving=True)[0].item is None
    assert len(engine.left) == 2
    assert reader.read(draw(), GRID)[0].item.name == "Inaros Prime Neuroptics Blueprint"
