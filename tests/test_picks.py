"""Check how the picked card is found, with corners cut from real screenshots."""

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from api.history.picks import corner_boxes
from api.history.picks import decide_pick
from api.history.picks import find_marked
from api.history.store import ASSUMED_BEST
from api.history.store import ASSUMED_LEFT
from api.history.store import SEEN

FIXTURES = sorted((Path(__file__).parent / "fixtures" / "corners").glob("*.json"))


@pytest.mark.parametrize("spec_file", FIXTURES, ids=lambda file: file.stem)
def test_mark_on_real_screens(spec_file: Path) -> None:
    """The mark is found at every HUD scale, and two marks at once mean that nothing is certain.

    Args:
        spec_file: The fixture's description, next to its picture.
    """
    spec = json.loads(spec_file.read_text(encoding="utf-8"))
    band = np.asarray(Image.open(spec_file.with_suffix(".png")).convert("RGB"))
    boxes = corner_boxes(spec["cards"], spec["scale"])
    assert find_marked(band, boxes) == spec["picked"]

    side, picked, other = boxes[0].right - boxes[0].left, *(boxes[index].left - boxes[0].left for index in (spec["picked"], spec["picked"] - 1))
    twice = band.copy()
    twice[:side, other : other + side] = band[:side, picked : picked + side]
    assert find_marked(twice, boxes) is None
    # A plain picture has no mark, however bright it is.
    assert find_marked(np.full_like(band, 255), boxes) is None


@pytest.mark.parametrize(
    ("last_seen", "always_in_view", "watched_s", "expected"),
    [
        (1, True, 9, (1, SEEN)),
        (1, False, 0.5, (1, SEEN)),
        (None, True, 2, (0, ASSUMED_LEFT)),
        (None, True, 1.9, (2, ASSUMED_BEST)),
        (None, False, 9, (2, ASSUMED_BEST)),
    ],
)
def test_decide_pick(last_seen: int | None, always_in_view: bool, watched_s: float, expected: tuple[int, str]) -> None:
    """A mark beats everything. Without one, the far left card needs a full look, or else the best card counts.

    Args:
        last_seen: The last card that had the mark.
        always_in_view: Whether every look could see all corners.
        watched_s: How long the cards were watched.
        expected: The pick and how it is known, when card 3 is the best one.
    """
    assert decide_pick(last_seen, always_in_view, watched_s, 2) == expected
