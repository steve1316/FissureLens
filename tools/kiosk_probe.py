"""Measure what the game does at the Ducat Kiosk: its log lines and its pictures.

`lines` prints our kiosk signals as they arrive, with the source and how late the log file was. It never prints a log line. `shot` saves the game's
window as a picture for the kiosk fixtures, and refuses when another window covers the game. Quit FissureLens first, because only one program can
listen to the game. The game stays open.
Run: python -m tools.kiosk_probe lines [--seconds 300]
Run: python -m tools.kiosk_probe shot NAME [--delay 8] [--folder .superpowers/kiosk/shots]
"""

import argparse
import sys
import time
from pathlib import Path

import cv2

from api.capture.grab import grab_screen
from api.capture.window import find_game
from api.capture.window import is_hidden
from api.capture.window import use_physical_pixels
from api.layout.config import LOG_FILE
from api.trigger.debug_stream import DebugStream
from api.trigger.lines import KIOSK_SIGNALS
from api.trigger.lines import Signal
from api.trigger.log_tail import LogTail

# Where the kiosk pictures live. The folder is never added to git.
SHOTS = Path(".superpowers/kiosk/shots")
# How many points across and down are checked for another window on top of the game.
COVER_GRID = (8, 6)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Measure the Ducat Kiosk's log lines and save its pictures.")
    commands = parser.add_subparsers(dest="command", required=True)
    lines = commands.add_parser("lines", help="print our kiosk signals as they arrive")
    lines.add_argument("--seconds", type=float, default=300, help="how long to listen")
    shot = commands.add_parser("shot", help="save the game's window as a picture")
    shot.add_argument("name", help="file name without .png, such as hud100_tooltip_last_column")
    shot.add_argument("--folder", type=Path, default=SHOTS, help="where the picture goes")
    shot.add_argument("--delay", type=float, default=0, help="seconds to wait first, to switch back to the game and point at something")
    args = parser.parse_args()

    use_physical_pixels()
    game = find_game()
    if game is None:
        print("The game was not found, or it is minimized.")
        sys.exit(1)

    if args.command == "shot":
        time.sleep(args.delay)
        game = find_game() or game
        across, down = COVER_GRID
        points = [(round(game.width * x / across), round(game.height * y / down)) for x in range(1, across) for y in range(1, down)]
        if is_hidden(game, points):
            print("Another window covers the game. Nothing was saved.")
            sys.exit(3)
        path = args.folder / f"{args.name}.png"
        if path.exists():
            print(f"{path} is already there. Pick another name.")
            sys.exit(4)
        args.folder.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(path), grab_screen(game.left, game.top, game.width, game.height))
        print(f"Saved {path} ({game.width}x{game.height})")
        sys.exit(0)

    started = time.monotonic()
    # When the stream last gave each signal, to say how late the log file repeats it.
    on_stream: dict[Signal, float] = {}

    def show(source: str, signal: Signal) -> None:
        """Print one kiosk signal, and nothing for the reward screen's.

        Args:
            source: `stream` or `log`, from the two listeners below.
            signal: What the line means, from the listener.
        """
        if signal not in KIOSK_SIGNALS:
            return
        now = time.monotonic()
        late = ""
        if source == "stream":
            on_stream[signal] = now
        elif signal in on_stream:
            late = f"  ({now - on_stream.pop(signal):.2f} s after the stream)"
        print(f"{now - started:8.2f} s  {source:6}  {signal.value}{late}", flush=True)

    pid = game.pid
    stream = DebugStream(lambda: pid, lambda signal: show("stream", signal))
    tail = LogTail(LOG_FILE, lambda signal: show("log", signal))
    stream.start()
    tail.start()
    time.sleep(0.3)
    print(f"Listening for {args.seconds:.0f} s. The stream is {'ours' if stream.owned else 'taken by another program, so only the log file will show'}.", flush=True)
    time.sleep(args.seconds)
    stream.stop()
    tail.stop()
    sys.exit(0)
