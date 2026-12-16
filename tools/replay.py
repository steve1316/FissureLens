"""Read every saved reward screen and report what was right, what was wrong and how long it took.

Prices come from the database that `tools.build_prices` fills. With `--variants` each screen is also rearranged to show fewer rewards, then resized to
other window sizes and HUD scales. Exits with 1 if any wrong item was accepted, or if an untouched screen was not read perfectly.
With `--shot` it reads your own full screenshots instead, and only shows what it found.
Run: python -m tools.replay [--variants] [--db PATH] [--shot SHOT.png ...]
"""

import argparse
import itertools
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

import numpy as np
from PIL import Image

from api.catalog.catalog import load_bundled
from api.catalog.match import Matcher
from api.layout.fit import CARD_PITCH
from api.layout.fit import Window
from api.layout.fit import base_scale
from api.layout.fit import slot_offset
from api.layout.fit import strip_area
from api.ocr.engine import OcrEngine
from api.ocr.engine import Strip
from api.pipeline import Reading
from api.pipeline import read_rewards
from api.prices.book import PriceBook
from api.store.db import DB_NAME
from api.store.db import default_data_dir
from api.store.db import open_db
from tools.make_fixture import FIXTURE_DIR

WINDOWS = (Window(1280, 720), Window(1920, 1080), Window(2560, 1440), Window(3840, 2160), Window(3440, 1440))
HUD_SCALES = (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
# Replays always start from this guess, so the layout fit has to correct it.
HUD_GUESS = 1.0
# Plain dark color for the parts of a rearranged screen that the fixture does not cover.
BACKGROUND = (28, 26, 40)


class Screen(NamedTuple):
    """One reward screen to read."""

    # The fixture's name.
    label: str
    # The whole game window. Only the title strip has content.
    picture: Image.Image
    # The HUD scale it really has.
    hud: float
    # The rewards on it, left to right.
    names: list[str]


class Tally(NamedTuple):
    """The result of reading one screen."""

    titles: int
    right: int
    # Items that were accepted but are not there.
    wrong: int
    # Whether the number of cards and their size were right.
    layout_right: bool
    milliseconds: float

    @property
    def perfect(self) -> bool:
        """Whether every title was read right."""
        return self.right == self.titles and not self.wrong


def load_screens() -> list[Screen]:
    """Load every fixture.

    Returns:
        The screens, sorted by name.
    """
    screens = []
    for spec_file in sorted(FIXTURE_DIR.glob("*.json")):
        spec = json.loads(spec_file.read_text(encoding="utf-8"))
        picture = Image.new("RGB", tuple(spec["window"]), BACKGROUND)
        picture.paste(Image.open(spec_file.with_suffix(".png")), tuple(spec["origin"]))
        screens.append(Screen(spec_file.stem, picture, spec["hud"], spec["names"]))
    return screens


def center_on_background(picture: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Put a picture in the middle of a plain dark window.

    Args:
        picture: The picture.
        size: The window's width and height.

    Returns:
        The whole window.
    """
    window = Image.new("RGB", size, BACKGROUND)
    window.paste(picture, ((size[0] - picture.width) // 2, (size[1] - picture.height) // 2))
    return window


def resize_window(screen: Screen, window: Window) -> Screen:
    """Show a screen in a window of another size, the way the game would.

    Args:
        screen: The screen to change.
        window: The new window size.

    Returns:
        The resized screen. In a wider window it is centered.
    """
    grow = base_scale(window) / base_scale(Window(*screen.picture.size))
    resized = screen.picture.resize((round(screen.picture.width * grow), round(screen.picture.height * grow)), Image.Resampling.LANCZOS)
    return screen._replace(picture=center_on_background(resized, window))


def rearrange(screen: Screen, count: int, hud: float) -> Screen:
    """Show only some of a screen's rewards, at another HUD scale.

    Args:
        screen: The screen to change.
        count: How many rewards to keep. One keeps the longest name, and more keeps them from the left.
        hud: The new HUD scale.

    Returns:
        The changed screen.
    """
    kept = [max(range(len(screen.names)), key=lambda index: len(screen.names[index]))] if count == 1 else list(range(count))
    width, height = screen.picture.size
    scale = base_scale(Window(width, height)) * screen.hud
    cards = Image.new("RGB", screen.picture.size, BACKGROUND)
    for place, index in enumerate(kept):
        source, target = (int(width / 2 + (slot_offset(*slot) - CARD_PITCH / 2) * scale) for slot in ((index, len(screen.names)), (place, count)))
        cards.paste(screen.picture.crop((source, 0, source + int(CARD_PITCH * scale), height)), (target, 0))
    shrink = hud / screen.hud
    resized = cards.resize((int(width * shrink), int(height * shrink)), Image.Resampling.LANCZOS)
    return Screen(screen.label, center_on_background(resized, screen.picture.size), hud, [screen.names[index] for index in kept])


def replay(screen: Screen, engine: OcrEngine, matcher: Matcher, book: PriceBook) -> tuple[Reading, Tally]:
    """Read one screen and compare it with what is really there.

    Args:
        screen: The screen to read.
        engine: The loaded OCR models.
        matcher: The list of possible rewards.
        book: Every known price.

    Returns:
        What was read, and how good it was.
    """
    window = Window(*screen.picture.size)
    area = strip_area(window)
    strip = Strip(np.asarray(screen.picture.crop(tuple(area)))[:, :, ::-1], int(area.left), int(area.top))
    started = time.perf_counter()
    reading = read_rewards(strip, window, HUD_GUESS, engine, matcher, book)
    milliseconds = (time.perf_counter() - started) * 1000

    found = [reward.item and reward.item.name for reward in reading.rewards]
    if len(found) == len(screen.names):
        right = sum(name == wanted for name, wanted in zip(found, screen.names, strict=True))
        wrong = sum(name is not None and name != wanted for name, wanted in zip(found, screen.names, strict=True))
    else:
        right, wrong = 0, sum(name is not None and name not in screen.names for name in found)
    layout = reading.layout
    layout_right = layout is not None and layout.count == len(screen.names) and abs(layout.scale / base_scale(window) / screen.hud - 1) < 0.04
    return reading, Tally(len(screen.names), right, wrong, layout_right, milliseconds)


def print_reading(label: str, reading: Reading, milliseconds: float) -> None:
    """Show what was read from one screen.

    Args:
        label: The screen's name.
        reading: What was read.
        milliseconds: How long it took.
    """
    print(f"{label}: {reading.layout}, {milliseconds:.0f} ms")
    for reward in reading.rewards:
        price = reward.price
        value = f"{price.platinum:g} platinum {price.kind}, {price.volume} copies{' (thin)' if price.thin else ''}, {(time.time() - price.fetched_at) / 3600:.1f} h old" if price else "no price"
        print(f"  {reward.item.name if reward.item else 'unsure':<36} {reward.score:5.1f}  {value}")


def describe(label: str, tallies: list[Tally]) -> str:
    """Sum up several results in one line.

    Args:
        label: What the results have in common.
        tallies: The results.

    Returns:
        The line to print.
    """
    titles, right, wrong = sum(tally.titles for tally in tallies), sum(tally.right for tally in tallies), sum(tally.wrong for tally in tallies)
    layouts = sum(tally.layout_right for tally in tallies)
    times = [tally.milliseconds for tally in tallies]
    return f"{label:<18} {right} of {titles} titles right, {wrong} wrong items, {layouts} of {len(tallies)} layouts right, median {statistics.median(times):.0f} ms, worst {max(times):.0f} ms"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Read every saved reward screen and check the results.")
    parser.add_argument("--variants", action="store_true", help="also read every screen with fewer rewards, in other window sizes and at other HUD scales")
    parser.add_argument("--db", type=Path, default=default_data_dir() / DB_NAME, help="database that holds the prices")
    parser.add_argument("--shot", type=Path, nargs="+", help="full screenshots of the game window to read instead of the saved screens")
    args = parser.parse_args()

    db = open_db(args.db)
    book = PriceBook.load(db)
    db.close()
    matcher, engine = Matcher(load_bundled()), OcrEngine()
    engine.warm_up()

    if args.shot:
        for path in args.shot:
            # There is nothing to compare with, so only the reading and its time matter.
            reading, tally = replay(Screen(path.name, Image.open(path).convert("RGB"), HUD_GUESS, []), engine, matcher, book)
            print_reading(path.name, reading, tally.milliseconds)
            if not reading.rewards:
                print("  no rewards found")
        sys.exit(0)

    results = []
    for screen in load_screens():
        reading, tally = replay(screen, engine, matcher, book)
        results.append(tally)
        print_reading(screen.label, reading, tally.milliseconds)
    print(describe("Untouched", results))
    failed = not all(tally.perfect for tally in results)

    if args.variants:
        groups = defaultdict(list)
        for screen, window in itertools.product(load_screens(), WINDOWS):
            resized = resize_window(screen, window)
            for hud, count in itertools.product(HUD_SCALES, range(1, len(screen.names) + 1)):
                variant = rearrange(resized, count, hud)
                reading, tally = replay(variant, engine, matcher, book)
                groups["720p" if window.height == 720 else "1080p and up", hud].append(tally)
                if not tally.perfect:
                    print(f"  missed: {screen.label} {window.width}x{window.height} HUD {hud:.0%} count {count}: {[reward.item and reward.item.name for reward in reading.rewards]}")
        for (size, hud), tallies in sorted(groups.items()):
            print(describe(f"{size} {hud:.0%}", tallies))
        everything = [tally for tallies in groups.values() for tally in tallies]
        print(describe("All variants", everything))
        failed = failed or any(tally.wrong for tally in everything)
    sys.exit(1 if failed else 0)
