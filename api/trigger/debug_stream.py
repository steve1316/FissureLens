"""Listen to the Windows debug stream, where the game sends its log lines the moment they happen.

The stream is one shared 4 KB buffer and two events. Only one program can own it. The sender waits until we have copied its message, so the copy comes
first and everything else after.
"""

import ctypes
import threading
from collections.abc import Callable
from ctypes import wintypes

from api.trigger.lines import Signal
from api.trigger.lines import find_signal

BUFFER_SIZE = 4096
# The sender's process id comes before the text.
PID_SIZE = 4
# How long to wait before checking again whether another program let go of the stream.
RETRY_S = 30
# How often the waiting thread checks whether it should stop.
WAIT_MS = 500

ERROR_ALREADY_EXISTS = 183
WAIT_OBJECT_0 = 0
PAGE_READWRITE = 0x04
FILE_MAP_READ = 0x0004
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1)

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateFileMappingW.restype = wintypes.HANDLE
kernel32.CreateFileMappingW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR]
kernel32.MapViewOfFile.restype = ctypes.c_void_p
kernel32.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
kernel32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.SetEvent.argtypes = [wintypes.HANDLE]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class DebugStream:
    """A thread that owns the debug stream while it can."""

    def __init__(self, get_pid: Callable[[], int | None], on_signal: Callable[[Signal], None]) -> None:
        """Set up the listener without starting it.

        Args:
            get_pid: Gives the game's process id, or `None` when it is not running. Messages from other programs are dropped.
            on_signal: Called from the listener's thread for each of our lines.
        """
        # Whether we hold the stream. While it is `False` another program does.
        self.owned = False
        # How many messages the game has sent us. It shows whether the stream works at all.
        self.messages = 0
        self._get_pid = get_pid
        self._on_signal = on_signal
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name="debug-stream", daemon=True)

    def start(self) -> None:
        """Start listening."""
        self._thread.start()

    def stop(self) -> None:
        """Let go of the stream and end the thread."""
        self._stopping.set()
        self._thread.join(timeout=2)

    def _run(self) -> None:
        """Take the stream, or keep trying while another program has it."""
        while not self._stopping.is_set():
            self._listen()
            self._stopping.wait(RETRY_S)

    def _listen(self) -> None:
        """Listen until asked to stop. Returns at once when the stream is taken."""
        handles = []

        def keep(handle: int | None) -> bool:
            """Remember a handle so that it gets closed.

            Args:
                handle: What Windows returned.

            Returns:
                Whether the handle is new. An existing one means that another program owns the stream.
            """
            error = ctypes.get_last_error()
            if handle:
                handles.append(handle)
            return bool(handle) and error != ERROR_ALREADY_EXISTS

        view = None
        try:
            ctypes.set_last_error(0)
            if not keep(kernel32.CreateFileMappingW(INVALID_HANDLE_VALUE, None, PAGE_READWRITE, 0, BUFFER_SIZE, "DBWIN_BUFFER")):
                return
            for name in ("DBWIN_BUFFER_READY", "DBWIN_DATA_READY"):
                ctypes.set_last_error(0)
                if not keep(kernel32.CreateEventW(None, False, False, name)):
                    return
            mapping, buffer_ready, data_ready = handles
            view = kernel32.MapViewOfFile(mapping, FILE_MAP_READ, 0, 0, 0)
            if not view:
                return
            self.owned = True
            kernel32.SetEvent(buffer_ready)
            while not self._stopping.is_set():
                if kernel32.WaitForSingleObject(data_ready, WAIT_MS) != WAIT_OBJECT_0:
                    continue
                message = ctypes.string_at(view, BUFFER_SIZE)
                kernel32.SetEvent(buffer_ready)
                self._handle(message)
        finally:
            self.owned = False
            if view:
                kernel32.UnmapViewOfFile(view)
            for handle in handles:
                kernel32.CloseHandle(handle)

    def _handle(self, message: bytes) -> None:
        """Pass on a message if it is one of ours.

        Args:
            message: The whole buffer: the sender's process id, then text that ends with a zero.
        """
        if int.from_bytes(message[:PID_SIZE], "little") != self._get_pid():
            return
        self.messages += 1
        signal = find_signal(message[PID_SIZE:].split(b"\0", 1)[0])
        if signal:
            self._on_signal(signal)
