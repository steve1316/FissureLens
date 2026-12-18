"""Download the four item pictures of the editor's preview.

They are Digital Extremes' art, so the app does not contain them. Each player's copy gets them once from Warframe's Public Export, which is made for
apps like this one, and keeps them in the cache folder. Without them the preview shows cards with a title only.
"""

import logging
from pathlib import Path

import httpx

from api.client import REPLY_ERRORS

# The end of each address changes when the game's art does. The current ones are in the export's `ExportManifest.json`.
EXPORT_URL = "https://content.warframe.com/PublicExport/Lotus/Interface/Icons/StoreIcons/Resources/CraftingComponents"
# `src/editor/Preview.tsx` asks for them by these names.
PICTURES = {
    "handle": "GenericWeaponPrimeHilt.png!00_ihtwFbLEijS1gVINi9E6Yg",
    "barrel": "GenericGunPrimeBarrel.png!00_ZZsAmAfwFTmjwBVCG7wJEw",
    "blade": "GenericWeaponPrimeBlade.png!00_da-EkzEx0j5dzLCUAIpytA",
    "chassis": "GenericWarframePrimeChassis.png!00_sHNk6ReGrY7zIKRqwgGeLQ",
}
# What every PNG file starts with.
PNG_START = b"\x89PNG\r\n\x1a\n"

log = logging.getLogger("fissurelens")


def find_picture(folder: Path, name: str) -> Path | None:
    """Find a downloaded picture.

    Args:
        folder: The folder that `fetch_pictures` writes to.
        name: One of the names in `PICTURES`. Anything else finds nothing, because it comes from a request.

    Returns:
        The file, or `None` when there is none.
    """
    path = folder / f"{name}.png"
    return path if name in PICTURES and path.exists() else None


def fetch_pictures(folder: Path, client: httpx.Client) -> None:
    """Download the pictures that are missing. A failure is only logged, because the next round tries again.

    Args:
        folder: Where to keep them. It is created if needed.
        client: The app's HTTP client.
    """
    try:
        for name, address in PICTURES.items():
            if find_picture(folder, name):
                continue
            content = client.get(f"{EXPORT_URL}/{address}").raise_for_status().content
            if not content.startswith(PNG_START):
                raise ValueError(f"{name} is not a PNG file")
            folder.mkdir(parents=True, exist_ok=True)
            part = folder / f"{name}.part"
            part.write_bytes(content)
            part.replace(folder / f"{name}.png")
    except (*REPLY_ERRORS, OSError) as error:
        log.warning("The preview's pictures are missing: %r", error)
