"""Turn a full reward screenshot into a test fixture that is safe to commit.

Only the strip with the reward titles is kept, because player names sit right below it. Still open the result and check it before committing.
Run: python -m tools.make_fixture SHOT.png hud90 --hud 0.9 --names "Paris Prime Grip" "Fang Prime Blueprint"
"""

import argparse
import json
from pathlib import Path

from PIL import Image

from api.layout.fit import Window
from api.layout.fit import strip_area

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "rewards"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Crop a reward screenshot to a fixture without player names.")
    parser.add_argument("image", type=Path, help="full screenshot of the game window")
    parser.add_argument("name", help="name of the fixture files, without an extension")
    parser.add_argument("--hud", type=float, default=1.0, help="HUD scale the screenshot was taken at, where 1.0 is 100%%")
    parser.add_argument("--theme", default="unknown", help="UI theme in the screenshot")
    parser.add_argument("--hdr", action="store_true", help="the screenshot was taken with HDR on")
    parser.add_argument("--names", nargs="+", required=True, help="reward names from left to right, as the catalog spells them")
    args = parser.parse_args()

    screenshot = Image.open(args.image).convert("RGB")
    area = strip_area(Window(*screenshot.size))
    spec = {"window": list(screenshot.size), "origin": [area.left, area.top], "hud": args.hud, "theme": args.theme, "hdr": args.hdr, "names": args.names}
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    screenshot.crop(tuple(area)).save(FIXTURE_DIR / f"{args.name}.png")
    (FIXTURE_DIR / f"{args.name}.json").write_text(json.dumps(spec, indent=4) + "\n", encoding="utf-8")
    print(f"Wrote {args.name}: {int(area.right - area.left)}x{int(area.bottom - area.top)} px, {len(args.names)} titles")
