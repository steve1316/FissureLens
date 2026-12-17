import { invoke } from "@tauri-apps/api/core"
import { useEffect, useState } from "react"
import { useEvents } from "../lib/api"
import type { PriceState, Problem, Read, StatusEvent } from "../lib/types"
import "./home.css"

/** The key that reads the screen. */
interface Hotkey {
    /** Its name, such as `Ctrl+F8`. */
    key: string
    /** Whether it is ours. It is not when another program uses it. */
    works: boolean
}

/** What each problem means and what to do about it. The player sees the hotkey's name in place of `{key}`. */
const PROBLEMS: Record<Problem, string> = {
    reader_broken: "The text reader did not start, so no rewards can be read. Quit FissureLens from the tray and open it again.",
    stream_taken: "Another program is using the game's log stream. Close WFInfo or DebugView, or press {key} on the reward screen.",
    stream_silent: "The game's log stream did not report the last reward screen, so prices can come late. Press {key} on the reward screen.",
    fullscreen: "Warframe runs in fullscreen mode, which hides the overlay. Switch to Borderless in the game's display settings.",
    language: "FissureLens can only read English so far. Set the game's language to English in its launcher.",
    prices_offline: "No connection to warframe.market. FissureLens keeps using the saved prices and tries again by itself.",
    prices_limited: "warframe.market is busy, so the price update takes a break. It goes on by itself.",
    prices_failed: "The last price update stopped early. FissureLens keeps using the saved prices and tries again by itself.",
}

/** How reward screens are noticed. */
const TRIGGERS: Record<StatusEvent["trigger"], string> = {
    stream: "Noticed at once",
    log: "Noticed late, from the game's log file",
    none: "Only with {key}",
}

/** Why a read found nothing. */
const REASONS: Record<string, string> = {
    no_rewards: "No rewards found",
    black: "Windows gave a black picture of the game",
    hidden: "Another window covered the item names",
    no_game: "Warframe was not found",
    no_reader: "The text reader did not start",
    error: "The screen could not be read",
}

/**
 * Put an age into words.
 *
 * @param seconds The age.
 * @returns Such as `3 hours`.
 */
function describeAge(seconds: number): string {
    const [count, unit] = seconds < 3600 ? [Math.floor(seconds / 60), "minute"] : [Math.floor(seconds / 3600), "hour"]
    return `${count} ${unit}${count === 1 ? "" : "s"}`
}

/**
 * Describe how far the prices are.
 *
 * @param prices The state from the sidecar.
 * @returns One line.
 */
function describePrices(prices: PriceState): string {
    const age = prices.oldest_s === null ? "" : `, the oldest from ${describeAge(prices.oldest_s)} ago`
    const left = prices.left ? `. Updating, ${prices.left} to go` : ""
    return `${prices.have} of ${prices.total}${age}${left}`
}

/**
 * Describe the last read.
 *
 * @param read The read, or undefined before the first one.
 * @returns One line.
 */
function describeRead(read: Read | undefined): string {
    if (!read) {
        return "None yet"
    }
    const result = read.reason ? (REASONS[read.reason] ?? read.reason) : `${read.count} reward${read.count === 1 ? "" : "s"} in ${read.total_ms} ms`
    return `${result}, at ${new Date(read.at * 1000).toLocaleTimeString()}`
}

/**
 * The main window: what works, what does not, and what to do about it.
 */
export function Home() {
    const [status, setStatus] = useState<StatusEvent | null>(null)
    const [hotkey, setHotkey] = useState<Hotkey | null>(null)
    const connected = useEvents((event) => event.type === "status" && setStatus(event))

    useEffect(() => {
        void invoke<Hotkey>("get_hotkey").then(setHotkey)
    }, [])

    if (!connected || !status || !hotkey) {
        return (
            <main className="home">
                <h1>FissureLens</h1>
                <p>{status ? "The part that reads the screen stopped. Starting it again..." : "Starting..."}</p>
            </main>
        )
    }

    const problems = status.problems.map((problem) => PROBLEMS[problem].replace("{key}", hotkey.key))
    if (!hotkey.works) {
        problems.unshift(`${hotkey.key} does not work, because another program uses it. Close that program, then start FissureLens again.`)
    }
    const rows = [
        ["Warframe", status.game ? `Running, HUD scale ${Math.round(status.hud_scale * 100)}%` : "Not running, or minimized"],
        ["Reward screens", TRIGGERS[status.trigger].replace("{key}", hotkey.key)],
        ["Prices", describePrices(status.prices)],
        ["Read the screen now", hotkey.key],
        ["Last read", describeRead(status.reads[0])],
    ]
    return (
        <main className="home">
            <h1>FissureLens</h1>
            {problems.map((problem) => (
                <p key={problem} className="problem">
                    {problem}
                </p>
            ))}
            <dl>
                {rows.map(([label, value]) => (
                    <div key={label}>
                        <dt>{label}</dt>
                        <dd>{value}</dd>
                    </div>
                ))}
            </dl>
        </main>
    )
}
