"""Save and read the reward history. All of its SQL is here.

A run is one sitting of the game. It has reward screens, and each screen has the offers with the prices of that moment. The rows are never priced
again, so old totals do not follow the market. Every function takes an open connection, and the ones that write commit by themselves.
"""

import sqlite3
from collections.abc import Iterator
from typing import NamedTuple

# How the pick is known. Both assumed kinds start with `ASSUMED`, and the SQL below counts on that.
ASSUMED = "assumed"
# The corner mark was seen on the card.
SEEN = "seen"
# The mark was not caught, so it counts the card that the overlay called the best one.
ASSUMED_BEST = "assumed_best"
# The cards were in view all the time without a mark, and then the game takes the far left one.
ASSUMED_LEFT = "assumed_left"
# The player set it in the History window.
PLAYER = "player"

# Every screen with the offer that was picked.
PICKS = "reward_screen AS s JOIN offer AS o ON o.screen_id = s.id AND o.position = s.pick"
# Platinum, how much of it is assumed, and ducats. A pick without a price adds nothing.
# Every price counts in whole platinum, like `Price.whole`, so that the sum is the one of the numbers in the window.
WHOLE = "MAX(1, CAST(o.platinum + 0.5 AS INTEGER))"
SUMS = f"COALESCE(SUM({WHOLE}), 0), COALESCE(SUM(CASE WHEN s.pick_source LIKE '{ASSUMED}%' THEN {WHOLE} END), 0), COALESCE(SUM(o.ducats), 0)"


class Offer(NamedTuple):
    """One reward on a screen, with its price at that moment."""

    # Its place from the left, starting at 0.
    position: int
    # `None` when the title was not read well enough. Then there is no price either.
    item: str | None
    # `None` when there is no price.
    platinum: float | None
    # `sold` for what players paid, or `asking` for what sellers want.
    price_kind: str | None
    # What to be careful about, as in `api.events.Card`.
    note: str | None
    ducats: int | None
    # Copies sold lately, or on offer when the price is an asking price.
    volume: int | None


# The fields of `Offer`, for a query that calls its table `o`.
OFFER_COLUMNS = ", ".join(f"o.{field}" for field in Offer._fields)


class Totals(NamedTuple):
    """What the picked rewards were worth."""

    platinum: float
    # How much of the platinum comes from picks that nobody saw.
    assumed: float
    ducats: int


class RunSummary(NamedTuple):
    """One run, without its screens."""

    id: int
    # Unix times. The end is `None` while the game still runs.
    started_at: float
    ended_at: float | None
    # How many reward screens it has.
    relics: int
    platinum: float
    assumed: float
    ducats: int


class OpenRun(NamedTuple):
    """A run without an end, and the game that it belongs to."""

    id: int
    pid: int
    game_started_at: float


def find_run(db: sqlite3.Connection, pid: int, game_started_at: float) -> int | None:
    """Find the open run of a running game, such as after the app was restarted.

    Args:
        db: The open database.
        pid: The game's process id.
        game_started_at: When that process started, as a Unix time. Windows uses process ids again.

    Returns:
        The run's id, or `None` when there is none yet.
    """
    query = "SELECT id FROM run WHERE game_pid = ? AND game_started_at = ? AND ended_at IS NULL"
    row = db.execute(query, (pid, game_started_at)).fetchone()
    return row[0] if row else None


def start_run(db: sqlite3.Connection, pid: int, game_started_at: float, started_at: float) -> int:
    """Add a run.

    Args:
        db: The open database.
        pid: The game's process id.
        game_started_at: When that process started, as a Unix time.
        started_at: When the run started. It differs from the game's start only after the player deleted the running run.

    Returns:
        The run's id.
    """
    with db:
        return db.execute("INSERT INTO run (game_pid, game_started_at, started_at) VALUES (?, ?, ?)", (pid, game_started_at, started_at)).lastrowid


def save_screen(db: sqlite3.Connection, run_id: int, opened_at: float, price_age_s: int | None, offers: list[Offer], best: int) -> int:
    """Add a reward screen. Its pick is assumed until something better is known.

    Args:
        db: The open database.
        run_id: The run it belongs to.
        opened_at: When it opened, as a Unix time.
        price_age_s: The age of its oldest price, or `None` when it has no prices.
        offers: Its rewards, left to right.
        best: The place of the reward to assume.

    Returns:
        The screen's id.
    """
    with db:
        query = "INSERT INTO reward_screen (run_id, opened_at, price_age_s, pick, pick_source) VALUES (?, ?, ?, ?, ?)"
        screen_id = db.execute(query, (run_id, opened_at, price_age_s, best, ASSUMED_BEST)).lastrowid
        _add_offers(db, screen_id, offers)
        return screen_id


def replace_offers(db: sqlite3.Connection, screen_id: int, price_age_s: int | None, offers: list[Offer], best: int) -> None:
    """Put a newer reading of the same screen in place of the old one. A pick that was seen or set stays, unless its card is gone.

    Args:
        db: The open database.
        screen_id: The screen.
        price_age_s: The age of its oldest price, or `None` when it has no prices.
        offers: Its rewards, left to right.
        best: The place of the reward to assume.
    """
    with db:
        row = db.execute("SELECT pick, pick_source FROM reward_screen WHERE id = ?", (screen_id,)).fetchone()
        # The player can delete its run at any time.
        if not row:
            return
        pick, source = row
        if source == ASSUMED_BEST or pick >= len(offers):
            pick, source = best, ASSUMED_BEST
        db.execute("UPDATE reward_screen SET price_age_s = ?, pick = ?, pick_source = ? WHERE id = ?", (price_age_s, pick, source, screen_id))
        db.execute("DELETE FROM offer WHERE screen_id = ?", (screen_id,))
        _add_offers(db, screen_id, offers)


def _add_offers(db: sqlite3.Connection, screen_id: int, offers: list[Offer]) -> None:
    """Add a screen's rewards. The caller commits.

    Args:
        db: The open database.
        screen_id: The screen.
        offers: Its rewards.
    """
    query = "INSERT INTO offer (screen_id, position, item, platinum, price_kind, note, ducats, volume) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
    db.executemany(query, [(screen_id, *offer) for offer in offers])


def set_pick(db: sqlite3.Connection, screen_id: int, pick: int, source: str) -> bool:
    """Change which reward was picked. What the player set only gives way to the player.

    Args:
        db: The open database.
        screen_id: The screen.
        pick: The reward's place from the left, starting at 0.
        source: How the pick is known.

    Returns:
        Whether it changed. `False` when the screen or the reward does not exist, or when the player already set it.
    """
    with db:
        query = """
            UPDATE reward_screen SET pick = :pick, pick_source = :source
            WHERE id = :screen AND (pick_source != :player OR :source = :player) AND EXISTS (SELECT 1 FROM offer WHERE screen_id = :screen AND position = :pick)
        """
        return db.execute(query, {"pick": pick, "source": source, "screen": screen_id, "player": PLAYER}).rowcount > 0


def end_run(db: sqlite3.Connection, run_id: int, ended_at: float | None = None) -> None:
    """Mark a run as over.

    Args:
        db: The open database.
        run_id: The run.
        ended_at: When the game closed, as a Unix time. Leave it out when nobody was looking. Then the last screen is the last thing known about it.
    """
    query = "UPDATE run SET ended_at = COALESCE(?, (SELECT MAX(opened_at) FROM reward_screen WHERE run_id = run.id), started_at) WHERE id = ?"
    with db:
        db.execute(query, (ended_at, run_id))


def open_runs(db: sqlite3.Connection) -> list[OpenRun]:
    """List the runs that have no end yet.

    Args:
        db: The open database.

    Returns:
        The runs, oldest first. There is more than one only when the app was closed before the game.
    """
    return [OpenRun(*row) for row in db.execute("SELECT id, game_pid, game_started_at FROM run WHERE ended_at IS NULL ORDER BY id")]


def list_runs(db: sqlite3.Connection, without: int | None = None) -> list[RunSummary]:
    """List every run.

    Args:
        db: The open database.
        without: A run to leave out.

    Returns:
        The runs, newest first.
    """
    query = f"SELECT r.id, r.started_at, r.ended_at, COUNT(s.id), {SUMS} FROM run AS r LEFT JOIN ({PICKS}) ON s.run_id = r.id WHERE r.id IS NOT ? GROUP BY r.id ORDER BY r.started_at DESC, r.id DESC"
    return [RunSummary(*row) for row in db.execute(query, (without,))]


def run_totals(db: sqlite3.Connection, run_id: int) -> Totals | None:
    """Add up one run.

    Args:
        db: The open database.
        run_id: The run.

    Returns:
        Its totals, or `None` when it does not exist.
    """
    if not db.execute("SELECT 1 FROM run WHERE id = ?", (run_id,)).fetchone():
        return None
    return Totals(*db.execute(f"SELECT {SUMS} FROM {PICKS} WHERE s.run_id = ?", (run_id,)).fetchone())


def totals(db: sqlite3.Connection, since: float = 0, without: int | None = None) -> Totals:
    """Add up every screen since a moment.

    Args:
        db: The open database.
        since: A Unix time. Leave it out for all of them.
        without: A run to leave out.

    Returns:
        The totals.
    """
    return Totals(*db.execute(f"SELECT {SUMS} FROM {PICKS} WHERE s.opened_at >= ? AND s.run_id IS NOT ?", (since, without)).fetchone())


def run_screens(db: sqlite3.Connection, run_id: int) -> list[dict] | None:
    """Get everything about one run's screens.

    Args:
        db: The open database.
        run_id: The run.

    Returns:
        The screens, newest first, each with its `offers` from left to right. `None` when the run does not exist.
    """
    if not db.execute("SELECT 1 FROM run WHERE id = ?", (run_id,)).fetchone():
        return None
    query = "SELECT id, opened_at, pick, pick_source FROM reward_screen WHERE run_id = ? ORDER BY opened_at DESC, id DESC"
    screens = {row[0]: dict(zip(("id", "opened_at", "pick", "pick_source"), row, strict=True)) | {"offers": []} for row in db.execute(query, (run_id,))}
    query = f"SELECT o.screen_id, {OFFER_COLUMNS} FROM offer AS o JOIN reward_screen AS s ON s.id = o.screen_id WHERE s.run_id = ? ORDER BY o.position"
    for screen_id, *offer in db.execute(query, (run_id,)):
        screens[screen_id]["offers"].append(Offer(*offer)._asdict())
    return list(screens.values())


def delete_run(db: sqlite3.Connection, run_id: int, clicked_at: float) -> bool:
    """Delete a run with its screens and offers. Screens that opened after the click move to a new run of the same game.

    Args:
        db: The open database.
        run_id: The run.
        clicked_at: When the player clicked on delete, as a Unix time. The window waits with the deletion while it offers Undo.

    Returns:
        Whether it existed.
    """
    with db:
        # No relic can be saved between the steps.
        db.execute("BEGIN IMMEDIATE")
        query = """
            INSERT INTO run (game_pid, game_started_at, started_at, ended_at)
            SELECT r.game_pid, r.game_started_at, MIN(s.opened_at), r.ended_at FROM run AS r JOIN reward_screen AS s ON s.run_id = r.id
            WHERE r.id = :run AND s.opened_at > :clicked_at GROUP BY r.id
        """
        added = db.execute(query, {"run": run_id, "clicked_at": clicked_at})
        if added.rowcount > 0:
            db.execute("UPDATE reward_screen SET run_id = ? WHERE run_id = ? AND opened_at > ?", (added.lastrowid, run_id, clicked_at))
        return db.execute("DELETE FROM run WHERE id = ?", (run_id,)).rowcount > 0


def export_rows(db: sqlite3.Connection, without: int | None = None) -> Iterator[tuple]:
    """Go through every offer for the CSV file, oldest first.

    Args:
        db: The open database.
        without: A run to leave out.

    Yields:
        The run's start, the screen's time, the pick, its source, the age of the prices, then the fields of `Offer`.
    """
    query = f"""
        SELECT r.started_at, s.opened_at, s.pick, s.pick_source, s.price_age_s, {OFFER_COLUMNS}
        FROM run AS r JOIN reward_screen AS s ON s.run_id = r.id JOIN offer AS o ON o.screen_id = s.id
        WHERE r.id IS NOT ?
        ORDER BY r.started_at, r.id, s.opened_at, s.id, o.position
    """
    yield from db.execute(query, (without,))
