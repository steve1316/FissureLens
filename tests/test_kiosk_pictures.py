"""Check finding, reading and following the Ducat Kiosk on pictures from the game.

Everything but the title, the tiles' edges, the names and the sell list is blacked out in them.
"""

import json
import threading
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from queue import Empty
from queue import Queue

import cv2
import numpy as np
import pytest

import api.kiosk.runner
import api.kiosk.sell_list_watch
from api.capture.window import GameWindow
from api.catalog.catalog import load_bundled
from api.catalog.match import Matcher
from api.kiosk.names import NameReader
from api.kiosk.names import TileRead
from api.kiosk.places import Kiosk
from api.kiosk.places import find_kiosk
from api.kiosk.runner import Runner
from api.kiosk.sell_list_watch import SellListReader
from api.kiosk.session import Session
from api.kiosk.watch import Watcher
from api.layout.fit import Window
from api.layout.fit import base_scale
from api.ocr.engine import Line
from api.ocr.engine import OcrEngine
from api.prices.book import Price
from api.prices.book import PriceBook
from api.store.db import open_db
from api.store.settings import KIOSK_LIMITS

PICTURES = Path(__file__).parent / "fixtures" / "kiosk"
WHOLE = ["hud100", "hud90", "hud80", "small_window"]
MATCHER = Matcher(load_bundled())
# How long to wait for the kiosk's threads before calling the test failed.
LIMIT_S = 15
# How long the made-up list scrolls. Long enough for several looks.
SCROLL_S = 0.6


@pytest.fixture(scope="module")
def engine() -> OcrEngine:
    """Load the OCR models once.

    Returns:
        The engine.
    """
    engine = OcrEngine()
    engine.warm_up()
    return engine


def load(name: str) -> np.ndarray:
    """Load a picture.

    Args:
        name: Its name without the ending.

    Returns:
        The game's window.
    """
    return cv2.imread(str(next(path for path in PICTURES.glob(f"{name}.*") if path.suffix != ".json")))


def expect(name: str) -> dict:
    """Load what a picture says.

    Args:
        name: The picture's name.

    Returns:
        The HUD scale, the names by row, and for a whole picture also the total and the rows of the sell list.
    """
    return json.loads((PICTURES / f"{name}.json").read_text())


def find(engine: OcrEngine, pixels: np.ndarray, hud: float = 1.0) -> Kiosk | None:
    """Find the kiosk.

    Args:
        engine: The OCR models.
        pixels: The game's window.
        hud: The HUD scale that the game's settings claim.

    Returns:
        The kiosk, or `None`.
    """
    return find_kiosk(engine, pixels, Window(pixels.shape[1], pixels.shape[0]), hud)


def name_rows(tiles: list[TileRead], columns: int) -> list[list[str | None]]:
    """Put the names that were read in rows.

    Args:
        tiles: The tiles, row by row.
        columns: How many there are in a row.

    Returns:
        The names, and `None` for a tile without one.
    """
    names = [tile.item and tile.item.name for tile in tiles]
    return [names[at : at + columns] for at in range(0, len(names), columns)]


@pytest.mark.parametrize("claimed", [0.7, 1.0])
@pytest.mark.parametrize("name", WHOLE)
def test_every_picture_is_read_right(engine: OcrEngine, name: str, claimed: float) -> None:
    """Every name is right at every HUD scale, also when the saved scale is wrong. The row that is cut off at the bottom gives nothing.

    Args:
        engine: The OCR models.
        name: The picture.
        claimed: The HUD scale from the game's settings.
    """
    pixels, expected = load(name), expect(name)
    kiosk = find(engine, pixels, claimed)
    assert kiosk and kiosk.grid
    assert kiosk.scale / base_scale(Window(pixels.shape[1], pixels.shape[0])) == pytest.approx(expected["hud"], abs=0.02)
    assert name_rows(NameReader(engine, MATCHER).read(pixels, kiosk.grid), kiosk.grid.columns) == expected["names"]


@pytest.mark.parametrize("name", WHOLE)
def test_the_sell_list_is_read_right(engine: OcrEngine, name: str) -> None:
    """Every row has its count, its part and its ducats, and the total is the game's.

    Args:
        engine: The OCR models.
        name: The picture.
    """
    pixels, expected = load(name), expect(name)
    kiosk = find(engine, pixels)
    assert kiosk
    reader = SellListReader(engine, threading.Lock(), MATCHER)
    left, top, width, height = reader.find_box(kiosk)
    box = np.ascontiguousarray(pixels[top : top + height, left : left + width])
    seen = reader.look(box, kiosk)
    assert reader.read_total(box, seen, kiosk) == expected["total"]
    assert [[row.count, row.item and row.item.name, row.ducats] for row in reader.read_rows(box, seen, kiosk) or []] == expected["sell_list"]


def test_another_number_of_copies_is_not_remembered(engine: OcrEngine) -> None:
    """`2 X` and `3 X` in front of a long name look nearly the same, and so do two totals. The game's numbers show when the memory is wrong.

    Args:
        engine: The OCR models.
    """
    pixels = load("hud100")
    kiosk = find(engine, pixels)
    assert kiosk
    reader = SellListReader(engine, threading.Lock(), MATCHER)
    left, top, width, height = reader.find_box(kiosk)
    box = np.ascontiguousarray(pixels[top : top + height, left : left + width])
    seen = reader.look(box, kiosk)
    reader._memory.add("name", seen.names[14], Line("3 X Sevagoth Prime Chassis Blueprint", 0.99))
    reader._memory.add("total", seen.total, Line("2,485", 0.99))
    row = (reader.read_rows(box, seen, kiosk) or [])[14]
    assert (row.count, row.item and row.item.name, row.ducats) == (2, "Sevagoth Prime Chassis Blueprint", 200)
    assert reader.read_total(box, seen, kiosk) == 2495


def test_a_closed_game_pauses_the_session(engine: OcrEngine) -> None:
    """A game that crashed sends no closing line. The pause lets time end the session, or price downloads would wait forever.

    Args:
        engine: The OCR models.
    """
    session, seen = Session(), Queue()
    session.start()
    runner = Runner(engine, threading.Lock(), MATCHER, PriceBook(), lambda _: None, seen.put)
    thread = threading.Thread(target=runner.run, args=(session, lambda: None, lambda: 1.0, lambda: KIOSK_LIMITS, lambda: None), daemon=True)
    thread.start()
    try:
        assert seen.get(timeout=LIMIT_S) is False
    finally:
        session.close()
        thread.join(LIMIT_S)


def test_the_amount_dialog_is_not_the_kiosk(engine: OcrEngine) -> None:
    """The dialog dims the kiosk behind it, and no price may lie over it.

    Args:
        engine: The OCR models.
    """
    assert find(engine, load("dialog")) is None


def test_covered_tiles_are_blank(engine: OcrEngine) -> None:
    """The tooltip's own text is a part's name, and it must not count as the name of the tiles below it.

    Args:
        engine: The OCR models.
    """
    pixels = load("tooltip")
    kiosk = find(engine, pixels)
    assert kiosk and kiosk.grid
    tiles = NameReader(engine, MATCHER).read(pixels, kiosk.grid)
    assert [(tile.row, tile.column) for tile in tiles if tile.blank] == [(1, 2), (1, 3)]
    assert name_rows(tiles, kiosk.grid.columns) == expect("tooltip")["names"]


def test_the_end_of_the_list(engine: OcrEngine) -> None:
    """The end of the list rests a few pixels off, so its first row is cut at the top. Its names and prices still fit.

    Args:
        engine: The OCR models.
    """
    pixels = load("hud90")
    kiosk = find(engine, pixels)
    assert kiosk and kiosk.grid
    at = slice(round(kiosk.grid.list_top), round(kiosk.grid.bottom))
    pixels[at, :1880] = np.roll(pixels[at, :1880], -8, axis=0)
    moved = find(engine, pixels)
    assert moved and moved.grid
    assert moved.grid.top == pytest.approx(kiosk.grid.top - 8, abs=2)
    assert name_rows(NameReader(engine, MATCHER).read(pixels, moved.grid), moved.grid.columns) == expect("hud90")["names"]


def test_a_lost_letter_gets_a_second_look(engine: OcrEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    """The I of Inaros touches a bright helmet, and the first look loses it. The second look finds it, and the memory keeps the better line.

    Args:
        engine: The OCR models.
        monkeypatch: Takes the second look away.
    """
    pixels = load("hud90")
    kiosk = find(engine, pixels)
    assert kiosk and kiosk.grid
    reader = NameReader(engine, MATCHER)
    inaros = 2 * kiosk.grid.columns
    assert [reader.read(pixels, kiosk.grid)[inaros].item.name for _ in range(2)] == ["Inaros Prime Neuroptics Blueprint"] * 2
    assert reader.read_count == 0
    monkeypatch.setattr(NameReader, "_read_again", lambda *_: None)
    assert NameReader(engine, MATCHER).read(pixels, kiosk.grid)[inaros].item is None


def test_a_small_scroll_is_seen(engine: OcrEngine) -> None:
    """Three pixels are enough to notice that the list began to move, so the prices go before they lie in the wrong place.

    Args:
        engine: The OCR models.
    """
    pixels = load("hud100")
    kiosk = find(engine, pixels)
    assert kiosk and kiosk.grid
    watcher = Watcher(kiosk.grid)
    watcher.remember(pixels)
    game = GameWindow(1, 0, 0, pixels.shape[1], pixels.shape[0])
    for moved, wide in ((0, False), (3, True)):
        screen = np.roll(pixels, -moved, axis=0)
        looks = [watcher.look(lambda left, top, width, height, screen=screen: screen[top : top + height, left : left + width], game) for _ in range(kiosk.grid.rows)]
        assert [look.wide for look in looks] == [wide] * kiosk.grid.rows


class Screen:
    """Stands in for the screen: a kiosk that can scroll and that another window can cover."""

    def __init__(self) -> None:
        """Start with the list at rest."""
        self.pixels = load("hud100")
        # The tiles' part of the picture, which is what scrolls.
        self.scrolls = (slice(266, 1308), slice(0, 1800))
        self.rest = 0
        self.spinning = False
        self.covered = False
        # How many copies were taken, and how many of them while another window covered the game.
        self.copies = 0
        self.covered_copies = 0

    def grab(self, left: int, top: int, width: int, height: int) -> np.ndarray:
        """Copy a part of the screen. While the list spins, no two copies show it at the same place.

        Args:
            left: Left edge.
            top: Top edge.
            width: Width in pixels.
            height: Height in pixels.

        Returns:
            The copy.
        """
        self.copies += 1
        self.covered_copies += self.covered
        pixels = self.pixels
        moved = self.copies * 37 if self.spinning else self.rest
        if moved:
            pixels = pixels.copy()
            pixels[self.scrolls] = np.roll(pixels[self.scrolls], -moved, axis=0)
        return np.ascontiguousarray(pixels[top : top + height, left : left + width])


def wait_for(events: Queue[dict], is_it: Callable[[dict], bool]) -> dict:
    """Wait for an event and drop the ones before it.

    Args:
        events: The sent events.
        is_it: Whether an event is the one.

    Returns:
        The event.
    """
    end = time.monotonic() + LIMIT_S
    while True:
        event = events.get(timeout=max(0.01, end - time.monotonic()))
        if is_it(event):
            return event


def test_prices_follow_the_list(engine: OcrEngine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The whole way through the threads: prices show at rest, go while the list moves, come back at the new places, and go under a window.

    Args:
        engine: The OCR models.
        monkeypatch: Replaces the screen.
        tmp_path: A new folder from pytest.
    """
    screen, events, book, session = Screen(), Queue(), PriceBook(), Session()
    for module in (api.kiosk.runner, api.kiosk.sell_list_watch):
        monkeypatch.setattr(module, "grab_screen", screen.grab)
        monkeypatch.setattr(module, "is_hidden", lambda *_: screen.covered)
    with closing(open_db(tmp_path / "test.db")) as db:
        book.put(db, {item.name: Price("sold", 12, 50, time.time()) for item in load_bundled()})
    session.start()

    def see(recognized: bool) -> None:
        """Do what the service does when the kiosk comes into sight or leaves it.

        Args:
            recognized: Whether it can be seen.
        """
        if session.seen(recognized, time.monotonic()):
            events.put({"type": "seen", "recognized": recognized})

    runner = Runner(engine, threading.Lock(), MATCHER, book, events.put, see)
    game = GameWindow(1, 0, 0, 2560, 1440)
    thread = threading.Thread(target=runner.run, args=(session, lambda: game, lambda: 1.0, lambda: KIOSK_LIMITS, lambda: None), daemon=True)
    thread.start()
    try:
        first = wait_for(events, lambda event: event["type"] == "kiosk_read" and len(event["chips"]) == 18 and event["total"] is not None)
        assert {(chip["platinum"], chip["note"], chip["amber"]) for chip in first["chips"]} == {(12, None, False)}
        assert len(first["sell_list"]) == 16

        screen.spinning = True
        wait_for(events, lambda event: event["type"] == "kiosk_hidden" and event["part"] == "grid")
        time.sleep(SCROLL_S)
        while True:
            try:
                assert not events.get_nowait().get("chips"), "prices showed while the list moved"
            except Empty:
                break
        # The list comes to rest half a row further.
        screen.rest, screen.spinning = 100, False
        back = wait_for(events, lambda event: event["type"] == "kiosk_read" and len(event["chips"]) >= 12)
        assert back["chips"][0]["top"] != pytest.approx(first["chips"][0]["top"], abs=20)

        screen.covered = True
        assert wait_for(events, lambda event: event["type"] == "seen")["recognized"] is False
        time.sleep(SCROLL_S)
        # One copy can already be on its way when the other window comes.
        assert screen.covered_copies <= 2
        screen.covered = False
        wait_for(events, lambda event: event["type"] == "kiosk_read" and len(event["chips"]) >= 12)
    finally:
        session.close()
        thread.join(LIMIT_S)
    assert not thread.is_alive()
