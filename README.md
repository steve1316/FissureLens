# FissureLens

A **fast** Warframe relic reward overlay that **looks how you want** and **fits every HUD scale**.

A relic gives you 10 to 15 seconds to choose a reward. FissureLens started because other overlays can answer late, miss rewards at some HUD scales, and
give you little say in how they look. It is built around fixing those three things.

![The main window. It shows the age of the prices, the last read and what this run was worth, with buttons for Overlay and History.](assets/readme/main.png)

- **Speed.** Prices show up about half a second after the rewards do. They are already cached on your PC from warframe.market, so nothing has to load while you choose.
- **Your look.** Customize the overlay as you like. Choose the layout, size, colors, which lines show and in what order, and whether platinum or ducats decide the best pick. A live preview shows every change.
- **Any scale.** Works at every HUD scale from 50% to 100% in-game and adjusts to the size of your game window.
- **Ducat Kiosk.** See what each part is worth in platinum before you sell it for ducats, with a warning when the sell list holds something worth keeping.
- **History.** See what each run, day and week was worth.
- **Portable.** One `.exe` with no installer.

![The Overlay window with four rewards. Each shows its price, ducats and copies sold, and the best one is blue.](assets/readme/overlay.png)

![The History window with five runs. The picked reward of each relic is marked.](assets/readme/history.png)

## Instructions

You need Windows 10 or 11 (64-bit), and Warframe in English with its display mode set to **Borderless** or **Windowed**.

1. Download `FissureLens.exe` from the [latest release](https://github.com/steve1316/FissureLens/releases/latest) and put it anywhere you like. There is no installer.
2. Start it and follow the short setup, then have opened relics appear on screen in-game. The first start also downloads prices from warframe.market which will take a few minutes.

The overlay will appear on top of the opened relics. If they ever do not, press the hotkey, which is `` ` `` on most keyboards. Settings shows yours. It also brings up the prices at the Ducat Kiosk if they are missing there. It only works while Warframe is in front, so you can type that key as usual everywhere else.

FissureLens looks for a new version once a day and shows an **Update** button when there is one.

## Use it at your own risk

FissureLens is a fan project. It is not made, approved or supported by Digital Extremes.

What it reads:

- screenshots of the game's window, once when FissureLens starts, when a reward screen opens, while the Ducat Kiosk is open, or when you press the hotkey
- where your mouse is while the Ducat Kiosk is open, to keep prices off the game's tooltips
- the game's log, only to know when the reward screens and the Ducat Kiosk appear
- the game's display settings, for the window mode and the HUD scale
- the launcher's language setting, to check that the game is in English

What it never does:

- read the game's memory, change its files, or send it any key or click
- save or send lines from the game's log
- send anything about you or your PC as there are no statistics

## Where the prices come from

Prices are from [warframe.market](https://warframe.market). FissureLens fetches new ones when the cached prices are older than 8 hours. An item without recent sales shows what sellers ask, and says so.

The list of relic rewards comes from [Warframe Community Developers](https://github.com/WFCD/warframe-drop-data). The item pictures in the Overlay window come
from Warframe's own public files.

## Build it yourself

You need [Node.js 22](https://nodejs.org), [Yarn 1 (Classic)](https://classic.yarnpkg.com), [Rust](https://rustup.rs) with the Visual Studio C++ build tools, and
[uv](https://docs.astral.sh/uv/).

```
yarn install
uv venv --python 3.12
uv pip install -e .[dev,release]
yarn start
```

`yarn test` runs all tests, and `yarn release` builds `release/FissureLens.exe`.

## License

FissureLens has the [MIT License](LICENSE). It reads text with [RapidOCR](https://github.com/RapidAI/RapidOCR) and PaddleOCR's models (Apache License 2.0), and
runs on [Tauri](https://tauri.app).

Warframe and everything in it belong to Digital Extremes.
