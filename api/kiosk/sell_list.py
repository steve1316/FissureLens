"""Know what is in the kiosk's sell list, although only 16 of its rows are in view.

The sell list is kept as one ordered list. Every new view joins it where its rows overlap the known ones. A platinum total is only given while the
list is trusted: its rows are known from the first to the last, and their ducats add up to the game's own `TOTAL`.
"""

from typing import NamedTuple

from api.catalog.catalog import Item
from api.events import find_note
from api.kiosk.board import NO_SELL_LIST
from api.kiosk.events import is_marked
from api.kiosk.places import MEASURED
from api.kiosk.places import Panel
from api.pipeline import Reward
from api.prices.book import PriceBook

# Our labels beside the panel: space to the panel and to the window's edge, and their height, in units.
CHIP_GAP = 12 / MEASURED
CHIP_MARGIN = 10 / MEASURED
CHIP_HEIGHT = 35 / MEASURED
# The total's label holds up to two lines.
TOTAL_HEIGHT = 46 / MEASURED
# The warning line: how far its top is above the center of the first row, and its height, in units.
WARNING_ABOVE = 104 / MEASURED
WARNING_HEIGHT = 40 / MEASURED
# Prices with one of these notes count, but they are marked.
WEAK_NOTES = ("asking", "few_sales")


class SellListRow(NamedTuple):
    """One row of the sell list."""

    # How many copies, 1 when the row does not say.
    count: int
    # `None` means unsure.
    item: Item | None
    # The row's number, for all copies. `None` when it could not be read.
    ducats: int | None


class SellListView(NamedTuple):
    """What is known about the sell list right now."""

    # The rows in view, top to bottom.
    rows: list[SellListRow]
    # Whether the whole sell list is known.
    trusted: bool
    # How many known rows hold a part that is marked.
    marked: int
    # How many known rows are unsure or have no price.
    unpriced: int
    # The whole sell list's platinum. `None` unless it is trusted and every row has a price.
    platinum: int | None
    # Whether an asking price or one with few sales is in that sum.
    weak: bool
    # When the oldest price of the known rows was fetched, in seconds since 1970, or `None` without prices.
    oldest: float | None


def fits(one: SellListRow, two: SellListRow) -> bool:
    """Check whether two readings can be the same row. An unsure one fits when its other numbers do.

    Args:
        one: One reading.
        two: The other one.

    Returns:
        Whether they agree.
    """
    return one.ducats == two.ducats and (one.item is None or two.item is None or (one.item == two.item and one.count == two.count))


def find_places(known: list[SellListRow], rows: list[SellListRow]) -> list[int]:
    """Find where the rows in view can be in the known list. They may reach past its ends.

    Args:
        known: The known rows.
        rows: The rows in view.

    Returns:
        Every possible place of the first row in view, negative when the view begins above the known list.
    """
    places = []
    for place in range(1 - len(rows), len(known)):
        pairs = [(known[place + index], row) for index, row in enumerate(rows) if 0 <= place + index < len(known)]
        # One sure name has to match, because many rows are worth the same.
        if all(fits(*pair) for pair in pairs) and any(old.item and old.item == new.item for old, new in pairs):
            places.append(place)
    return places


class SellList:
    """Remembers the sell list's rows across scrolling."""

    def __init__(self) -> None:
        """Start with nothing known."""
        self._rows: list[SellListRow] = []
        # Whether the known list begins with the sell list's first row and ends with its last.
        self._has_first = False
        self._has_last = False
        self._total: int | None = None

    @property
    def _is_trusted(self) -> bool:
        """Whether the whole sell list is known and agrees with the game's own number."""
        return self._has_first and self._has_last and self._total is not None and sum(row.ducats or 0 for row in self._rows) == self._total

    def update(self, rows: list[SellListRow], total: int, at_top: bool, at_bottom: bool, book: PriceBook, limits: dict[int, int]) -> SellListView:
        """Take in what the sell list shows now.

        Args:
            rows: The rows in view.
            total: The game's `TOTAL`.
            at_top: Whether the first row in view is the sell list's first.
            at_bottom: Whether the last row in view is its last.
            book: The saved prices.
            limits: From how many platinum on a part is marked, by its ducats.

        Returns:
            What is known now.
        """
        place = None
        if at_top and at_bottom:
            # Everything is in view. A name that the mouse covers right now is still the one from before.
            same = total == self._total and len(rows) == len(self._rows) and all(fits(*pair) for pair in zip(rows, self._rows, strict=True))
            self._rows = [new if new.item or not same else old for new, old in zip(rows, self._rows, strict=True)] if same else list(rows)
            self._has_first = self._has_last = True
            place = 0
        elif total == self._total:
            place = self._join(rows, at_top, at_bottom)
        elif self._is_trusted:
            place = self._explain(rows, total, at_top, at_bottom)
            place = self._append(rows, at_top, at_bottom) if place is None and total > (self._total or 0) else place
        if place is not None and self._has_first and self._has_last and sum(row.ducats or 0 for row in self._rows) != total:
            # Every row is known and they still do not add up, so one of them is out of date.
            place = None
        if place is None:
            self._rows, self._has_first, self._has_last, place = list(rows), at_top, at_bottom, 0
        self._total = total
        return self._describe(place, len(rows), book, limits)

    def _join(self, rows: list[SellListRow], at_top: bool, at_bottom: bool) -> int | None:
        """Lay the rows in view over the known list and add the new ones.

        Args:
            rows: The rows in view.
            at_top: Whether they begin with the sell list's first.
            at_bottom: Whether they end with its last.

        Returns:
            Where the view is in the list, or `None` when it fits nowhere or in several places.
        """
        places = [place for place in find_places(self._rows, rows) if self._agrees(self._rows, place, len(rows), at_top, at_bottom)]
        if len(places) != 1:
            return None
        place = places[0]
        before, after = rows[: max(0, -place)], rows[len(self._rows) - place :] if place + len(rows) > len(self._rows) else []
        merged = list(self._rows)
        for index, row in enumerate(rows):
            if 0 <= place + index < len(merged) and merged[place + index].item is None:
                merged[place + index] = row
        self._rows = [*before, *merged, *after]
        self._has_first, self._has_last = self._has_first or at_top, self._has_last or at_bottom
        return max(0, place)

    def _agrees(self, known: list[SellListRow], place: int, length: int, at_top: bool, at_bottom: bool) -> bool:
        """Check a place against the scrollbar and the known ends.

        Args:
            known: The list.
            place: Where the view would begin in it.
            length: How many rows are in view.
            at_top: Whether the scrollbar is at its top.
            at_bottom: Whether it is at its bottom.

        Returns:
            Whether that can be.
        """
        end = place + length
        top = (place <= 0 if at_top else True) and (not self._has_first or (place == 0 if at_top else place > 0))
        bottom = (end >= len(known) if at_bottom else True) and (not self._has_last or (end == len(known) if at_bottom else end < len(known)))
        return top and bottom

    def _explain(self, rows: list[SellListRow], total: int, at_top: bool, at_bottom: bool) -> int | None:
        """Find the one change in view that explains the game's new total: a row that came, went or changed its count.

        Args:
            rows: The rows in view.
            total: The game's new `TOTAL`.
            at_top: Whether the view begins with the sell list's first row.
            at_bottom: Whether it ends with the last.

        Returns:
            Where the view is in the changed list, or `None` when the change cannot be seen. Then nothing about the rest is sure.
        """
        old, change = self._rows, total - (self._total or 0)
        # A part has one row at most, so one that is known already did not come. An unsure row proves nothing.
        there = {row.item for row in old}
        fresh = [row for row in rows if row.item and row.item not in there and row.ducats == change]
        for index in range(len(old) + 1):
            came = [([*old[:index], row, *old[index:]], (index,)) for row in fresh]
            went = [([*old[:index], *old[index + 1 :]], (index - 1, index))] if index < len(old) and old[index].ducats == -change else []
            turned = [([*old[:index], row, *old[index + 1 :]], (index,)) for row in rows if index < len(old) and row.item and row.item == old[index].item and row.count != old[index].count]
            for new, proof in came + went + turned:
                if sum(row.ducats or 0 for row in new) != total:
                    continue
                for place in find_places(new, rows):
                    end = place + len(rows)
                    # What proves the change has to be in view: the row itself, or both rows around the gap. The list's ends count as seen.
                    seen = all(place <= spot < end or spot in (-1, len(new)) for spot in proof) and any(place <= spot < end for spot in proof)
                    if place >= 0 and end <= len(new) and seen and self._agrees(new, place, len(rows), at_top, at_bottom):
                        self._rows = new
                        return place
        return None

    def _append(self, rows: list[SellListRow], at_top: bool, at_bottom: bool) -> int | None:
        """Take in that a part came while the sell list's end is out of view. The game puts new parts at the end, so the other rows are still right.

        Args:
            rows: The rows in view.
            at_top: Whether the view begins with the sell list's first row.
            at_bottom: Whether it ends with the last.

        Returns:
            Where the view is in the list, or `None` when the view itself changed.
        """
        places = [place for place in find_places(self._rows, rows) if place >= 0 and place + len(rows) <= len(self._rows) and (place == 0) == at_top]
        if at_bottom or len(places) != 1:
            return None
        self._has_last = False
        return places[0]

    def _describe(self, place: int, length: int, book: PriceBook, limits: dict[int, int]) -> SellListView:
        """Add the prices.

        Args:
            place: Where the view is in the list.
            length: How many rows are in view.
            book: The saved prices.
            limits: From how many platinum on a part is marked, by its ducats.

        Returns:
            What is known now.
        """
        prices = [(row, book.get(row.item.name) if row.item else None) for row in self._rows]
        unpriced = sum(price is None for _, price in prices)
        marked = sum(is_marked(row.item, price, limits) for row, price in prices)
        weak = any(find_note(Reward(0, row.item, 0, price)) in WEAK_NOTES for row, price in prices)
        platinum = sum(price.whole * row.count for row, price in prices if price) if self._is_trusted and not unpriced else None
        return SellListView(self._rows[place : place + length], self._is_trusted, marked, unpriced, platinum, weak, min((price.fetched_at for _, price in prices if price), default=None))


def make_sell_list_part(view: SellListView, panel: Panel, width: int, scale: float, book: PriceBook, limits: dict[int, int]) -> dict:
    """Describe the sell list's labels for the overlay.

    Args:
        view: What is known about the sell list.
        panel: Where it is.
        width: The game window's width in pixels.
        scale: Pixels per unit.
        book: The saved prices.
        limits: From how many platinum on a part is marked, by its ducats.

    Returns:
        The `sell_list`, `total` and `warning` of the `kiosk_read` event.
    """
    if not view.rows:
        return NO_SELL_LIST
    left, height = panel.right + CHIP_GAP * scale, CHIP_HEIGHT * scale
    room = width - CHIP_MARGIN * scale - left
    chips = []
    for index, row in enumerate(view.rows):
        price = book.get(row.item.name) if row.item else None
        note = find_note(Reward(0, row.item, 0, price))
        chips.append(
            {
                "left": left,
                "top": panel.first_y + index * panel.row - height / 2,
                "width": room,
                "height": height,
                "platinum": price and price.whole * row.count,
                "note": note,
                "amber": is_marked(row.item, price, limits),
                "weak": note in WEAK_NOTES,
            }
        )
    state = "not_all_read" if not view.trusted else "no_price" if view.unpriced else "sum"
    tall = TOTAL_HEIGHT * scale
    total = {"left": left, "top": panel.total_y - tall / 2, "width": room, "height": tall, "state": state, "platinum": view.platinum, "weak": view.weak, "missing": view.unpriced}
    kind = ("exact" if state == "sum" else "at_least") if view.marked else None if view.trusted else "unread"
    warning = None
    if kind:
        # Rows without a price are only worth a word when nothing else is missing.
        missing = view.unpriced if view.trusted else 0
        place = {"left": panel.left, "top": panel.first_y - WARNING_ABOVE * scale, "width": panel.right - panel.left, "height": WARNING_HEIGHT * scale}
        warning = {**place, "kind": kind, "count": view.marked, "missing": missing}
    return {"sell_list": chips, "total": total, "warning": warning, "oldest": view.oldest}


def hide_sum(part: dict) -> dict:
    """Take the numbers about the whole sell list back, because a row came that cannot be read yet.

    Args:
        part: The last answer of `make_sell_list_part`.

    Returns:
        The same with `not all read` in place of the sum, and a warning that promises no more than it knows.
    """
    if not part["total"]:
        return part
    count = part["warning"]["count"] if part["warning"] else 0
    warning = {**part["warning"], "kind": "at_least" if count else "unread", "missing": 0} if part["warning"] else None
    return {**part, "total": {**part["total"], "state": "not_all_read", "platinum": None}, "warning": warning}
