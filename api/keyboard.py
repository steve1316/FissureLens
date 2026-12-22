"""Choose the hotkey for a player who has not picked one.

Windows registers a hotkey by the key's number. The number of the ` key belongs to a typing key on many keyboards, such as ' on British ones. A hotkey
takes its key away from every other program, so those players get another default.
"""

import ctypes
from ctypes import wintypes

from api.store.settings import DEFAULT_HOTKEY

# The default where the ` key's number types something else.
OTHER_DEFAULT = "Ctrl+F8"
# The number of the ` key on American keyboards.
VK_OEM_3 = 0xC0
# Asks what a key types, by its number. The character is in the lower bits, and the top bit marks a key that waits for the next letter.
MAPVK_VK_TO_CHAR = 2
CHARACTER_BITS = 0xFFFF

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetKeyboardLayoutList.argtypes = [ctypes.c_int, ctypes.POINTER(wintypes.HKL)]
user32.MapVirtualKeyExW.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.HKL]


def default_hotkey() -> str:
    """Pick the default that takes no typing key away, on any of the player's keyboard layouts.

    Returns:
        The hotkey's name.
    """
    layouts = (wintypes.HKL * user32.GetKeyboardLayoutList(0, None))()
    user32.GetKeyboardLayoutList(len(layouts), layouts)
    typed = {chr(user32.MapVirtualKeyExW(VK_OEM_3, MAPVK_VK_TO_CHAR, layout) & CHARACTER_BITS) for layout in layouts}
    return DEFAULT_HOTKEY if typed == {"`"} else OTHER_DEFAULT
