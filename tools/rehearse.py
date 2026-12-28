"""Play saved screenshots as if they were the game, to try the whole app without a mission.

It shows each screenshot in a window without a frame, and sends the game's three lines on the real debug stream with the game's timing. The app has to
be running with `yarn rehearse`, which makes it look for this window. At the end it reads the waiting times from the app's log. Click the window and
press Escape to end early. With `--kiosk` the screenshots are of the Ducat Kiosk: its three lines are sent in place of the reward screen's, and the
list scrolls down one row and back. `--snap` saves what the screen shows over the window, our overlay included, to check by eye what was drawn.
Run: python -m tools.rehearse SHOT.png ... [--rounds 4] [--late] [--no-close] [--show-s 15] [--at=-2560,0] [--kiosk] [--snap FILE.png]
"""

import argparse
import ctypes
import itertools
import re
import statistics
import tkinter
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from PIL import ImageTk

from api.capture.grab import grab_screen
from api.capture.window import use_physical_pixels
from api.kiosk.places import find_grid
from api.layout.fit import Window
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
# Seconds from the kiosk's opening line to "grid filled", as seen on the real stream.
KIOSK_FILLED_S = 0.3
# How long after the last line of a round the screen is saved for `--snap`.
SNAP_AFTER_S = 3.0
# When the kiosk's list scrolls down, and when it scrolls back up, as shares of the time that the screen stays.
SCROLLS_AT = (0.4, 0.7)
# How long a scroll of one row takes, and in how many pictures it is drawn. The game's list slows down the same way.
SCROLL_S = 0.4
SCROLL_FRAMES = 24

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


def make_scroll(shot: Path) -> tuple[list[Image.Image], tuple[int, int]] | None:
    """Draw how the Ducat Kiosk's list scrolls down by one row. The rows in the screenshot come around again at the bottom.

    Args:
        shot: A screenshot of the kiosk.

    Returns:
        The pictures of the list and where its left and top edge are, or `None` when no list is found.
    """
    pixels = np.array(Image.open(shot).convert("RGB"))
    grid = find_grid(np.ascontiguousarray(pixels[:, :, ::-1]), Window(pixels.shape[1], pixels.shape[0]))
    if grid is None:
        return None
    top, bottom, first = round(grid.list_top), round(grid.bottom), round(grid.top)
    left, right = round(grid.left) - 4, round(grid.left + (grid.columns - 1) * grid.step_x + grid.tile) + 4
    around = round(grid.rows * grid.step_y)
    frames = []
    for index in range(SCROLL_FRAMES + 1):
        moved = round(grid.step_y * (1 - (1 - index / SCROLL_FRAMES) ** 3))
        lines = first + (np.arange(top, bottom) + moved - first) % around
        frames.append(Image.fromarray(pixels[lines, left:right]))
    return frames, (left, top)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Play saved screenshots as if they were the game.")
    parser.add_argument("shots", type=Path, nargs="+", help="full screenshots, used in turn")
    parser.add_argument("--rounds", type=int, default=1, help="how many reward screens to play")
    parser.add_argument("--late", action="store_true", help=f"wait {LATE_GOT_S} s before the rewards are known")
    parser.add_argument("--no-close", action="store_true", help="leave out the closing line")
    parser.add_argument("--show-s", type=float, default=15, help="how long each screen stays after its rewards are known")
    parser.add_argument("--at", type=place, default=(0, 0), help="where to put the window, in screen pixels")
    parser.add_argument("--kiosk", action="store_true", help="the screenshots show the Ducat Kiosk, so send its lines")
    parser.add_argument("--snap", type=Path, help="save what the screen shows over the window a few seconds into the first round")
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
    got_s = KIOSK_FILLED_S if args.kiosk else LATE_GOT_S if args.late else EARLY_GOT_S
    opened, got, closed = (Signal.KIOSK_OPEN, Signal.KIOSK_FILLED, Signal.HUD_OFF) if args.kiosk else (Signal.OPEN, Signal.GOT, Signal.CLOSE)

    def snap() -> None:
        """Save what is on screen where the window is."""
        cv2.imwrite(str(args.snap), grab_screen(window.winfo_rootx(), window.winfo_rooty(), window.winfo_width(), window.winfo_height()))

    # The kiosk's list lies over the screenshot while it is scrolled.
    moving = tkinter.Label(window, borderwidth=0)
    scrolls = [make_scroll(shot) if args.kiosk else None for shot in args.shots]
    lists = [([ImageTk.PhotoImage(frame) for frame in scroll[0]], scroll[1]) if scroll else None for scroll in scrolls]

    def show(index: int) -> None:
        """Show a screenshot and send the opening line.

        Args:
            index: Which one.
        """
        moving.place_forget()
        label.configure(image=pictures[index])
        send_line(opened)

    def draw(index: int, frame: int) -> None:
        """Draw one step of a scroll.

        Args:
            index: Which screenshot is shown.
            frame: Which picture of its list.
        """
        frames, (left, top) = lists[index]
        moving.configure(image=frames[frame])
        moving.place(x=left, y=top)

    # The app looks for its game every 5 s, so give it time to find this window first.
    at_s = 6.0
    label.configure(image=pictures[0])
    window.geometry("+{}+{}".format(*args.at))
    for index in itertools.islice(itertools.cycle(range(len(pictures))), args.rounds):
        window.after(round(at_s * 1000), show, index)
        window.after(round((at_s + got_s) * 1000), send_line, got)
        if not args.no_close:
            window.after(round((at_s + got_s + args.show_s) * 1000), send_line, closed)
        if lists[index]:
            order = range(SCROLL_FRAMES + 1)
            for share, steps in zip(SCROLLS_AT, (order, order[::-1]), strict=True):
                for turn, frame in enumerate(steps):
                    window.after(round((at_s + got_s + share * args.show_s + turn / SCROLL_FRAMES * SCROLL_S) * 1000), draw, index, frame)
        at_s += got_s + args.show_s + BREAK_S
    if args.snap:
        window.after(round((6.0 + got_s + SNAP_AFTER_S) * 1000), snap)
    # Without a closing line, stay long enough to see the app give up by itself.
    window.after(round((at_s + (4 if args.no_close else 0)) * 1000), window.destroy)
    window.mainloop()

    with log_file.open(encoding="utf-8") as file:
        file.seek(log_start)
        text = file.read()
    waits = [int(wait) for wait in re.findall(r"shown after (\d+) ms", text)]
    if args.kiosk:
        reads = re.findall(r"Kiosk \d+: (\d+ chips .*|chips hidden)", text)
        print("\n".join(reads) if reads else "The app read no kiosk. Is it running with `yarn rehearse`?")
    elif waits:
        print(f"Shown {len(waits)} of {args.rounds} times, median {statistics.median(waits):.0f} ms, worst {max(waits)} ms after the rewards were known")
    else:
        print("The app showed nothing. Is it running with `yarn rehearse`?")
