// What the player reads about how things are. Every message says what is wrong and what to do about it. This file is pure text and rules.

import type { Hotkey, Link } from "./api"
import type { PriceState, Problem, Read, ReadReason, StatusEvent } from "./types"

/** How long a failed read stays worth a message. After that it only counts as history. */
const FAILED_READ_S = 600

/** Everything that the messages are made from. */
export interface Health {
    /** The connection to the sidecar. */
    link: Link
    /** What the sidecar said last, or null before the first status. */
    status: StatusEvent | null
    /** The key that reads the screen, or null before the shell has named it. */
    hotkey: Hotkey | null
}

/** A sentence for the player. */
export interface Message {
    /** What it says. */
    text: string
    /** `act` when the player has to do something, `calm` when it fixes itself, `fine` when all is well. */
    tone: "act" | "calm" | "fine"
}

/**
 * What each problem means and what to do about it. The player sees the hotkey's name in place of `{key}`. The 15 minutes are `RETRY_AFTER_S` in
 * `api/prices/build.py`.
 */
export const PROBLEMS: Record<Problem, string> = {
    reader_broken: "The text reader did not start, so no rewards can be read. Quit FissureLens from the tray and open it again.",
    stream_taken: "Another program is using the game's log stream. Close WFInfo or DebugView, or press {key} on the reward screen.",
    stream_silent: "The game's log stream did not report the last reward screen, so prices can come late. Press {key} on the reward screen.",
    fullscreen: "Warframe runs in fullscreen mode, which hides the overlay. Set its display mode to Borderless or Windowed.",
    language: "FissureLens can only read English so far. Set the game's language to English in its launcher.",
    prices_offline: "No connection to warframe.market. Your saved prices still show. The next try is within 15 minutes.",
    prices_limited: "warframe.market is busy, so the price update takes a break. Your saved prices still show, and it goes on by itself.",
    prices_failed: "The last price update stopped early. Your saved prices still show. The next try is within 15 minutes.",
}
/** The same when there is nothing saved to show. */
const NO_PRICES = "There are no prices yet, because the update from warframe.market did not get through. Check your internet connection. FissureLens keeps trying by itself."
/** The problems that fix themselves. */
const CALM: Problem[] = ["prices_offline", "prices_limited", "prices_failed"]
/** The sidecar runs, but nobody answers. */
const SILENT = "The part that reads the screen does not answer. Quit FissureLens from the tray and open it again."

/** Why the last reward screen has no prices. */
const FAILED: Record<ReadReason, string> = {
    no_rewards: "The last reward screen was not read, because no item names were found. Press {key} while it is open to try again.",
    black: "The last reward screen was not read, because Windows gave a black picture of the game. Press {key} while it is open to try again.",
    hidden: "The last reward screen was not read, because another window covered it or it was off the screen. Move that out of the way.",
    no_game: "The last reward screen was not read, because Warframe was minimized.",
    no_reader: PROBLEMS.reader_broken,
    error: "The last reward screen was not read, because FissureLens had an error. Press {key} while it is open to try again.",
}
/** The same in a few words, for the game. A second sentence about the hotkey follows unless the first one already says what to do. */
const FAILED_ON_GAME: Record<ReadReason, string> = {
    no_rewards: "No item names found.",
    black: "Windows gave a black picture of the game.",
    hidden: "Another window covers the item names.",
    no_game: "Warframe was not found.",
    no_reader: "The text reader did not start. Open FissureLens again.",
    error: "The screen could not be read.",
}

/**
 * Put a time of day into words.
 *
 * @param seconds The time in seconds since 1970.
 * @returns Such as `10:43 PM`.
 */
function describeTime(seconds: number): string {
    return new Date(seconds * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })
}

/**
 * Count something.
 *
 * @param count How many.
 * @param unit What, in the singular.
 * @returns Such as `1 hour` or `3 hours`.
 */
function countOf(count: number, unit: string): string {
    return `${count} ${unit}${count === 1 ? "" : "s"}`
}

/**
 * Describe the saved prices for the small window. How many there are only matters while some are missing.
 *
 * @param prices The state from the sidecar.
 * @returns Such as `Up to 3 hours old`.
 */
export function describePrices({ have, total, left, oldest_s: oldest }: PriceState): string {
    if (oldest === null) {
        return "None yet"
    }
    if (left && have < total) {
        return `${have} of ${total} items so far`
    }
    return `Up to ${oldest < 3600 ? countOf(Math.max(1, Math.floor(oldest / 60)), "minute") : countOf(Math.floor(oldest / 3600), "hour")} old`
}

/**
 * Describe the last read for the small window.
 *
 * @param read The read, or undefined before the first one.
 * @returns Such as `4 rewards in 312 ms, 10:43 PM`.
 */
export function describeLastRead(read: Read | undefined): string {
    if (!read) {
        return "None yet"
    }
    return `${read.reason ? "Failed" : `${countOf(read.count, "reward")} in ${read.total_ms} ms`}, ${describeTime(read.at)}`
}

/**
 * Say on the game why there are no prices.
 *
 * @param reason Why the read failed.
 * @param hotkey The key that reads the screen.
 * @returns One line.
 */
export function describeFailureOnGame(reason: ReadReason, hotkey: Hotkey | null): string {
    const retry = hotkey?.works && reason !== "no_reader" ? ` Press ${hotkey.key} to try again.` : ""
    return FAILED_ON_GAME[reason] + retry
}

/**
 * List everything that the player has to act on, or else the one sentence that says how things are.
 *
 * @param health What is known.
 * @returns At least one message.
 */
export function findMessages({ link, status, hotkey }: Health): Message[] {
    if (link === "silent") {
        return [{ text: SILENT, tone: "act" }]
    }
    if (link === "starting" || !status || !hotkey) {
        return [{ text: status ? "The part that reads the screen stopped. Starting it again..." : "Starting...", tone: "calm" }]
    }
    const { problems, prices, game } = status
    const last: Read | undefined = status.reads[0]
    const todo = problems.filter((problem) => !CALM.includes(problem)).map((problem) => PROBLEMS[problem])
    if (!hotkey.works) {
        todo.push("{key} does not work, because another program uses it. Prices still show by themselves. To get the key back, close that program and start FissureLens again.")
    }
    const failed = last?.reason && last.reward_screen && Date.now() / 1000 - last.at < FAILED_READ_S ? last.reason : null
    // Fullscreen mode explains a black picture, and the broken reader has its own message.
    if (failed && failed !== "no_reader" && !(failed === "black" && problems.includes("fullscreen"))) {
        todo.push(FAILED[failed])
    }
    const calm = problems.find((problem) => CALM.includes(problem))
    if (calm && !prices.have) {
        todo.push(NO_PRICES)
    }
    if (todo.length) {
        return todo.map((text) => ({ text: text.replace("{key}", hotkey.key), tone: "act" }))
    }
    if (calm) {
        return [{ text: PROBLEMS[calm], tone: "calm" }]
    }
    if (!game) {
        return [{ text: "Waiting for Warframe.", tone: "calm" }]
    }
    if (prices.left) {
        return [{ text: `Updating prices, ${prices.left} to go.`, tone: "fine" }]
    }
    return [{ text: `Ready. Prices show by themselves when rewards appear. If they do not, press ${hotkey.key}.`, tone: "fine" }]
}
