"""Write the reward history as a CSV file, with one line per offer."""

import csv
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from api.history import store
from api.history.store import Offer
from api.prices.book import SOLD

HEADER = ("run_started", "reward_time", "position", "item", "platinum", "price_kind", "note", "ducats", "recent_sales", "price_age_hours", "picked", "pick_source")
# How the file spells each way of knowing the pick.
SOURCES = {store.SEEN: "seen", store.ASSUMED_BEST: "assumed best", store.ASSUMED_LEFT: "assumed far left", store.PLAYER: "set by you"}
SECONDS_PER_HOUR = 3600


def format_time(at: float) -> str:
    """Write a time the way spreadsheets understand it.

    Args:
        at: A Unix time.

    Returns:
        The computer's local time, such as `2026-12-18 21:05`.
    """
    return f"{datetime.fromtimestamp(at):%Y-%m-%d %H:%M}"


def write_csv(rows: Iterable[tuple], path: Path) -> None:
    """Write the file. It starts with a byte order mark, because Excel needs one to read UTF-8.

    Args:
        rows: What `store.export_rows` gives.
        path: The file. It is replaced if it exists.

    Raises:
        OSError: If the file cannot be written.
    """
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(HEADER)
        for run_started, opened_at, pick, source, price_age_s, *fields in rows:
            offer = Offer(*fields)
            has_price = offer.platinum is not None
            writer.writerow(
                (
                    format_time(run_started),
                    format_time(opened_at),
                    offer.position + 1,
                    offer.item,
                    f"{offer.platinum:.10g}" if has_price else None,
                    offer.price_kind,
                    offer.note,
                    offer.ducats,
                    # With an asking price this counts copies on offer, not sales.
                    offer.volume if offer.price_kind == SOLD else None,
                    round(price_age_s / SECONDS_PER_HOUR, 1) if has_price and price_age_s is not None else None,
                    "yes" if offer.position == pick else "no",
                    SOURCES[source],
                )
            )
