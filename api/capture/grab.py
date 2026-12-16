"""Copy the title strip from the screen.

This is the plain Windows screen copy that any screenshot tool uses. It takes about 3 ms, works on every monitor, and never touches the game itself.
"""

import ctypes
from ctypes import wintypes

import numpy as np

from api.capture.window import GameWindow
from api.layout.fit import Window
from api.layout.fit import strip_area
from api.ocr.engine import Strip

SRCCOPY = 0x00CC0020
BITS_PER_PIXEL = 32

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
user32.GetDC.restype = wintypes.HDC
user32.GetDC.argtypes = [wintypes.HWND]
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]


class BitmapHeader(ctypes.Structure):
    """Windows' `BITMAPINFOHEADER`, which says how to hand over the pixels."""

    _fields_ = [
        ("size", wintypes.DWORD),
        ("width", wintypes.LONG),
        ("height", wintypes.LONG),
        ("planes", wintypes.WORD),
        ("bits", wintypes.WORD),
        ("compression", wintypes.DWORD),
        ("image_size", wintypes.DWORD),
        ("x_density", wintypes.LONG),
        ("y_density", wintypes.LONG),
        ("colors_used", wintypes.DWORD),
        ("colors_important", wintypes.DWORD),
    ]


def grab_screen(left: int, top: int, width: int, height: int) -> np.ndarray:
    """Copy a part of the screen.

    Args:
        left: Left edge in screen pixels. It is negative on a monitor left of the main one.
        top: Top edge in screen pixels.
        width: Width in pixels.
        height: Height in pixels.

    Returns:
        Rows, columns, then blue, green and red.

    Raises:
        OSError: If Windows refuses, such as while the screen is locked.
    """
    screen = user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateCompatibleBitmap(screen, width, height)
    previous = gdi32.SelectObject(memory, bitmap)
    try:
        if not gdi32.BitBlt(memory, 0, 0, width, height, screen, left, top, SRCCOPY):
            raise ctypes.WinError(ctypes.get_last_error())
        gdi32.SelectObject(memory, previous)
        # A negative height asks for the top row first.
        header = BitmapHeader(ctypes.sizeof(BitmapHeader), width, -height, 1, BITS_PER_PIXEL)
        pixels = np.empty((height, width, 4), np.uint8)
        if gdi32.GetDIBits(memory, bitmap, 0, height, pixels.ctypes.data, ctypes.byref(header), 0) != height:
            raise OSError("Windows did not hand over the screen's pixels")
        return pixels[:, :, :3]
    finally:
        gdi32.SelectObject(memory, previous)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)


def grab_strip(game: GameWindow) -> Strip:
    """Copy the part of the game that can hold reward titles.

    Args:
        game: Where the game's window is.

    Returns:
        The strip, ready for `read_rewards`.
    """
    area = strip_area(Window(game.width, game.height))
    left, top = int(area.left), int(area.top)
    return Strip(grab_screen(game.left + left, game.top + top, int(area.right) - left, int(area.bottom) - top), left, top)
