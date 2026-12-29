// What the player reads about how things are. Every message says what is wrong and what to do about it. This file is pure text and rules.

import type { Hotkey, Link } from "./api"
import { countOf, formatClock } from "./format"
import { describeHotkey, sayKey } from "./hotkey"
import type { PriceState, Problem, Read, ReadReason, StatusEvent } from "./types"

/** How long a failed read stays worth a message. After that it only counts as history. */
const FAILED_READ_S = 600
/** Prices that take longer than this to show are not coming. */
const SHOW_LIMIT_S = 3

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
    /** `act` when the player has to do something, `calm` when it fixes itself, `news` for an update, `fine` when all is well. */
    tone: "act" | "calm" | "news" | "fine"
}

/** One of the steps between a reward screen and its prices. */
export interface Step {
    /** Its name. */
    name: string
    /** Whether it works, is broken, or has nothing to say yet. */
    state: "works" | "broken" | "waiting"
    /** The details. */
    text: string
    /** The button, in the row that has one. */
    button?: StepButton
}

/** A button in a step's row. */
interface StepButton {
    /** What it says. */
    label: string
    /** What it does, or why it does nothing right now. Only for a button that needs more words. */
    title?: string
    /** Whether it can be pressed. */
    ready: boolean
}

/**
 * What each problem means and what to do about it. The player sees the hotkey's name in place of `{key}`. The 15 minutes are `RETRY_AFTER_S` in
 * `api/prices/build.py`.
 */
export const PROBLEMS: Record<Problem, string> = {
    reader_broken: "The text reader did not start, so no rewards can be read. Quit FissureLens and open it again.",
    stream_taken: "Another program is using the game's log stream. Close WFInfo or DebugView, or press {key} on the reward screen.",
    stream_silent: "The game's log stream did not report the last reward screen, so prices can come late. Press {key} on the reward screen.",
    fullscreen: "Warframe runs in fullscreen mode, which hides the overlay. Set its display mode to Borderless or Windowed.",
    language: "FissureLens can only read English so far. Set the game's language to English in its launcher.",
    kiosk_not_recognized: "The Ducat Kiosk is open, but FissureLens does not recognize it at this HUD scale or window size. No prices are shown there.",
    prices_offline: "No connection to warframe.market. Your saved prices still show. The next try is within 15 minutes, or press Refresh in Checks.",
    prices_limited: "warframe.market is busy, so the price update takes a break. Your saved prices still show, and it goes on by itself.",
    prices_failed: "The last price update stopped early. Your saved prices still show. The next try is within 15 minutes, or press Refresh in Checks.",
}
/** The same when there is nothing saved to show. */
const NO_PRICES = "There are no prices yet, because the update from warframe.market did not get through. Check your internet connection. FissureLens keeps trying by itself."
/** The problems with the price update. They fix themselves. */
const PRICE_PROBLEMS: Problem[] = ["prices_offline", "prices_limited", "prices_failed"]
/** The problems that the player does not have to act on. The first one that is there gets the message. */
const CALM: Problem[] = ["kiosk_not_recognized", ...PRICE_PROBLEMS]
/** What the Refresh button does, or why it does nothing right now. */
const REFRESH: Record<PriceState["refresh"], string> = {
    ready: "Download all prices again. It takes a few minutes.",
    running: "New prices are on their way. Until they arrive, the old ones show.",
    limited: "warframe.market is busy. The update goes on by itself.",
    young: "All prices are only a few minutes old.",
}
/** Why there is no sidecar to talk to. The numbers are `MAX_STARTS` and `RESTART_WINDOW` in `src-tauri/src/sidecar.rs`. */
const DEAD: Partial<Record<Link, string>> = {
    gone: "The part that reads the screen stopped four times in a minute and was not started again. Quit FissureLens and open it again.",
    silent: "The part that reads the screen does not answer. Quit FissureLens and open it again.",
    blocked: "FissureLens could not unpack or start its files. The disk may be full, or an antivirus program blocked them. It needs 300 MB. Quit FissureLens and open it again.",
}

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
/** The same for the list of reads. */
const FAILED_READS: Record<ReadReason, string> = {
    no_rewards: "No item names found",
    black: "Black picture",
    hidden: "Covered or off the screen",
    no_game: "Warframe was minimized",
    no_reader: "The text reader did not start",
    error: "Error while reading",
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
    return `${read.reason ? "Failed" : `${countOf(read.count, "reward")} in ${read.total_ms} ms`}, ${formatClock(read.at)}`
}

/**
 * Describe a read for the list of reads.
 *
 * @param read The read.
 * @returns The time and the result.
 */
export function describeRead(read: Read): { time: string; result: string } {
    const unsure = read.unsure ? `, ${read.unsure} unsure` : ""
    return { time: formatClock(read.at), result: read.reason ? FAILED_READS[read.reason] : `${countOf(read.count, "reward")}${unsure}, ${read.total_ms} ms` }
}

/**
 * Say on the game why there are no prices.
 *
 * @param reason Why the read failed.
 * @param hotkey The key that reads the screen.
 * @returns One line.
 */
export function describeFailureOnGame(reason: ReadReason, hotkey: Hotkey | null): string {
    const retry = hotkey?.works && reason !== "no_reader" ? ` Press ${sayKey(hotkey.key)} to try again.` : ""
    return FAILED_ON_GAME[reason] + retry
}

/**
 * List everything that the player has to act on, or else the one sentence that says how things are.
 *
 * @param health What is known.
 * @returns At least one message.
 */
export function findMessages({ link, status, hotkey }: Health): Message[] {
    const dead = DEAD[link]
    if (dead) {
        return [{ text: dead, tone: "act" }]
    }
    if (link === "starting" || !status || !hotkey) {
        return [{ text: status ? "The part that reads the screen stopped. Starting it again..." : "Starting...", tone: "calm" }]
    }
    const { problems, prices, game } = status
    const last: Read | undefined = status.reads[0]
    const todo = problems.filter((problem) => !CALM.includes(problem)).map((problem) => PROBLEMS[problem])
    if (!hotkey.works) {
        todo.push("Another program uses {key}, so it does not work here. Prices still show by themselves. Pick another one in Settings.")
    }
    const failed = last?.reason && last.reward_screen && Date.now() / 1000 - last.at < FAILED_READ_S ? last.reason : null
    // Fullscreen mode explains a black picture, and the broken reader has its own message.
    if (failed && failed !== "no_reader" && !(failed === "black" && problems.includes("fullscreen"))) {
        todo.push(FAILED[failed])
    }
    const calm = CALM.find((problem) => problems.includes(problem))
    if (!prices.have && problems.some((problem) => PRICE_PROBLEMS.includes(problem))) {
        todo.push(NO_PRICES)
    }
    if (todo.length) {
        return todo.map((text) => ({ text: text.replace("{key}", sayKey(hotkey.key)), tone: "act" }))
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
    return [{ text: "Ready.", tone: "fine" }]
}

/**
 * Add the line about an update. An update may be what helps, so it stays below the lines that the player has to act on. It stands in for all others.
 *
 * @param messages What `findMessages` found.
 * @param news The line, if there is one.
 * @returns What the small window says.
 */
export function addNews(messages: Message[], news: Message | null): Message[] {
    return news ? [...messages.filter(({ tone }) => tone === "act"), news] : messages
}

/**
 * Pick what the tray icon says. It has room for one sentence, and the first one names the problem.
 *
 * @param messages What the small window says.
 * @returns The sentence, or null while the player has nothing to do.
 */
export function findAlert([first]: Message[]): string | null {
    return first.tone === "act" ? first.text.split(/(?<=\.) /)[0] : null
}

/**
 * Name the game's window mode as its menu does.
 *
 * @param mode The mode, or null when nothing says for sure.
 * @returns Such as `Borderless`. An unknown mode is called that, because a guess could be wrong.
 */
function describeMode(mode: string | null): string {
    if (!mode) {
        return "window mode unknown"
    }
    const word = mode.replace(/^MODE_/, "").toLowerCase()
    return word.charAt(0).toUpperCase() + word.slice(1)
}

/**
 * Check the step that finds the game.
 *
 * @param status What the sidecar said.
 * @returns The step.
 */
function checkGame({ area, problems, window_mode: mode, hud_scale: hud }: StatusEvent): Step {
    const name = "Warframe"
    if (problems.includes("language")) {
        return { name, state: "broken", text: PROBLEMS.language }
    }
    if (!area) {
        return { name, state: "waiting", text: "Not running, or minimized." }
    }
    return {
        name,
        state: "works",
        text: `${area.width} x ${area.height}, ${describeMode(mode)}, HUD scale ${Math.round(hud * 100)}%. If you change the scale, this updates by the next reward screen.`,
    }
}

/**
 * Check the step that notices a reward screen.
 *
 * @param status What the sidecar said.
 * @returns The step.
 */
function checkTrigger({ problems, reads, trigger }: StatusEvent): Step {
    const name = "Reward screen"
    if (problems.includes("stream_taken")) {
        return { name, state: "broken", text: "Noticed late, because another program uses the game's log stream. Close WFInfo or DebugView." }
    }
    if (problems.includes("stream_silent")) {
        return { name, state: "broken", text: "Noticed late, because the game's log stream did not report the last one. The hotkey is faster." }
    }
    if (!reads.some((read) => read.reward_screen)) {
        return { name, state: "waiting", text: "No reward screen yet." }
    }
    return { name, state: "works", text: trigger === "stream" ? "Noticed at once, from the game's log stream." : "Noticed late, from the game's log file." }
}

/**
 * Check the step that reads the item names.
 *
 * @param status What the sidecar said.
 * @param hotkey The key that reads the screen.
 * @returns The step.
 */
function checkReading({ problems, reads }: StatusEvent, hotkey: Hotkey): Step {
    const name = "Reading"
    const last: Read | undefined = reads[0]
    if (problems.includes("reader_broken")) {
        return { name, state: "broken", text: PROBLEMS.reader_broken }
    }
    if (problems.includes("kiosk_not_recognized")) {
        return { name, state: "broken", text: PROBLEMS.kiosk_not_recognized }
    }
    if (!last) {
        return { name, state: "waiting", text: "No reward screen yet." }
    }
    if (!last.reason) {
        const unsure = last.unsure ? " The rest show as unsure." : ""
        return { name, state: "works", text: `Read ${last.count - last.unsure} of ${countOf(last.count, "name")} in ${last.total_ms} ms.${unsure}` }
    }
    if (!last.reward_screen) {
        return { name, state: "waiting", text: `You pressed ${sayKey(hotkey.key)}, but there was no reward screen to read. ${FAILED_READS[last.reason]}.` }
    }
    const looked = last.reason === "no_rewards" ? `Looked ${countOf(last.tries, "time")} in ${Math.round(last.total_ms / 1000)} seconds. ` : ""
    return { name, state: "broken", text: looked + FAILED[last.reason].replace("{key}", sayKey(hotkey.key)) }
}

/**
 * Check the prices.
 *
 * @param status What the sidecar said.
 * @returns The step.
 */
function checkPrices({ problems, prices }: StatusEvent): Step {
    const button = { label: prices.refresh === "running" ? "Updating" : "Refresh", title: REFRESH[prices.refresh], ready: prices.refresh === "ready" }
    const step = { name: "Prices", button }
    const problem = problems.find((each) => CALM.includes(each))
    if (problem) {
        return prices.have ? { ...step, state: "waiting", text: `${describePrices(prices)}. ${PROBLEMS[problem]}` } : { ...step, state: "broken", text: NO_PRICES }
    }
    if (prices.left) {
        return {
            ...step,
            state: "waiting",
            text: `Updating, ${prices.left} of ${prices.total} items to go. ${prices.have < prices.total ? "Items without a price say so." : "The old prices show until then."}`,
        }
    }
    const count = prices.have < prices.total ? `${prices.have} of ${prices.total}` : `All ${prices.total}`
    return { ...step, state: "works", text: `${count} tradable relic rewards have a price. ${describePrices(prices)}.` }
}

/**
 * Check the step that puts the prices on the game.
 *
 * @param status What the sidecar said.
 * @returns The step.
 */
function checkOverlay({ problems, reads }: StatusEvent): Step {
    const name = "Overlay"
    const last: Read | undefined = reads[0]
    if (problems.includes("fullscreen")) {
        return { name, state: "broken", text: PROBLEMS.fullscreen }
    }
    if (!last) {
        return { name, state: "waiting", text: "No reward screen yet." }
    }
    if (last.reason) {
        return { name, state: "waiting", text: "Not reached." }
    }
    if (last.shown_at !== null) {
        return { name, state: "works", text: `Shown at ${formatClock(last.shown_at)}.` }
    }
    if (Date.now() / 1000 - last.at < SHOW_LIMIT_S) {
        return { name, state: "waiting", text: "Showing the prices..." }
    }
    return { name, state: "broken", text: "The last prices were read, but they never showed on the game. Try Show in-game in the Overlay window." }
}

/**
 * Go through the five steps between a reward screen and its prices.
 *
 * @param health What is known.
 * @returns The steps in order.
 */
export function findSteps({ link, status, hotkey }: Health): Step[] {
    if (link === "up" && status && hotkey) {
        return [checkGame(status), checkTrigger(status), checkReading(status, hotkey), checkPrices(status), checkOverlay(status)]
    }
    const dead = DEAD[link]
    const text = dead ? "Not known while the reader is stopped." : "Starting..."
    return ["Warframe", "Reward screen", "Reading", "Prices", "Overlay"].map((name) => (dead && name === "Reading" ? { name, state: "broken", text: dead } : { name, state: "waiting", text }))
}

/**
 * Write down the facts that help when the player asks somebody for help. No names, no chat and no lines from the game's log.
 *
 * @param version The app's version.
 * @param health What is known.
 * @returns Plain text.
 */
export function describeDetails(version: string, health: Health): string {
    const { status, hotkey } = health
    const reads = status?.reads.map(describeRead) ?? []
    return [
        [`FissureLens ${version}`, status?.windows].filter(Boolean).join(", "),
        ...findSteps(health).map(({ name, state, text }) => `${name}: ${state}. ${text}`),
        ...(hotkey ? [`Hotkey: ${hotkey.works ? "works" : "broken"}. ${describeHotkey(hotkey)}`] : []),
        ...(reads.length ? ["Last reads:", ...reads.map(({ time, result }) => `  ${time}  ${result}`)] : []),
    ].join("\n")
}

/**
 * Go through what the game has to look like for the overlay to work. The setup shows this.
 *
 * @param health What is known.
 * @returns The steps in order. There is only one until the game runs.
 */
export function checkSetup({ link, status }: Health): Step[] {
    const game = "Warframe"
    const dead = DEAD[link]
    if (dead) {
        return [{ name: game, state: "broken", text: dead }]
    }
    if (link === "starting" || !status) {
        return [{ name: game, state: "waiting", text: "Starting..." }]
    }
    const { area, problems, window_mode: mode, hud_scale: hud } = status
    if (!area) {
        return [{ name: game, state: "waiting", text: "Not running yet. Start it now and this fills in by itself, or go on without it." }]
    }
    const fullscreen = problems.includes("fullscreen")
    return [
        { name: game, state: "works", text: `Found, ${area.width} x ${area.height}.` },
        {
            name: "Display mode",
            state: fullscreen ? "broken" : mode ? "works" : "waiting",
            text: fullscreen ? "Fullscreen hides the prices. In Warframe, set the display mode to Borderless or Windowed." : mode ? `${describeMode(mode)}.` : "Not known yet.",
        },
        { name: "HUD scale", state: "works", text: `${Math.round(hud * 100)}%.` },
        problems.includes("language") ? { name: "Language", state: "broken", text: PROBLEMS.language } : { name: "Language", state: "works", text: "English." },
    ]
}
