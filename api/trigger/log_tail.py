"""Follow the game's log file.

This is the slow source: the game writes the file 4 KB at a time, so a line can arrive up to 21 seconds late. It checks on the debug stream, and takes
over when that stays silent.
"""

import threading
from collections.abc import Callable
from pathlib import Path

from api.trigger.lines import Signal
from api.trigger.lines import find_signal

POLL_S = 0.25


class LogTail:
    """A thread that reads what the game adds to its log."""

    def __init__(self, path: Path, on_signal: Callable[[Signal], None]) -> None:
        """Set up the follower without starting it.

        Args:
            path: The game's `EE.log`. It may not exist yet.
            on_signal: Called from the follower's thread for each of our lines.
        """
        self._path = path
        self._on_signal = on_signal
        self._position = self._size()
        # The end of the last read, when it stopped in the middle of a line.
        self._rest = b""
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name="log-tail", daemon=True)

    def start(self) -> None:
        """Start following from the end of the file."""
        self._thread.start()

    def stop(self) -> None:
        """End the thread."""
        self._stopping.set()
        self._thread.join(timeout=2)

    def poll(self) -> None:
        """Read what was added since the last call. The file is opened only for that moment, so it never gets in the game's way."""
        size = self._size()
        if size < self._position:
            # The game starts a new log on every launch.
            self._position, self._rest = 0, b""
        if size == self._position:
            return
        try:
            with self._path.open("rb") as file:
                file.seek(self._position)
                added = file.read()
        except OSError:
            return
        self._position += len(added)
        *lines, self._rest = (self._rest + added).split(b"\n")
        for line in lines:
            signal = find_signal(line)
            if signal:
                self._on_signal(signal)

    def _run(self) -> None:
        """Poll until asked to stop."""
        while not self._stopping.wait(POLL_S):
            self.poll()

    def _size(self) -> int:
        """Get the file's size.

        Returns:
            The size in bytes, or 0 when there is no file.
        """
        try:
            return self._path.stat().st_size
        except OSError:
            return 0
