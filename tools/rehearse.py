"""Play saved screenshots as if they were the game, to try the whole app without a mission.

It shows each screenshot in a window without a frame, and sends the game's three lines on the real debug stream with the game's timing. The app has to
be running with `yarn rehearse`, which makes it look for this window. At the end it reads the waiting times from the app's log. Click the window and
press Escape to end early.
Run: python -m tools.rehearse SHOT.png ... [--rounds 4] [--late] [--no-close] [--show-s 15] [--at=-2560,0]
"""

import argparse
import ctypes
import itertools
import re
import statistics
import tkinter
from pathlib import Path

from PIL import Image
from PIL import ImageTk

from api.capture.window import use_physical_pixels
from api.log import LOG_PATH
from api.store.db import default_data_dir
from api.trigger.lines import PATTERNS
from api.trigger.lines import Signal

# `yarn rehearse` gives the app the same title.
TITLE = "FissureLens rehearsal"
# Seconds from the opening line to "Got rewards". Both were seen in a real log.
EARLY_GOT_S = 0.66
LATE_GOT_S = 5.45
# A pause between two rounds.
BREAK_S = 1.5

kernel32 = ctypes.windll.kernel32


def send_line(signal: Signal) -> None:
    """Send one of the game's lines, with made-up text around the part that matters.

    Args:
        signal: Which line.
    """
    text = next(pattern for pattern, meaning in PATTERNS.items() if meaning is signal).decode()
    kernel32.OutputDebugStringW(f"1.000 Script [Info]: {text}\n")


def place(text: str) -> tuple[int, int]:
    """Read a screen position.

    Args:
        text: Such as `-2560,0`.

    Returns:
        The left and top edge.
    """
    left, top = text.split(",")
    return int(left), int(top)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Play saved screenshots as if they were the game.")
    parser.add_argument("shots", type=Path, nargs="+", help="full screenshots, used in turn")
    parser.add_argument("--rounds", type=int, default=1, help="how many reward screens to play")
    parser.add_argument("--late", action="store_true", help=f"wait {LATE_GOT_S} s before the rewards are known")
    parser.add_argument("--no-close", action="store_true", help="leave out the closing line")
    parser.add_argument("--show-s", type=float, default=15, help="how long each screen stays after its rewards are known")
    parser.add_argument("--at", type=place, default=(0, 0), help="where to put the window, in screen pixels")
    args = parser.parse_args()

    use_physical_pixels()
    log_file = default_data_dir() / LOG_PATH
    log_start = log_file.stat().st_size if log_file.exists() else 0
    window = tkinter.Tk()
    window.title(TITLE)
    window.overrideredirect(True)
    label = tkinter.Label(window, borderwidth=0)
    label.pack()
    window.bind("<Escape>", lambda _: window.destroy())
    pictures = [ImageTk.PhotoImage(Image.open(shot).convert("RGB")) for shot in args.shots]
    got_s = LATE_GOT_S if args.late else EARLY_GOT_S

    # The app looks for its game every 5 s, so give it time to find this window first.
    at_s = 6.0
    label.configure(image=pictures[0])
    window.geometry("+{}+{}".format(*args.at))
    for picture in itertools.islice(itertools.cycle(pictures), args.rounds):
        window.after(round(at_s * 1000), lambda picture=picture: (label.configure(image=picture), send_line(Signal.OPEN)))
        window.after(round((at_s + got_s) * 1000), send_line, Signal.GOT)
        if not args.no_close:
            window.after(round((at_s + got_s + args.show_s) * 1000), send_line, Signal.CLOSE)
        at_s += got_s + args.show_s + BREAK_S
    # Without a closing line, stay long enough to see the app give up by itself.
    window.after(round((at_s + (4 if args.no_close else 0)) * 1000), window.destroy)
    window.mainloop()

    with log_file.open(encoding="utf-8") as file:
        file.seek(log_start)
        waits = [int(wait) for wait in re.findall(r"shown after (\d+) ms", file.read())]
    if waits:
        print(f"Shown {len(waits)} of {args.rounds} times, median {statistics.median(waits):.0f} ms, worst {max(waits)} ms after the rewards were known")
    else:
        print("The app showed nothing. Is it running with `yarn rehearse`?")
