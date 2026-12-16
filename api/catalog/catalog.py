"""The closed list of things a relic can give.

Reward names come from the public drop tables and are joined to warframe.market by name. The list is refreshed at most once every 24 hours. If that
fails, the last good copy is used, and `bundled.json` covers a first start with no network.
"""

import json
from pathlib import Path
from typing import NamedTuple

import httpx

from api.client import MARKET_URL
from api.client import REPLY_ERRORS
from api.client import get_json

RELICS_URL = "https://drops.warframestat.us/data/relics.json"
VERSIONS_URL = f"{MARKET_URL}/v2/versions"
ITEMS_URL = f"{MARKET_URL}/v2/items"
CATALOG_LIFETIME_S = 24 * 3600
BUNDLED_FILE = Path(__file__).resolve().parent / "bundled.json"
# The only rewards that cannot be traded. Any other one that the market does not list is too new for it.
NOT_TRADABLE = {"1200X Kuva", "2X Forma Blueprint", "Exilus Weapon Adapter Blueprint", "Forma Blueprint", "Riven Sliver"}

# Files in the cache folder. The state is written last, so a half-finished refresh is never trusted.
RELICS_FILE = "relics.json"
ITEMS_FILE = "market_items.json"
STATE_FILE = "catalog_state.json"

# What a bad download or a full disk raises.
REFRESH_ERRORS = (*REPLY_ERRORS, OSError)


class Item(NamedTuple):
    """One possible relic reward."""

    # The English name, as the drop tables spell it.
    name: str
    # The item's name in warframe.market addresses. `None` means that it is not listed there.
    slug: str | None
    # The item's id on warframe.market.
    market_id: str | None
    # What Baro's kiosk pays for it, or 0.
    ducats: int
    # Whether every relic that gives it has stopped dropping.
    vaulted: bool


class CatalogState(NamedTuple):
    """What the cached files were built from."""

    # When the sources were last checked, in seconds since 1970.
    checked_at: float
    # The ETag that came with the relic list, or an empty string.
    relics_etag: str
    # The version that warframe.market gave its item list.
    items_version: str


class Cache(NamedTuple):
    """The last good downloads."""

    state: CatalogState
    relics: dict
    market_items: dict
    # The list built from them.
    items: list[Item]


def build_catalog(relics: dict, market_items: dict) -> list[Item]:
    """Join the relic rewards to their warframe.market entries.

    Args:
        relics: The content of `relics.json`.
        market_items: The content of `/v2/items`.

    Returns:
        Every reward once, sorted by name.

    Raises:
        ValueError: If no reward could be traded, which means that a source changed its format.
    """
    market = {entry["i18n"]["en"]["name"]: entry for entry in market_items["data"]}
    # Only the relics themselves are marked as vaulted. One that the market does not know counts as still dropping.
    vaulted_relics = {name.casefold() for name, entry in market.items() if entry.get("vaulted")}
    names, still_dropping = set(), set()
    for relic in relics["relics"]:
        rewards = {reward["itemName"] for reward in relic["rewards"]}
        names |= rewards
        if f"{relic.get('tier')} {relic.get('relicName')} Relic".casefold() not in vaulted_relics:
            still_dropping |= rewards
    items = []
    for name in sorted(names):
        entry = market.get(name, {})
        items.append(Item(name, entry.get("slug"), entry.get("id"), entry.get("ducats") or 0, name not in still_dropping))
    if not any(item.slug for item in items):
        raise ValueError("No relic reward matches a warframe.market item")
    return items


def load_bundled() -> list[Item]:
    """Load the list that ships with the app.

    Returns:
        Every reward, sorted by name.
    """
    return [Item(*row) for row in json.loads(BUNDLED_FILE.read_text(encoding="utf-8"))]


def save_json(path: Path, content: object) -> None:
    """Write a file in one go, so a crash never leaves half of it.

    Args:
        path: Where to write.
        content: What to write.
    """
    part = path.with_suffix(".part")
    part.write_text(json.dumps(content), encoding="utf-8")
    part.replace(path)


def load_cached(cache_dir: Path) -> Cache | None:
    """Load the last good downloads.

    Args:
        cache_dir: The folder that `refresh_catalog` writes to.

    Returns:
        The downloads, or `None` when any of them is missing or damaged.
    """
    try:
        state, relics, market_items = (json.loads((cache_dir / name).read_text(encoding="utf-8")) for name in (STATE_FILE, RELICS_FILE, ITEMS_FILE))
        return Cache(CatalogState(**state), relics, market_items, build_catalog(relics, market_items))
    except REFRESH_ERRORS:
        return None


def refresh_catalog(cache_dir: Path, client: httpx.Client, now: float) -> list[Item]:
    """Get the current reward list, and download only what is old and changed.

    Args:
        cache_dir: Folder for the cached downloads. It is created if needed.
        client: The app's HTTP client.
        now: The current time in seconds since 1970.

    Returns:
        The newest list that could be had: downloaded, cached or bundled.
    """
    cached = load_cached(cache_dir)
    state, relics, market_items, _ = cached or Cache(CatalogState(0, "", ""), {}, {}, [])
    if cached and 0 <= now - state.checked_at < CATALOG_LIFETIME_S:
        return cached.items
    try:
        reply = client.get(RELICS_URL, headers={"If-None-Match": state.relics_etag} if state.relics_etag else {})
        if reply.status_code != httpx.codes.NOT_MODIFIED:
            relics = reply.raise_for_status().json()
        version = get_json(client, VERSIONS_URL)["data"]["collections"]["items"]
        if version != state.items_version:
            market_items = get_json(client, ITEMS_URL)
        items = build_catalog(relics, market_items)
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / STATE_FILE).unlink(missing_ok=True)
        save_json(cache_dir / RELICS_FILE, relics)
        save_json(cache_dir / ITEMS_FILE, market_items)
        save_json(cache_dir / STATE_FILE, CatalogState(now, reply.headers.get("ETag", state.relics_etag), version)._asdict())
        return items
    except REFRESH_ERRORS:
        return cached.items if cached else load_bundled()
