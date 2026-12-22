"""Turn a full reward screenshot into a fixture for finding the picked card, safe to commit.

Only a thin band along the top edge of the cards is kept, which is far above the player names. Still open the result and check it before committing.
Run: python -m tools.make_corners SHOT.png hud90 --hud 0.9 --picked 2
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from api.capture.window import GameWindow
from api.catalog.catalog import load_bundled
from api.catalog.match import Matcher
from api.events import make_read_event
from api.history.picks import corner_boxes
from api.layout.fit import Window
from api.layout.fit import strip_area
from api.ocr.engine import OcrEngine
from api.pipeline import Strip
from api.pipeline import read_rewards
from api.prices.book import PriceBook

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "corners"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Crop a reward screenshot to the corners that show the pick.")
    parser.add_argument("image", type=Path, help="full screenshot of the game window")
    parser.add_argument("name", help="name of the fixture files, without an extension")
    parser.add_argument("--hud", type=float, default=1.0, help="HUD scale the screenshot was taken at, where 1.0 is 100%%")
    parser.add_argument("--picked", type=int, required=True, help="the picked card's place from the left, starting at 0")
    args = parser.parse_args()

    screenshot = Image.open(args.image).convert("RGB")
    window = Window(*screenshot.size)
    area = strip_area(window)
    # The pipeline works with blue first, as Windows hands out the screen.
    pixels = np.array(screenshot.crop(tuple(area)))[:, :, ::-1].copy()
    reading = read_rewards(Strip(pixels, int(area.left), int(area.top)), window, args.hud, OcrEngine(), Matcher(load_bundled()), PriceBook())
    if not reading.rewards:
        sys.exit("No rewards found. Is the HUD scale right?")
    event = make_read_event(1, reading, None, GameWindow(0, 0, 0, *window), None, "platinum")
    boxes = corner_boxes(event["cards"], event["scale"])
    cards = [{side: card[side] for side in ("left", "top", "width", "height")} for card in event["cards"]]
    spec = {"window": list(window), "scale": event["scale"], "picked": args.picked, "cards": cards}
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    screenshot.crop((boxes[0].left, boxes[0].top, boxes[-1].right, boxes[-1].bottom)).save(FIXTURE_DIR / f"{args.name}.png")
    (FIXTURE_DIR / f"{args.name}.json").write_text(json.dumps(spec, indent=4) + "\n", encoding="utf-8")
    print(f"Wrote {args.name}: {len(cards)} cards, scale {event['scale']:.3f}")
