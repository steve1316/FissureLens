"""Check how the service joins the trigger, the reader and the price worker. No window, game or network is involved."""

import threading
from contextlib import closing
from pathlib import Path
from queue import Queue
from types import SimpleNamespace

import httpx
import pytest

import api.prices.worker
import api.service
from api.capture.window import GameWindow
from api.catalog.catalog import Item
from api.catalog.catalog import load_bundled
from api.client import create_client
from api.events import make_area
from api.layout.config import GameConfig
from api.layout.fit import Layout
from api.pipeline import Reading
from api.pipeline import Reward
from api.prices.book import PriceBook
from api.service import LOG
from api.service import RESIZE
from api.service import STREAM
from api.service import MeasuredHud
from api.service import Service
from api.store.db import DB_NAME
from api.store.db import open_db
from api.store.settings import DUCATS
from api.store.settings import KIOSK_LIMITS
from api.store.settings import Settings
from api.store.settings import load_settings
from api.trigger.lines import Signal

# How long to wait for another thread before calling the test failed.
LIMIT_S = 5
GAME = GameWindow(1, 0, 0, 1920, 1080)


@pytest.fixture
def events() -> Queue[dict]:
    """Give each test its own list of sent events.

    Returns:
        The queue that the service sends to.
    """
    return Queue()


@pytest.fixture
def service(events: Queue[dict], tmp_path: Path) -> Service:
    """Make a service whose threads are not started.

    Args:
        events: Where its events go.
        tmp_path: A new folder from pytest.

    Returns:
        The service.
    """
    return Service(tmp_path, load_bundled(), PriceBook(), Settings(), events.put)


def next_event(events: Queue[dict]) -> dict:
    """Wait for the next event that is not just the status.

    Args:
        events: The sent events.

    Returns:
        The event.
    """
    while (event := events.get(timeout=LIMIT_S))["type"] == "status":
        pass
    return event


def test_new_read_cancels_old(service: Service, events: Queue[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    """When a second read is asked for during the first one, only the second one answers.

    Args:
        service: The service.
        events: The sent events.
        monkeypatch: Replaces the game, the screen and the OCR.
    """
    reading, go_on = threading.Event(), threading.Event()

    def read(*_: object) -> Reading:
        """Read `old` until the test lets go, then `new`.

        Returns:
            One reward.
        """
        name = "new" if go_on.is_set() else "old"
        reading.set()
        assert go_on.wait(LIMIT_S)
        return Reading(Layout(1, 1), [Reward(0, Item(name, name, name, 0, False), 100, None)])

    monkeypatch.setattr(api.service, "OcrEngine", lambda: SimpleNamespace(warm_up=lambda: None))
    monkeypatch.setattr(api.service, "find_game", lambda _: GAME)
    monkeypatch.setattr(api.service, "grab_strip", lambda _: None)
    monkeypatch.setattr(api.service, "read_rewards", read)
    threading.Thread(target=service._read_jobs, daemon=True).start()

    service._on_signal(STREAM, Signal.GOT)
    assert reading.wait(LIMIT_S)
    service._on_signal(STREAM, Signal.GOT)
    # The hotkey has nothing to add while a read is running.
    job = service._job
    service.read_now()
    assert service._job is job
    go_on.set()
    assert next_event(events)["type"] == "screen_opened"
    assert [card["name"] for card in next_event(events)["cards"]] == ["new"]
    assert events.get(timeout=LIMIT_S)["type"] == "status"


def test_a_new_window_hears_about_an_open_screen(service: Service) -> None:
    """A window that connects before the rewards are read knows that a screen is open, so no update starts then.

    Args:
        service: The service.
    """
    assert [event["type"] for event in service.snapshot()] == ["settings", "status"]
    service._on_signal(STREAM, Signal.GOT)
    assert [event["type"] for event in service.snapshot()] == ["settings", "status", "screen_opened"]


def test_silent_stream_uses_log(service: Service, events: Queue[dict]) -> None:
    """The log file takes over when the stream misses a line, and is ignored when it only repeats one.

    Args:
        service: The service.
        events: The sent events.
    """
    service._stream.owned = True
    service._on_signal(STREAM, Signal.GOT)
    job = service._job
    service._on_signal(LOG, Signal.GOT)
    assert service._job is job
    assert "stream_silent" not in service.snapshot()[1]["problems"]

    service._on_signal(LOG, Signal.GOT)
    assert (service._job.source, service._job is job) == (LOG, False)
    assert "stream_silent" in service.snapshot()[1]["problems"]


@pytest.mark.parametrize(("opened", "closed"), [(Signal.OPEN, Signal.CLOSE), (Signal.KIOSK_OPEN, Signal.HUD_OFF)])
def test_no_request_while_open(service: Service, monkeypatch: pytest.MonkeyPatch, opened: Signal, closed: Signal) -> None:
    """The price worker holds every request back until the reward screen or the kiosk has closed.

    Args:
        service: The service.
        monkeypatch: Replaces the network and the waiting.
        opened: The line that opens the screen.
        closed: The line that closes it.
    """
    open_during, waits = [], []

    def answer(_: httpx.Request) -> httpx.Response:
        """Note whether a screen is open during a request, and fail it.

        Returns:
            An error page.
        """
        open_during.append(service._screen.is_open or service._kiosk.is_open)
        return httpx.Response(500)

    def sleep(seconds: float) -> None:
        """Close the screen at the third wait.

        Args:
            seconds: How long the client wanted to wait.
        """
        waits.append(seconds)
        if len(waits) == 3:
            service._on_signal(STREAM, closed)

    service._reader_broken = True
    monkeypatch.setattr(api.prices.worker, "create_client", lambda should_pause: create_client(httpx.MockTransport(answer), sleep=sleep, should_pause=should_pause))
    service._on_signal(STREAM, opened)
    service._prices._refresh()
    assert len(waits) >= 3
    assert open_during and not any(open_during)


def test_settings_are_saved_and_sent_first(service: Service, events: Queue[dict], tmp_path: Path) -> None:
    """A change is on the disk and in every window, and a new window gets it before any prices.

    Args:
        service: The service.
        events: The sent events.
        tmp_path: The service's data folder.
    """
    chosen = Settings(DUCATS, {"any": 1}, "Ctrl+F7", True)
    # The editor and the setup save on their own, and neither undoes the other.
    service.save_settings({"hotkey": "Ctrl+F7", "setup_done": True})
    service.save_settings({"best_rule": DUCATS, "overlay": {"any": 1}})
    expected = {"type": "settings", **chosen._asdict()}
    assert events.get_nowait()["hotkey"] == "Ctrl+F7"
    assert events.get_nowait() == expected
    with closing(open_db(tmp_path / DB_NAME)) as db:
        assert load_settings(db) == chosen

    service._shown = {"type": "rewards_read"}
    assert [event["type"] for event in service.snapshot()] == ["settings", "status", "rewards_read"]
    assert service.snapshot()[0] == expected


def test_sample_never_replaces_real_prices(service: Service, events: Queue[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    """Samples need the game, and they stay away from an open reward screen.

    Args:
        service: The service.
        events: The sent events.
        monkeypatch: Replaces the game.
    """
    monkeypatch.setattr(api.service, "find_game", lambda _: None)
    assert not service.show_sample(4)
    monkeypatch.setattr(api.service, "find_game", lambda _: GAME)
    assert service.show_sample(4)
    assert events.get_nowait()["type"] == "sample"
    service._on_signal(STREAM, Signal.OPEN)
    assert not service.show_sample(4)


def test_prices_follow_the_window(service: Service, events: Queue[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    """Prices move along with the game. A new size takes them away and reads again, and a minimized game only takes them away.

    Args:
        service: The service.
        events: The sent events.
        monkeypatch: Replaces the game.
    """
    service._on_signal(STREAM, Signal.OPEN)
    events.get_nowait()
    service._shown = {"type": "rewards_read", "window": make_area(GAME)}
    service._shown_area = make_area(GAME)
    game = GAME

    def follow(now_at: GameWindow | None) -> list[str]:
        """Change the game's window and let the service notice.

        Args:
            now_at: The new window, or `None` when it is minimized.

        Returns:
            The types of the events that were sent.
        """
        nonlocal game
        game = now_at
        service._follow_game(0)
        return [events.get_nowait()["type"] for _ in range(events.qsize())]

    monkeypatch.setattr(api.service, "find_game", lambda _: game)
    assert follow(GAME) == []
    assert follow(GAME._replace(left=50)) == ["rewards_read"]
    assert service._shown["window"]["left"] == 50
    assert (follow(None), service._job) == (["screen_opened"], None)
    assert (follow(GAME._replace(width=1280, height=720)), service._job.source) == (["screen_opened"], RESIZE)


@pytest.mark.parametrize(
    ("measured", "expected"),
    [
        (None, 1.0),
        (MeasuredHud(0.7, 200), 0.7),
        (MeasuredHud(0.7, 50), 1.0),
        (MeasuredHud(0.99, 200), 1.0),
    ],
)
def test_newest_hud_scale_wins(service: Service, measured: MeasuredHud | None, expected: float) -> None:
    """The game saves a new HUD scale late. A screen that was read since knows better, unless it is only off by a rounding.

    Args:
        service: The service.
        measured: What the last reward screen had.
        expected: The scale to believe, when the file says 1.0 and was saved at 100.
    """
    service._config, service._measured = GameConfig(1.0, None, 100), measured
    assert service.snapshot()[1]["hud_scale"] == expected


@pytest.mark.parametrize(
    ("framed", "saved", "expected", "fullscreen"),
    [
        (True, "MODE_FULLSCREEN", "MODE_WINDOWED", False),
        (False, "MODE_FULLSCREEN", "MODE_FULLSCREEN", True),
        (False, None, None, False),
    ],
)
def test_window_mode_is_never_guessed(service: Service, framed: bool, saved: str | None, expected: str | None, fullscreen: bool) -> None:
    """A title bar proves a windowed game. Without one only the game's file counts, and it can be silent.

    Args:
        service: The service.
        framed: Whether the game has a title bar.
        saved: The mode in the game's file.
        expected: The mode to report.
        fullscreen: Whether the player is warned about fullscreen mode.
    """
    service._game, service._config = GAME._replace(framed=framed), GameConfig(1.0, saved, 0)
    status = service.snapshot()[1]
    assert (status["window_mode"], "fullscreen" in status["problems"]) == (expected, fullscreen)


def test_broken_reader_still_answers(service: Service, events: Queue[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    """When the OCR models do not load, the player hears so instead of waiting for nothing.

    Args:
        service: The service.
        events: The sent events.
        monkeypatch: Breaks the OCR and replaces the game.
    """
    monkeypatch.setattr(api.service, "OcrEngine", lambda: 1 / 0)
    monkeypatch.setattr(api.service, "find_game", lambda _: GAME)
    threading.Thread(target=service._read_jobs, daemon=True).start()
    service._on_signal(STREAM, Signal.GOT)
    assert next_event(events)["type"] == "screen_opened"
    assert next_event(events)["reason"] == "no_reader"
    assert "reader_broken" in events.get(timeout=LIMIT_S)["problems"]


def test_shown_counts_once(service: Service) -> None:
    """Prices that follow a moved window are shown again, and the first time stays.

    Args:
        service: The service.
    """
    service._shown = {"type": "rewards_read"}
    service._reads.appendleft({"shown_at": None})
    service.note_shown(0, False)
    first = service._reads[0]["shown_at"]
    service.note_shown(0, False)
    assert first and service._reads[0]["shown_at"] is first


def test_history_gets_every_screen(service: Service, events: Queue[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    """The recorder hears of prices, of prices over the corners and of the end of each screen, but not of a failed read.

    Args:
        service: The service.
        events: The sent events.
        monkeypatch: Replaces the recorder, the game, the screen and the OCR.
    """
    heard: Queue[tuple] = Queue()
    recorder = SimpleNamespace(
        totals=None,
        on_read=lambda event, pid, opened_at: heard.put(("read", event["screen"])),
        on_covered=lambda number: heard.put(("covered", number)),
        on_closed=lambda number: heard.put(("closed", number)),
    )
    reading = Reading(Layout(1, 1), [Reward(0, Item("new", "new", "new", 0, False), 100, None)])
    monkeypatch.setattr(service, "_recorder", recorder)
    monkeypatch.setattr(api.service, "OcrEngine", lambda: SimpleNamespace(warm_up=lambda: None))
    monkeypatch.setattr(api.service, "find_game", lambda _: GAME)
    monkeypatch.setattr(api.service, "grab_strip", lambda _: None)
    monkeypatch.setattr(api.service, "read_rewards", lambda *_: reading)
    threading.Thread(target=service._read_jobs, daemon=True).start()

    service._on_signal(STREAM, Signal.GOT)
    assert [heard.get(timeout=LIMIT_S) for _ in range(2)] == [("closed", 0), ("read", 1)]
    service.note_shown(1, False)
    service.note_shown(1, True)
    service.note_shown(9, True)
    service._on_signal(STREAM, Signal.CLOSE)
    assert [heard.get(timeout=LIMIT_S) for _ in range(2)] == [("covered", 1), ("closed", 1)]

    monkeypatch.setattr(api.service, "find_game", lambda _: None)
    service.read_now()
    while next_event(events)["type"] != "read_failed":
        pass
    assert [message for message in heard.queue if message[0] == "read"] == []


def test_a_reward_screen_ends_the_kiosk(service: Service, events: Queue[dict]) -> None:
    """The closing line can get lost. Rewards are short on time, so they win and the kiosk's prices go.

    Args:
        service: The service.
        events: The sent events.
    """
    # Without this the kiosk's thread would wait for the models.
    service._reader_broken = True
    service._on_signal(STREAM, Signal.KIOSK_OPEN)
    assert service._kiosk.is_open and events.empty()
    service._on_signal(STREAM, Signal.OPEN)
    assert (service._kiosk.is_open, next_event(events)) == (False, {"type": "kiosk_closed", "session": 1})
    # The kiosk's line has to wait for a reward screen that the game announced.
    service._on_signal(STREAM, Signal.KIOSK_OPEN)
    assert not service._kiosk.is_open


def test_the_kiosk_can_be_turned_off(service: Service, events: Queue[dict]) -> None:
    """Turning the prices off takes them away at once, and the game's lines do nothing from then on.

    Args:
        service: The service.
        events: The sent events.
    """
    service._reader_broken = True
    service._on_signal(STREAM, Signal.KIOSK_OPEN)
    service.save_settings({"kiosk_on": False})
    assert {event["type"] for event in (next_event(events), next_event(events))} == {"settings", "kiosk_closed"}
    service._on_signal(STREAM, Signal.KIOSK_OPEN)
    assert not service._kiosk.is_open


def test_every_limit_is_saved_on_its_own(service: Service) -> None:
    """Every ducat value has its own box, and a change in one never undoes another one or the defaults.

    Args:
        service: The service.
    """
    service.save_settings({"kiosk_limits": {45: 30}})
    service.save_settings({"kiosk_limits": {100: 40}})
    assert service.snapshot()[0]["kiosk_limits"] == {**KIOSK_LIMITS, 45: 30, 100: 40}
    assert Settings().kiosk_limits == KIOSK_LIMITS == {15: 5, 25: 5, 45: 10, 65: 10, 100: 20}


def test_a_late_read_of_an_old_visit_is_dropped(service: Service, events: Queue[dict]) -> None:
    """A thread can finish its read after the player left. Those prices must not show, and a window that connects late gets the ones on screen.

    Args:
        service: The service.
        events: The sent events.
    """
    service._reader_broken = True
    service._on_signal(STREAM, Signal.KIOSK_OPEN)
    read = {"type": "kiosk_read", "session": 1}
    service._send_kiosk(1, read)
    assert (next_event(events), service.snapshot()[-1]) == (read, read)
    service._on_signal(STREAM, Signal.HUD_OFF)
    assert next_event(events)["type"] == "kiosk_closed"
    service._send_kiosk(1, read)
    assert events.empty() and service.snapshot()[-1]["type"] == "status"


def test_old_kiosk_prices_go_before_the_rewards_show(service: Service, events: Queue[dict], monkeypatch: pytest.MonkeyPatch) -> None:
    """The overlay empties itself when a kiosk closes. Coming after the rewards, that would take the rewards away.

    Args:
        service: The service.
        events: The sent events.
        monkeypatch: Replaces the OCR.
    """
    event = {"type": "rewards_read", "screen": 1, "window": make_area(GAME), "cards": []}
    monkeypatch.setattr(api.service, "OcrEngine", lambda: SimpleNamespace(warm_up=lambda: None))
    monkeypatch.setattr(service, "_look_at_start", lambda _: None)
    monkeypatch.setattr(service, "_answer", lambda *_: (event, api.service.Outcome(None, None, 1, 0)))
    monkeypatch.setattr(service._recorder, "on_read", lambda *_: None)
    # A visit whose closing line got lost.
    service._kiosk.start()
    service._kiosk.seen(False, 0)
    threading.Thread(target=service._read_jobs, daemon=True).start()
    service.read_now()
    types = [next_event(events)["type"] for _ in range(3)]
    assert types == ["screen_opened", "kiosk_closed", "rewards_read"]
