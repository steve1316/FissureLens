"""Find the game's window.

Only the window's place, size and style are read. The process must be DPI-aware, so call `use_physical_pixels` once before anything else.
"""

import ctypes
from ctypes import wintypes
from pathlib import PureWindowsPath
from typing import NamedTuple

GAME_EXE = "warframe.x64.exe"
MAX_PATH_CHARS = 1024
# Enough to read a process's file name and nothing else.
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
# Where Windows keeps a window's style, and the part of it that means a title bar.
GWL_STYLE = -16
WS_CAPTION = 0x00C00000
# Asks for no monitor at all when a point is off the screen, instead of the main one.
MONITOR_DEFAULTTONULL = 0
# What Windows gives as the exit code of a process that still runs.
STILL_ACTIVE = 259
# Windows counts time in steps of 100 ns since 1601. This is that count at the start of 1970, and how many steps a second has.
UNIX_EPOCH_STEPS = 116_444_736_000_000_000
STEPS_PER_SECOND = 10_000_000
# Every monitor's own scaling, the newest kind that Windows 10 has.
PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
WindowCallback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [WindowCallback, wintypes.LPARAM]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.WindowFromPoint.restype = wintypes.HWND
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.MonitorFromPoint.restype = wintypes.HMONITOR
user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class GameWindow(NamedTuple):
    """Where the game draws, without its frame or title bar, in physical pixels."""

    pid: int
    left: int
    top: int
    width: int
    height: int
    # Whether it has a title bar. Only a game in windowed mode does.
    framed: bool = False


def use_physical_pixels() -> None:
    """Turn off Windows' automatic scaling for this process, so every size is in real pixels."""
    user32.SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)


def process_name(pid: int) -> str:
    """Get a process's file name.

    Args:
        pid: The process id.

    Returns:
        The name in lower case, or an empty string when Windows will not say.
    """
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        path, size = ctypes.create_unicode_buffer(MAX_PATH_CHARS), wintypes.DWORD(MAX_PATH_CHARS)
        return PureWindowsPath(path.value).name.lower() if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)) else ""
    finally:
        kernel32.CloseHandle(handle)


def process_started_at(pid: int) -> float | None:
    """Get when a process started. Together with its id this names one start of a program, because Windows uses process ids again.

    Args:
        pid: The process id.

    Returns:
        A Unix time, or `None` when the process has ended or Windows will not say.
    """
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        # An ended process stays known for as long as any program holds on to it.
        code, times = wintypes.DWORD(), [wintypes.FILETIME() for _ in range(4)]
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != STILL_ACTIVE:
            return None
        if not kernel32.GetProcessTimes(handle, *map(ctypes.byref, times)):
            return None
        return ((times[0].dwHighDateTime << 32 | times[0].dwLowDateTime) - UNIX_EPOCH_STEPS) / STEPS_PER_SECOND
    finally:
        kernel32.CloseHandle(handle)


def is_hidden(game: GameWindow, points: list[tuple[int, int]]) -> bool:
    """Check whether the player can see parts of the game. Other programs' overlays that let clicks through do not count as being in the way.

    Args:
        game: The game's window.
        points: Places to check, in pixels from its top left corner.

    Returns:
        Whether another window lies over one of them, or one is off the screen.
    """
    for x, y in points:
        point, pid = wintypes.POINT(game.left + x, game.top + y), wintypes.DWORD()
        user32.GetWindowThreadProcessId(user32.WindowFromPoint(point), ctypes.byref(pid))
        # Windows still names the game for a part of it that no monitor shows.
        if pid.value != game.pid or not user32.MonitorFromPoint(point, MONITOR_DEFAULTTONULL):
            return True
    return False


def find_pointer() -> tuple[int, int] | None:
    """Ask Windows where the mouse is. Nothing is asked of the game.

    Returns:
        The place in screen pixels, or `None` when Windows does not say, for example on the lock screen.
    """
    point = wintypes.POINT()
    return (point.x, point.y) if user32.GetCursorPos(ctypes.byref(point)) else None


def find_game(title: str | None = None) -> GameWindow | None:
    """Find the game's window.

    Args:
        title: Look for this exact window title instead. Only the rehearsal uses it.

    Returns:
        The window, the largest if there are several. `None` when the game is not running or is minimized.
    """
    found = []

    def check(hwnd: int, _: int) -> bool:
        """Keep a window if it is the game's.

        Args:
            hwnd: The window.

        Returns:
            Always `True`, which asks Windows for the next one.
        """
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if title:
            text = ctypes.create_unicode_buffer(MAX_PATH_CHARS)
            user32.GetWindowTextW(hwnd, text, MAX_PATH_CHARS)
            matches = text.value == title
        else:
            matches = process_name(pid.value) == GAME_EXE
        rect, corner = wintypes.RECT(), wintypes.POINT(0, 0)
        if matches and user32.GetClientRect(hwnd, ctypes.byref(rect)) and user32.ClientToScreen(hwnd, ctypes.byref(corner)) and rect.right and rect.bottom:
            framed = user32.GetWindowLongW(hwnd, GWL_STYLE) & WS_CAPTION == WS_CAPTION
            found.append(GameWindow(pid.value, corner.x, corner.y, rect.right, rect.bottom, framed))
        return True

    user32.EnumWindows(WindowCallback(check), 0)
    return max(found, key=lambda window: window.width * window.height, default=None)
