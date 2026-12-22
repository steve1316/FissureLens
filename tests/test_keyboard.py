"""Check that the default hotkey takes no typing key away."""

from types import SimpleNamespace

import pytest

import api.keyboard
from api.keyboard import default_hotkey

# What Windows says the key types. The top bit marks a key that waits for the next letter.
AMERICAN, INTERNATIONAL = ord("`"), ord("`") - 2**31
BRITISH, BRAZILIAN, RUSSIAN = ord("'"), ord("'"), 0x401


@pytest.mark.parametrize(
    ("characters", "expected"),
    [
        ([AMERICAN], "`"),
        ([AMERICAN, INTERNATIONAL], "`"),
        ([BRITISH], "Ctrl+F8"),
        ([BRAZILIAN], "Ctrl+F8"),
        ([AMERICAN, RUSSIAN], "Ctrl+F8"),
        ([], "Ctrl+F8"),
    ],
)
def test_default_leaves_typing_keys_alone(monkeypatch: pytest.MonkeyPatch, characters: list[int], expected: str) -> None:
    """The ` key is the default only when it types that character on every layout.

    Args:
        monkeypatch: Replaces Windows.
        characters: What the key types on each of the player's layouts.
        expected: The default.
    """

    def list_layouts(count: int, layouts: object) -> int:
        """Number the layouts from 1.

        Args:
            count: How many fit.
            layouts: Where they go, or `None` to only count them.

        Returns:
            How many there are.
        """
        for index in range(count):
            layouts[index] = index + 1
        return len(characters)

    monkeypatch.setattr(api.keyboard, "user32", SimpleNamespace(GetKeyboardLayoutList=list_layouts, MapVirtualKeyExW=lambda key, kind, layout: characters[layout - 1]))
    assert default_hotkey() == expected
