"""Join the trigger, the reader, the prices and the history, and send what happens to the windows.

Five kinds of thread meet here. The two trigger sources say when a screen opens, the reader reads it, the price worker downloads, the recorder saves
the history, and a clock thread closes forgotten screens and sends the status. `_lock` guards everything they share. `src/lib/types.ts` repeats the
events, so change both together.
"""

import logging
import os
import sys
import threading
import time
from collections import Counter
from collections import deque
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

from api.capture.grab import grab_screen
from api.capture.grab import grab_strip
from api.capture.reader import HOTKEY_LIMIT_S
from api.capture.reader import SIGNAL_LIMIT_S
from api.capture.reader import Outcome
from api.capture.reader import read_until_stable
from api.capture.window import GameWindow
from api.capture.window import find_game
from api.capture.window import find_pointer
from api.capture.window import is_hidden
from api.catalog.catalog import Item
from api.catalog.match import Matcher
from api.events import make_area
from api.events import make_read_event
from api.history.history import History
from api.history.recorder import Recorder
from api.kiosk.places import find_kiosk
from api.kiosk.places import reads_title
from api.kiosk.runner import Runner
from api.kiosk.runner import grab_title
from api.kiosk.session import Session
from api.kiosk.session import Step
from api.layout.config import LOG_FILE
from api.layout.config import read_config
from api.layout.config import read_language
from api.layout.fit import CARD_PITCH
from api.layout.fit import Window
from api.layout.fit import base_scale
from api.layout.fit import strip_area
from api.ocr.engine import OcrEngine
from api.pictures import find_picture
from api.pipeline import read_rewards
from api.prices.book import PriceBook
from api.prices.worker import PriceWorker
from api.store import settings as store
from api.store.db import DB_NAME
from api.store.db import REHEARSAL_DB_NAME
from api.store.db import open_db
from api.store.settings import Settings
from api.trigger.debug_stream import DebugStream
from api.trigger.lines import KIOSK_SIGNALS
from api.trigger.lines import Signal
from api.trigger.log_tail import LogTail
from api.trigger.screen import Action
from api.trigger.screen import Screen

# How often to look for a screen that has been open for too long.
TICK_S = 0.5
# How often to read the game's settings again and send the status.
STATUS_S = 5

# What can start a read.
STREAM = "stream"
LOG = "log"
HOTKEY = "hotkey"
# The game's window changed while its prices were showing.
RESIZE = "resize"
# Time ran out.
CLOCK = "clock"
# What the screen shows.
SCREEN = "screen"
# The one look at the screen when the app has just started.
START = "start"
SETTINGS = "settings"

# A kiosk that the game announced and that is still not recognized after this long is worth a message.
KIOSK_LIMIT_S = 3
# With this set in the environment, the game's lines about the kiosk are ignored. It is for trying the hotkey on its own.
NO_KIOSK_LINES_ENV = "FISSURELENS_NO_KIOSK_LINES"
# How often the kiosk's thread looks whether the OCR models have loaded.
ENGINE_WAIT_S = 0.1

# How far the HUD scale measured on a reward screen may be from the saved one and still be the same. The measuring is rarely off by more than 0.01.
SAME_HUD = 0.025
# How many reads Checks lists. Its hint says "the last ten".
KEPT_READS = 10
# Windows 11 still calls itself version 10, and only its builds start here.
WINDOWS_11_BUILD = 22000

BUILD = sys.getwindowsversion().build
WINDOWS = f"Windows {11 if BUILD >= WINDOWS_11_BUILD else 10} (build {BUILD})"

log = logging.getLogger("fissurelens")


class Job(NamedTuple):
    """One screen to read."""

    # The screen's number.
    screen: int
    # What asked for it: `stream`, `log`, `hotkey` or `resize`.
    source: str
    # When it was asked for, on the `time.monotonic` clock.
    asked_at: float


class MeasuredHud(NamedTuple):
    """The HUD scale that a reward screen really had."""

    # 1.0 is 100%.
    scale: float
    # When the screen was read, as a Unix time.
    at: float


class Service:
    """Everything the sidecar does besides answering requests."""

    def __init__(self, data_dir: Path, items: list[Item], book: PriceBook, settings: Settings, send: Callable[[dict], None], title: str | None = None) -> None:
        """Set everything up without starting it.

        Args:
            data_dir: The folder for player data.
            items: The reward list to start with, until the price worker has a newer one.
            book: The saved prices.
            settings: What the player chose, as it was saved.
            send: Delivers an event to every open window. It is called from several threads.
            title: Use the window with this title as the game. Only the rehearsal does.
        """
        self._send = send
        self._title = title
        self._book = book
        self._data_dir = data_dir
        self._settings = settings
        # Keeps two saves apart without holding up a read while the disk is busy.
        self._save_lock = threading.Lock()
        self._lock = threading.RLock()
        self._screen = Screen()
        # The Ducat Kiosk. It is never open together with a reward screen.
        self._kiosk = Session()
        # Reads the kiosk of the running session. `None` between sessions and until the OCR models have loaded.
        self._runner: Runner | None = None
        # Whether the game has said that the running session's grid has its tiles.
        self._kiosk_filled = False
        # When the game announced the running session, or `None` when something else opened it or its kiosk was recognized once.
        self._kiosk_waits_since: float | None = None
        # What is on the kiosk now, for a window that connects late.
        self._kiosk_shown: dict | None = None
        # The OCR models, once the reader thread has loaded them. The reader and the kiosk share them, one at a time.
        self._engine: OcrEngine | None = None
        self._engine_lock = threading.Lock()
        # The last screen that the windows were told about.
        self._number = 0
        # When that screen opened, as a Unix time.
        self._opened_at = 0.0
        # The read that is waiting or running. Setting it to anything else cancels the running one.
        self._job: Job | None = None
        self._job_ready = threading.Condition(self._lock)
        # When the last read was asked for, to measure how long the player waited.
        self._asked_at = 0.0
        # The prices or the message that is on screen now, for a window that connects late.
        self._shown: dict | None = None
        # Where the game was when the windows were last told. `None` while it is minimized.
        self._shown_area: dict | None = None
        # The last reads, newest first. They are never saved.
        self._reads: deque[dict] = deque(maxlen=KEPT_READS)
        # Whether the OCR models could not be loaded.
        self._reader_broken = False
        # How many lines of each kind the stream has given us that the log file has not. The file repeats each one later.
        self._ahead: Counter[Signal] = Counter()
        # Whether the log file had rewards that the stream never sent, although it is ours.
        self._stream_silent = False
        self._game: GameWindow | None = None
        # Stays after the game is minimized, so that closing lines still count.
        self._pid: int | None = None
        self._config = read_config()
        # From the last reward screen that was read.
        self._measured: MeasuredHud | None = None
        self._language = read_language()
        self._set_items(items)
        self._stream = DebugStream(lambda: self._pid, lambda signal: self._on_signal(STREAM, signal))
        self._log_tail = LogTail(LOG_FILE, lambda signal: self._on_signal(LOG, signal))
        self._prices = PriceWorker(data_dir, book, lambda: self._screen.is_open or self._kiosk.is_open, self._set_items)
        # A rehearsal's rewards are not the player's.
        history_path = data_dir / (REHEARSAL_DB_NAME if title else DB_NAME)
        self._recorder = Recorder(history_path, title, self._tell_history)
        # What the server asks for the History window.
        self.history = History(history_path, self._recorder)

    def start(self) -> None:
        """Start every thread. They all end with the process."""
        self._look_at_game()
        for name, run in (("reader", self._read_jobs), ("clock", self._run_clock)):
            threading.Thread(target=run, name=name, daemon=True).start()
        self._stream.start()
        self._log_tail.start()
        self._prices.start()
        self._recorder.start()

    def stop(self) -> None:
        """Let go of the debug stream, so the next copy of the app can have it at once."""
        self._stream.stop()
        self._log_tail.stop()

    def read_now(self) -> None:
        """Read the screen because the player pressed the hotkey. A read that is already running will answer it."""
        with self._lock:
            if self._job:
                return
            now = time.monotonic()
            if self._kiosk.is_open and not self._kiosk.is_paused:
                self._act_kiosk(self._kiosk.start(), HOTKEY)
                return
            # At a kiosk that no line announced, the read itself finds out where it is.
            self._act(self._screen.hotkey(now), now, HOTKEY)

    def note_shown(self, screen: int, covers_pick: bool) -> None:
        """Log how long the player waited, and tell the recorder when it cannot see the pick.

        Args:
            screen: The number of the screen whose prices are now visible.
            covers_pick: Whether they lie over the corners that mark the pick.
        """
        with self._lock:
            if covers_pick and screen == self._number:
                self._recorder.on_covered(screen)
            # Prices that follow a moved window are shown again, and only the first time counts.
            if self._shown and screen == self._number and not self._reads[0]["shown_at"]:
                self._reads[0]["shown_at"] = time.time()
                log.info("Screen %d: shown after %d ms", screen, (time.monotonic() - self._asked_at) * 1000)
                self._send(self._status())

    def save_settings(self, changes: dict) -> None:
        """Save what the player chose, then tell every window. The best pick rule counts from the next read on.

        Args:
            changes: The new values by their name in `Settings`. Everything else stays as it is, because several windows save.
        """
        with self._save_lock:
            if "kiosk_limits" in changes:
                # Every limit has its own box, so only the one that changed is sent.
                changes = {**changes, "kiosk_limits": {**self._settings.kiosk_limits, **changes["kiosk_limits"]}}
            settings = self._settings._replace(**changes)
            with closing(open_db(self._data_dir / DB_NAME)) as db:
                store.save_settings(db, settings)
            with self._lock:
                turned_on = settings.kiosk_on and not self._settings.kiosk_on
                self._settings = settings
                self._send(self._describe_settings())
                if not settings.kiosk_on:
                    self._act_kiosk(self._kiosk.close(), SETTINGS)
            if turned_on and self._engine:
                # The player may stand at the kiosk already, and no line will say so again.
                threading.Thread(target=self._look_at_start, args=(self._engine,), name="kiosk look", daemon=True).start()

    def refresh_prices(self) -> None:
        """Download every price again, because the player does not want to wait until the old ones expire."""
        self._prices.refresh(self._names)
        with self._lock:
            self._send(self._status())

    def show_sample(self, count: int) -> bool:
        """Put sample prices on the game, unless a real reward screen is open.

        Args:
            count: How many rewards to pretend, 1 to 4.

        Returns:
            Whether the prices are on the game.
        """
        game = self._find_game()
        with self._lock:
            if self._screen.is_open or not game:
                return False
            self._send({"type": "sample", "count": count, "window": make_area(game), "scale": self._expected_scale(game)})
            return True

    def find_picture(self, name: str) -> Path | None:
        """Find one of the preview's pictures.

        Args:
            name: Its name, as the page sent it.

        Returns:
            The file, or `None` when it is unknown or not downloaded yet.
        """
        return find_picture(self._prices.pictures, name)

    def snapshot(self) -> list[dict]:
        """Get the events that bring a new window up to date.

        Returns:
            The settings, the status, whether a screen is open, then what is on it, if anything.
            The settings come first, so the prices are drawn right at once.
        """
        with self._lock:
            opened = [{"type": "screen_opened", "screen": self._number}] if self._screen.is_open else []
            shown = [event for event in (self._shown, self._kiosk_shown) if event]
            return [self._describe_settings(), self._status()] + opened + shown

    def _tell_history(self) -> None:
        """Tell the windows that the history has changed. The recorder calls it on its own thread."""
        with self._lock:
            self._send({"type": "history_changed"})
            self._send(self._status())

    def _set_items(self, items: list[Item]) -> None:
        """Switch to a new reward list.

        Args:
            items: The list.
        """
        self._names = [item.name for item in items if item.slug]
        self._matcher = Matcher(items)

    def _on_signal(self, source: str, signal: Signal) -> None:
        """Handle a line from the game, unless it is the log file repeating the stream.

        Args:
            source: `stream` or `log`.
            signal: What the line means.
        """
        now = time.monotonic()
        with self._lock:
            repeated = source == LOG and self._ahead[signal] > 0
            if source == STREAM:
                self._ahead[signal] += 1
            elif repeated:
                self._ahead[signal] -= 1
            log.info("Line from the %s: %s%s, %d stream messages so far", source, signal.value, " (repeated)" if repeated else "", self._stream.messages)
            if repeated:
                return
            if signal in KIOSK_SIGNALS:
                if os.environ.get(NO_KIOSK_LINES_ENV) or not self._settings.kiosk_on:
                    return
                # A screen that only the hotkey opened is a guess. The kiosk's own line is not, so it wins.
                if signal is Signal.KIOSK_OPEN and self._screen.is_open and self._screen.by_hotkey:
                    self._act(self._screen.close(), now, source)
                # A real reward screen is the one that is short on time, so the kiosk waits for it.
                if not self._screen.is_open:
                    self._act_kiosk(self._kiosk.signal(signal), source)
                return
            if signal is Signal.GOT:
                self._stream_silent = source == LOG and self._stream.owned
            if signal is not Signal.CLOSE:
                self._act_kiosk(self._kiosk.close(), source)
            self._act(self._screen.signal(signal, now), now, source)

    def _act_kiosk(self, step: Step | None, source: str) -> None:
        """Carry out what the kiosk's state machine decided. Call it with the lock held.

        Args:
            step: The decision.
            source: What caused it: `stream`, `log`, `hotkey`, `screen`, `start`, `settings`, or `clock` for a session that was paused too long.
        """
        if step is None:
            return
        number = self._kiosk.number
        log.info("Kiosk %d: %s, from the %s", number, step.value, source)
        if step is Step.OPEN:
            self._kiosk_filled, self._kiosk_shown = False, None
            self._kiosk_waits_since = time.monotonic() if source in (STREAM, LOG) else None
            threading.Thread(target=self._run_kiosk, args=(number,), name="kiosk", daemon=True).start()
        elif step is Step.READ:
            self._kiosk_filled = True
            if self._runner:
                self._runner.read_again()
        elif step is Step.PAUSE:
            self._kiosk_shown = None
            self._send({"type": "kiosk_hidden", "session": number, "part": "all"})
        elif step is Step.CLOSE:
            self._runner, self._kiosk_shown, self._kiosk_waits_since = None, None, None
            self._send({"type": "kiosk_closed", "session": number})

    def _run_kiosk(self, number: int) -> None:
        """Read the kiosk until its session ends. This thread lives for one session.

        Args:
            number: The session's number.
        """
        while self._engine is None:
            if self._reader_broken or not self._is_kiosk(number):
                return
            time.sleep(ENGINE_WAIT_S)
        runner = Runner(self._engine, self._engine_lock, self._matcher, self._book, lambda event: self._send_kiosk(number, event), lambda recognized: self._see_kiosk(number, recognized))
        with self._lock:
            if not self._is_kiosk(number):
                return
            self._runner = runner
            # The line about the grid may have come while the models were loading.
            if self._kiosk_filled:
                runner.read_again()
        runner.run(self._kiosk, self._find_game, self._hud_scale, lambda: self._settings.kiosk_limits, find_pointer)

    def _is_kiosk(self, number: int) -> bool:
        """Check whether a kiosk session is still the running one.

        Args:
            number: The session's number.

        Returns:
            Whether it is open and no newer one has begun.
        """
        return self._kiosk.is_open and self._kiosk.number == number

    def _send_kiosk(self, number: int, event: dict) -> None:
        """Send what a kiosk session read, unless that session has ended in the meantime. The kiosk's thread calls it.

        Args:
            number: The session that the event belongs to.
            event: The event for the overlay.
        """
        with self._lock:
            if self._is_kiosk(number):
                # A window that connects late needs the chips, but not the news that some went away.
                self._kiosk_shown = event if event["type"] == "kiosk_read" else None
                self._send(event)

    def _see_kiosk(self, number: int, recognized: bool) -> None:
        """Take in whether a kiosk session could just see the kiosk on screen. The kiosk's thread calls it.

        Args:
            number: The session that looked.
            recognized: Whether the kiosk was there.
        """
        with self._lock:
            if self._is_kiosk(number):
                if recognized:
                    self._kiosk_waits_since = None
                self._act_kiosk(self._kiosk.seen(recognized, time.monotonic()), SCREEN)

    def _act(self, action: Action | None, now: float, source: str = "") -> None:
        """Carry out what the state machine decided. Call it with the lock held.

        Args:
            action: The decision.
            now: When that was, on the `time.monotonic` clock.
            source: What asked for a read: `stream`, `log` or `hotkey`.
        """
        if action is None:
            return
        self._job = None
        if action is Action.HIDE:
            self._shown = None
            self._send({"type": "screen_closed", "screen": self._number})
            self._recorder.on_closed(self._number)
            return
        if self._number != self._screen.number:
            self._recorder.on_closed(self._number)
            self._number, self._opened_at = self._screen.number, time.time()
            self._shown = None
            self._send({"type": "screen_opened", "screen": self._number})
        if action is Action.READ:
            self._ask(source, now)

    def _ask(self, source: str, now: float) -> None:
        """Ask the reader for the current screen. Call it with the lock held.

        Args:
            source: What asked for it.
            now: When that was, on the `time.monotonic` clock.
        """
        self._job = Job(self._number, source, now)
        self._asked_at = now
        self._job_ready.notify()

    def _read_jobs(self) -> None:
        """Load the OCR models, then read whatever is asked for. This thread never ends, or the player would wait for prices without a word."""
        engine = None
        try:
            engine = OcrEngine()
            engine.warm_up()
            self._engine = engine
        except Exception:
            log.exception("The OCR models did not load")
            self._reader_broken = True
        self._look_at_start(engine)
        while True:
            with self._job_ready:
                self._job_ready.wait_for(lambda: self._job)
                job = self._job
            try:
                with self._engine_lock:
                    answer = self._answer(engine, job)
            except Exception:
                log.exception("Screen %d: the read broke", job.screen)
                answer = self._fail(job, "error", self._game), Outcome(None, "error", 0, 0)
            with self._lock:
                # The screen closed, or a newer read took over.
                if self._job is not job:
                    continue
                self._job = None
                if answer is None:
                    now = time.monotonic()
                    self._act(self._screen.close(), now, HOTKEY)
                    self._act_kiosk(self._kiosk.start(), HOTKEY)
                    continue
                event, outcome = answer
                total_ms = round((time.monotonic() - job.asked_at) * 1000)
                cards = event.get("cards", [])
                read = {
                    "at": time.time(),
                    "count": len(cards),
                    "unsure": sum(card["name"] is None for card in cards),
                    "tries": outcome.reads,
                    "total_ms": total_ms,
                    "reason": outcome.reason,
                    "reward_screen": not self._screen.by_hotkey,
                    "shown_at": None,
                }
                self._reads.appendleft(read)
                if event["type"] == "rewards_read":
                    # Rewards on screen prove that a kiosk session is left over from a missed closing line.
                    # The overlay empties itself when a kiosk closes, so this goes before the rewards.
                    self._act_kiosk(self._kiosk.close(), job.source)
                self._shown, self._shown_area = event, event["window"]
                self._send(event)
                if event["type"] == "rewards_read":
                    self._recorder.on_read(event, self._pid, self._opened_at)
                else:
                    self._screen.fail(time.monotonic())
                self._send(self._status())

    def _look_at_start(self, engine: OcrEngine | None) -> None:
        """Look once for a Ducat Kiosk that was open before the app started or its prices were turned on, because no line will announce that one.

        Args:
            engine: The loaded OCR models, or `None` when they did not load.
        """
        try:
            with self._engine_lock:
                at_kiosk = self._sees_kiosk(engine, thorough=True)
        except Exception:
            log.exception("The look for a kiosk at the start broke")
            return
        with self._lock:
            if at_kiosk and not self._screen.is_open and not self._kiosk.is_open:
                self._act_kiosk(self._kiosk.start(), START)

    def _answer(self, engine: OcrEngine | None, job: Job) -> tuple[dict, Outcome] | None:
        """Read what a job asks for. The hotkey also works at the Ducat Kiosk, so a hotkey job looks for that too. Call it with the models' lock held.

        Args:
            engine: The loaded OCR models, or `None` when they did not load.
            job: What to read.

        Returns:
            The event for the overlay and how the read went, or `None` when the player pressed the hotkey at the Ducat Kiosk.
        """
        by_hotkey = job.source == HOTKEY
        # The quick look costs a reward screen a few milliseconds.
        if by_hotkey and self._sees_kiosk(engine, thorough=False):
            return None
        event, outcome = self._read(engine, job)
        # The quick look trusts the saved HUD scale, which can be old. With no rewards in sight there is time for the thorough one.
        if by_hotkey and outcome.reason == "no_rewards" and self._sees_kiosk(engine, thorough=True):
            return None
        return event, outcome

    def _sees_kiosk(self, engine: OcrEngine | None, thorough: bool) -> bool:
        """Check whether the Ducat Kiosk is on screen. It uses nothing but memory and the screen. Call it with the models' lock held.

        Args:
            engine: The loaded OCR models, or `None` when they did not load.
            thorough: Whether to measure the HUD scale from the tiles first. That takes about 0.2 s, and it works when the saved HUD scale is old.

        Returns:
            Whether the kiosk's title can be read.
        """
        game = self._find_game()
        if not engine or not game or not self._settings.kiosk_on:
            return False
        window = Window(game.width, game.height)
        if thorough:
            return find_kiosk(engine, grab_screen(game.left, game.top, game.width, game.height), window, self._hud_scale()) is not None
        scale = base_scale(window) * self._hud_scale()
        return reads_title(engine, grab_title(game, scale), scale)

    def _read(self, engine: OcrEngine | None, job: Job) -> tuple[dict, Outcome]:
        """Read one screen. It uses nothing but memory and the screen.

        Args:
            engine: The loaded OCR models, or `None` when they did not load.
            job: What to read.

        Returns:
            The event for the overlay, and how the read went.
        """
        game = self._find_game()
        waited_ms = (time.monotonic() - job.asked_at) * 1000
        if not engine or not game:
            outcome = Outcome(None, "no_game" if engine else "no_reader", 0, 0)
        else:
            window, hud_scale, matcher = Window(game.width, game.height), self._hud_scale(), self._matcher
            outcome = read_until_stable(
                lambda: grab_strip(game),
                lambda strip: read_rewards(strip, window, hud_scale, engine, matcher, self._book),
                lambda: self._job is not job,
                SIGNAL_LIMIT_S if job.source in (STREAM, LOG) else HOTKEY_LIMIT_S,
                time.monotonic,
                time.sleep,
            )
            if outcome.reason in ("no_rewards", "black") and self._is_hidden(game):
                outcome = outcome._replace(reason="hidden")
            if outcome.reading:
                self._measured = MeasuredHud(round(outcome.reading.layout.scale / base_scale(window), 2), time.time())
        rewards = outcome.reading.rewards if outcome.reading else []
        log.info(
            "Screen %d: asked by %s, %d rewards, %d unsure, %d reads, first after %d ms, done after %d ms, reason: %s",
            job.screen,
            job.source,
            len(rewards),
            sum(reward.item is None for reward in rewards),
            outcome.reads,
            waited_ms + outcome.first_ms if outcome.first_ms else 0,
            (time.monotonic() - job.asked_at) * 1000,
            outcome.reason,
        )
        if not outcome.reading:
            return self._fail(job, outcome.reason, game), outcome
        return make_read_event(job.screen, outcome.reading, None, game, None, self._settings.best_rule), outcome

    def _fail(self, job: Job, reason: str | None, game: GameWindow | None) -> dict:
        """Describe a read that found nothing.

        Args:
            job: What was asked for.
            reason: Why it failed.
            game: The game's window, or `None` when it was not found.

        Returns:
            The `read_failed` event.
        """
        return make_read_event(job.screen, None, reason, game, self._expected_scale(game) if game else None, self._settings.best_rule)

    def _is_hidden(self, game: GameWindow) -> bool:
        """Check whether something lies over the middle cards' names.

        Args:
            game: The game's window.

        Returns:
            Whether the player could not see them either.
        """
        strip = strip_area(Window(game.width, game.height))
        apart, middle_x, middle_y = CARD_PITCH * self._expected_scale(game), game.width / 2, (strip.top + strip.bottom) / 2
        return is_hidden(game, [(round(middle_x + side * apart), round(middle_y)) for side in (-1, 0, 1)])

    def _run_clock(self) -> None:
        """Look after everything that depends on time. This thread never ends, or a forgotten screen would stay open."""
        next_status = 0.0
        while True:
            now = time.monotonic()
            try:
                with self._lock:
                    self._act(self._screen.tick(now), now)
                    self._act_kiosk(self._kiosk.tick(now), CLOCK)
                self._follow_game(now)
                if now >= next_status:
                    next_status = now + STATUS_S
                    self._look_at_game()
                    with self._lock:
                        self._send(self._status())
            except Exception:
                log.exception("The clock tripped")
            time.sleep(TICK_S)

    def _follow_game(self, now: float) -> None:
        """Keep what is shown on the game while the player moves, resizes or minimizes its window.

        Args:
            now: The current time, on the `time.monotonic` clock.
        """
        if not self._shown:
            return
        area = make_area(self._find_game())
        with self._lock:
            if not self._shown or area == self._shown_area:
                return
            shown_before, self._shown_area = self._shown["window"], area
            if area and self._shown["type"] == "rewards_read" and (area["width"], area["height"]) == (shown_before["width"], shown_before["height"]):
                self._shown = self._shown | {"window": area}
                self._send(self._shown)
                return
            # This clears the overlay. Cards in a window of another size have to be found again, and a failed read deserves another try.
            self._send({"type": "screen_opened", "screen": self._number})
            if area:
                self._shown = None
                self._ask(RESIZE, now)

    def _find_game(self) -> GameWindow | None:
        """Look for the game's window and remember it.

        Returns:
            The window, or `None` when the game is closed or minimized.
        """
        game = self._game = find_game(self._title)
        if game:
            self._pid = game.pid
        return game

    def _look_at_game(self) -> None:
        """Find the game and read its settings, so that a read never has to touch the disk."""
        self._find_game()
        self._config = read_config()
        self._language = read_language()

    def _window_mode(self) -> str | None:
        """Get the game's window mode. A title bar proves that it is windowed, and the config can be silent or old.

        Returns:
            Such as `MODE_BORDERLESS`, or `None` when nothing says for sure.
        """
        return "MODE_WINDOWED" if self._game and self._game.framed else self._config.window_mode

    def _hud_scale(self) -> float:
        """Get the game's HUD scale. The game can save a change late, so a reward screen that was read after the last save wins.

        Returns:
            The scale, where 1.0 is 100%.
        """
        saved, measured = self._config, self._measured
        if measured and measured.at > saved.saved_at and abs(measured.scale - saved.hud_scale) > SAME_HUD:
            return measured.scale
        return saved.hud_scale

    def _expected_scale(self, game: GameWindow) -> float:
        """Work out how big the game draws its cards, from its window and its HUD scale.

        Args:
            game: The game's window.

        Returns:
            Physical pixels per unit.
        """
        return base_scale(Window(game.width, game.height)) * self._hud_scale()

    def _describe_settings(self) -> dict:
        """Describe what the player chose. Call it with the lock held.

        Returns:
            The `settings` event.
        """
        return {"type": "settings", **self._settings._asdict()}

    def _status(self) -> dict:
        """Describe how things are. Call it with the lock held.

        Returns:
            The `status` event.
        """
        game = self._game
        prices = [price for name in self._names if (price := self._book.get(name))]
        working = self._stream.owned and not self._stream_silent
        problems = {
            "reader_broken": self._reader_broken,
            "stream_taken": not self._stream.owned,
            "stream_silent": self._stream_silent,
            "fullscreen": "FULLSCREEN" in (self._window_mode() or ""),
            "language": self._language not in (None, "en"),
        }
        waits = self._kiosk_waits_since
        # A black picture or another language explains it better.
        puzzled = bool(self._runner and self._runner.is_puzzled) and waits is not None and time.monotonic() - waits >= KIOSK_LIMIT_S
        problems["kiosk_not_recognized"] = puzzled and not problems["fullscreen"] and not problems["language"]
        run = self._recorder.totals
        found = [code for code, present in problems.items() if present]
        return {
            "type": "status",
            "game": game is not None,
            "area": make_area(game),
            "scale": self._expected_scale(game) if game else None,
            "window_mode": self._window_mode(),
            "hud_scale": self._hud_scale(),
            "trigger": STREAM if working else LOG if LOG_FILE.exists() else "none",
            "prices": {
                "have": len(prices),
                "total": len(self._names),
                "left": self._prices.left,
                "refresh": self._prices.state(self._names),
                "oldest_s": round(time.time() - min(price.fetched_at for price in prices)) if prices else None,
            },
            "problems": found + [self._prices.problem] * bool(self._prices.problem),
            "reads": [dict(read) for read in self._reads],
            "run": {"platinum": run.platinum, "assumed": run.assumed} if run else None,
            "windows": WINDOWS,
        }
