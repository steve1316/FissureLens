"""Match the text of a title to a relic reward, or say unsure.

The list of rewards is closed, so a few misread letters are fine. A wrong name is worse than none, so a match must be exact, or close and clearly
ahead of every other reward. Most of a name is shared with other rewards (`Prime Blueprint`), so the part that is not shared is also checked alone.
"""

from typing import NamedTuple

from rapidfuzz import fuzz
from rapidfuzz import process
from rapidfuzz.distance import Levenshtein

from api.catalog.catalog import Item
from api.ocr.engine import Line
from api.ocr.titles import TitleText

# Lowest score, out of 100, that can be accepted.
MIN_SCORE = 90
# How far the best item must be ahead of the next one. Exact matches skip this, because a perfect `Gara` leads `Garuda` by only 3.4.
MIN_LEAD = 5
EXACT = 100
# Names this short must match exactly, because unreadable titles tend to come out as a few stray letters.
SHORT_NAME = 4
# How sure the reader must be of a short name.
SHORT_READ_SCORE = 0.8
# How many letters of the part before `Prime` may be wrong.
MAX_HEAD_EDITS = 1


class Match(NamedTuple):
    """The answer for one title."""

    # `None` means unsure.
    item: Item | None
    # How well the text fits the best item, 0 to 100, even when unsure.
    score: float


def name_key(text: str) -> str:
    """Reduce a name to what matters when comparing, since the reader can drop spaces.

    Args:
        text: A reward name or a line that was read.

    Returns:
        The letters and digits, in lower case.
    """
    return "".join(letter for letter in text.lower() if letter.isalnum())


def head_fits(query: str, key: str) -> bool:
    """Check the part of a name that comes before `Prime`, such as `Strun`. The rest of the name hides a mistake there from the score.

    Args:
        query: The key of the text that was read.
        key: The key of the reward it may name.

    Returns:
        Whether the text starts with that part, give or take one letter. A short one must be exact.
    """
    head = key.partition("prime")[0]
    if len(head) <= SHORT_NAME:
        return query.startswith(head)
    # A lost or added letter moves the end of the part, so one letter less and one more are tried too.
    return any(Levenshtein.distance(query[:size], head) <= MAX_HEAD_EDITS for size in range(len(head) - 1, len(head) + 2))


class Matcher:
    """Finds the reward that a title names."""

    def __init__(self, items: list[Item]) -> None:
        """Prepare the list of names.

        Args:
            items: Every possible reward.
        """
        # Never add a key without "Blueprint". The game draws the word, and a short key turns a lost line into a wrong item.
        self._items = {name_key(item.name): item for item in items}

    def match(self, title: TitleText) -> Match:
        """Find the reward that a title names.

        Args:
            title: The two lines of the title.

        Returns:
            The reward and its score. The item is `None` when the title is not clear enough.
        """
        return self.match_lines([title.top, title.bottom])

    def match_lines(self, lines: list[Line]) -> Match:
        """Find the reward that a name of several lines means. The Ducat Kiosk writes names on up to three lines.

        Args:
            lines: The lines from top to bottom. The last one is always part of the name, and empty ones above it end the name.

        Returns:
            The reward and its score. The item is `None` when the name is not clear enough.
        """
        keys = [name_key(line.text) for line in lines]
        if not keys or not keys[-1]:
            return Match(None, 0)
        # A line further up may hold stray marks from the item's picture, so every ending is tried: the last line alone, the last two, and so on.
        queries: list[tuple[str, float]] = []
        for first in range(len(lines) - 1, -1, -1):
            if not keys[first]:
                break
            queries.append(("".join(keys[first:]), min(line.score for line in lines[first:])))

        scores: dict[str, float] = {}
        for query, read_score in queries:
            if len(query) <= SHORT_NAME:
                found = [(query, EXACT)] if query in self._items and read_score >= SHORT_READ_SCORE else []
            else:
                found = [(key, score) for key, score, _ in process.extract(query, self._items.keys(), scorer=fuzz.ratio, limit=2)]
            for key, score in found:
                scores[key] = max(score, scores.get(key, 0))
        if not scores:
            return Match(None, 0)

        # If both queries fit perfectly, the longer name explains both lines.
        ranked = sorted(scores, key=lambda key: (scores[key], len(key)), reverse=True)
        best = scores[ranked[0]]
        lead = best - (scores[ranked[1]] if len(ranked) > 1 else 0)
        close = best >= MIN_SCORE and lead >= MIN_LEAD and any(head_fits(query, ranked[0]) for query, _ in queries)
        sure = best == EXACT or close
        return Match(self._items[ranked[0]] if sure else None, best)
