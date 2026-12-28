"""Read every saved picture of the Ducat Kiosk and report what was found and how long it took.

It prints one line per picture: whether the kiosk was recognized, the grid's columns and whole rows, where the first whole row starts, how many
names were read, unsure or blank, and the median and worst time over a few runs. Finding the kiosk and reading its names are timed apart, and the
names are read with nothing remembered. Pictures that are not a whole game window, such as the `*_crop.png` ones, are skipped.
Run: python -m tools.replay_kiosk [--folder .superpowers/kiosk/shots] [--hud 1.0] [--runs 5] [--names]
"""

import argparse
import statistics
import sys
import time
from pathlib import Path

import cv2

from api.catalog.catalog import load_bundled
from api.catalog.match import Matcher
from api.kiosk.names import NameReader
from api.kiosk.places import find_kiosk
from api.layout.fit import Window
from api.layout.fit import base_scale
from api.ocr.engine import OcrEngine

# Where the kiosk pictures live. The folder is never added to git.
SHOTS = Path(".superpowers/kiosk/shots")
# Pictures narrower than this are cut-outs and not a whole game window.
MIN_WIDTH = 1280

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Read every saved picture of the Ducat Kiosk.")
    parser.add_argument("--folder", type=Path, default=SHOTS, help="where the pictures are")
    parser.add_argument("--hud", type=float, default=1.0, help="the HUD scale to expect, where 1.0 is 100%%. A wrong one must still work")
    parser.add_argument("--runs", type=int, default=5, help="how often each picture is read for its time")
    parser.add_argument("--names", action="store_true", help="also print every name that was read, row by row")
    args = parser.parse_args()

    engine = OcrEngine()
    engine.warm_up()
    matcher = Matcher(load_bundled())
    paths = sorted(args.folder.glob("*.png"))
    if not paths:
        print(f"No pictures in {args.folder}")
        sys.exit(1)
    found = f"{'picture':30} {'kiosk':5} {'cols':>4} {'rows':>4} {'left':>6} {'top':>6} {'tile':>6} {'hud':>5} {'find':>7} {'worst':>7}"
    print(f"{found} | {'named':>5} {'unsure':>6} {'blank':>5} {'read':>7} {'worst':>7}")
    for path in paths:
        pixels = cv2.imread(str(path))
        if pixels is None or "_crop" in path.stem or pixels.shape[1] < MIN_WIDTH:
            print(f"{path.stem:34} skipped")
            continue
        window = Window(pixels.shape[1], pixels.shape[0])
        times = []
        kiosk = None
        for _ in range(args.runs):
            started = time.perf_counter()
            kiosk = find_kiosk(engine, pixels, window, args.hud)
            times.append((time.perf_counter() - started) * 1000)
        find = f"{statistics.median(times):5.0f}ms {max(times):5.0f}ms"
        if kiosk is None:
            print(f"{path.stem:30} {'no':5} {'':>4} {'':>4} {'':>6} {'':>6} {'':>6} {'':>5} {find}")
            continue
        grid = kiosk.grid
        hud = kiosk.scale / base_scale(window)
        if grid is None:
            print(f"{path.stem:30} {'yes':5} {'-':>4} {'-':>4} {'-':>6} {'-':>6} {'-':>6} {hud:5.2f} {find}")
            continue
        times, reads = [], []
        for _ in range(args.runs):
            started = time.perf_counter()
            reads = NameReader(engine, matcher).read(pixels, grid)
            times.append((time.perf_counter() - started) * 1000)
        named, blank = sum(read.item is not None for read in reads), sum(read.blank for read in reads)
        places = f"{grid.columns:>4} {grid.rows:>4} {grid.left:6.1f} {grid.top:6.1f} {grid.tile:6.1f}"
        print(f"{path.stem:30} {'yes':5} {places} {hud:5.2f} {find} | {named:>5} {len(reads) - named - blank:>6} {blank:>5} {statistics.median(times):5.0f}ms {max(times):5.0f}ms")
        if args.names:
            for row in range(grid.rows):
                print("    " + " | ".join("(blank)" if read.blank else read.item.name if read.item else "(unsure)" for read in reads if read.row == row))
    sys.exit(0)
