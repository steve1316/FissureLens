"""Download the reward list and prices into the app's own database.

It does what the app will do once per launch, so a second run within 8 hours requests almost nothing. Stopping it halfway keeps what was saved.
Run: python -m tools.build_prices [--limit 20] [--db PATH]
"""

import argparse
import sys
import time
from pathlib import Path

from api.catalog.catalog import refresh_catalog
from api.client import create_client
from api.prices.book import PriceBook
from api.prices.build import build_sold
from api.prices.build import refresh_asking
from api.prices.build import sold_queue
from api.store.db import DB_NAME
from api.store.db import default_data_dir
from api.store.db import open_db

PROGRESS_STEP = 50


def print_progress(done: int, total: int) -> None:
    """Print a line now and then.

    Args:
        done: Items handled so far.
        total: Items in this run.
    """
    if done % PROGRESS_STEP == 0 or done == total:
        print(f"  {done} of {total}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download the reward list and prices.")
    parser.add_argument("--limit", type=int, help="request at most this many sold prices")
    parser.add_argument("--db", type=Path, default=default_data_dir() / DB_NAME, help="database file, with the name cache in a folder next to it")
    args = parser.parse_args()

    started = time.monotonic()
    db = open_db(args.db)
    with create_client() as client:
        items = refresh_catalog(args.db.parent / "cache", client, time.time())
        book = PriceBook.load(db)
        asking = refresh_asking(client, db, book, items, time.time())
        queue = sold_queue(book, items, time.time())[: args.limit]
        print(f"{len(items)} rewards, {asking} new asking prices, {len(queue)} sold prices to get: {', '.join(item.name for item in queue[:3])}", flush=True)
        result = build_sold(client, db, book, queue, time.time, print_progress)
    db.close()
    print(f"Saved {result.saved}, {result.left} left, stopped: {result.stopped}, retry after: {result.retry_after_s}, {time.monotonic() - started:.0f} s")
    sys.exit(1 if result.stopped else 0)
