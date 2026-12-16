"""Check name matching and the reward list."""

import pytest

from api.catalog.catalog import build_catalog
from api.catalog.catalog import load_bundled
from api.catalog.match import Matcher
from api.ocr.engine import Line
from api.ocr.titles import TitleText

ITEMS = load_bundled()
MATCHER = Matcher(ITEMS)


def read(top: str, bottom: str, score: float = 0.95) -> str | None:
    """Match a title.

    Args:
        top: The text of its first line.
        bottom: The text of its second line.
        score: How sure the reader was.

    Returns:
        The matched item's name, or `None` when unsure.
    """
    item = MATCHER.match(TitleText(Line(top, score), Line(bottom, score))).item
    return item and item.name


def test_every_catalog_name_matches_itself() -> None:
    """A perfect read always gives the right item, even when two names are nearly the same."""
    assert len(ITEMS) > 600
    assert [read("", item.name) for item in ITEMS] == [item.name for item in ITEMS]


@pytest.mark.parametrize(("top", "bottom"), [("Garda Prime Systems", "Blueprint"), ("", "Blueprint"), ("Kompressa Prime", ""), ("Lex Prime Barrel", "")])
def test_unclear_title_is_unsure(top: str, bottom: str) -> None:
    """A name between two others, or with a line missing, is never guessed.

    Args:
        top: The text of the first line.
        bottom: The text of the second line.
    """
    assert read(top, bottom) is None


@pytest.mark.parametrize(("top", "bottom"), [("", "o Prime Blueprint"), ("", "x Prime Barrel"), ("ssa Prime", "Receiver"), ("ell Prime", "Blueprint")])
def test_lost_first_letters_are_unsure(top: str, bottom: str) -> None:
    """The rest of a name can look a lot like another item, so it is never taken for one.

    Args:
        top: The text of the first line.
        bottom: The text of the second line.
    """
    assert read(top, bottom) is None


def test_missing_item_is_unsure() -> None:
    """A new item that the list does not hold yet is not taken for an old one with a similar name."""
    matcher = Matcher([item for item in ITEMS if not item.name.startswith(("Garuda", "Strun", "Zylok"))])
    for name in ("Garuda Prime Blueprint", "Strun Prime Barrel", "Zylok Prime Blueprint"):
        assert matcher.match(TitleText(Line("", 0), Line(name, 0.95))).item is None


def test_misread_letter_still_matches() -> None:
    """One wrong letter is fine when no other name is close."""
    assert read("Voruna Prlme Chassis", "Blueprint") == "Voruna Prime Chassis Blueprint"


def test_short_mod_needs_exact_read() -> None:
    """A name of a few letters must be read exactly and with confidence."""
    assert read("", "Ris") == "Ris"
    assert read("", "Ris", 0.5) is None
    assert read("", "Ri") is None


def test_vaulted_comes_from_relics() -> None:
    """An item is vaulted only when every relic that gives it is."""
    relics = {"relics": [{"tier": "Lith", "relicName": relic, "rewards": [{"itemName": name} for name in names]} for relic, names in {"A1": ["Old", "Both"], "B1": ["Both", "New"]}.items()]}
    entries = {"Old": {"slug": "old"}, "Lith A1 Relic": {"vaulted": True}, "Lith B1 Relic": {}}
    market = {"data": [{"i18n": {"en": {"name": name}}, **entry} for name, entry in entries.items()]}
    assert {item.name: item.vaulted for item in build_catalog(relics, market)} == {"Old": True, "Both": False, "New": False}
