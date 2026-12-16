"""Show our reward screen lines as they arrive, and where from.

It prints the time, the source and the signal's name, never a log line. Use `--pid` to listen to another program than the game, which is how the
listener is checked without Warframe.
Run: python -m tools.watch_trigger [--pid 1234] [--seconds 60]
"""

import argparse
import time

from api.capture.window import find_game
from api.layout.config import LOG_FILE
from api.trigger.debug_stream import DebugStream
from api.trigger.lines import Signal
from api.trigger.log_tail import LogTail

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Show our reward screen lines as they arrive.")
    parser.add_argument("--pid", type=int, help="process to listen to instead of the game")
    parser.add_argument("--seconds", type=float, default=3600, help="how long to run")
    args = parser.parse_args()

    def show(source: str, signal: Signal) -> None:
        """Print one signal.

        Args:
            source: Where it came from.
            signal: What it means.
        """
        print(f"{time.time():.3f} {source} {signal.value}", flush=True)

    game = find_game()
    pid = args.pid or (game and game.pid)
    stream = DebugStream(lambda: pid, lambda signal: show("stream", signal))
    tail = LogTail(LOG_FILE, lambda signal: show("log", signal))
    stream.start()
    tail.start()
    time.sleep(0.3)
    print(f"process {pid}, stream {'ours' if stream.owned else 'taken by another program'}", flush=True)
    time.sleep(args.seconds)
    print(f"{stream.messages} messages")
    stream.stop()
    tail.stop()
