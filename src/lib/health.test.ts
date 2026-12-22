import { expect, test } from "vitest"
import { type Health, PROBLEMS, describeFailureOnGame, describePrices, findAlert, findMessages, findSteps } from "./health"
import type { PriceState, Problem, Read, StatusEvent } from "./types"

const HOTKEY = { key: "Ctrl+F8", works: true }
const PRICES: PriceState = { have: 614, total: 614, left: 0, refresh: "ready", oldest_s: 3 * 3600 }
const READ: Read = { at: Date.now() / 1000, count: 4, unsure: 0, tries: 2, total_ms: 312, reason: null, reward_screen: true, shown_at: Date.now() / 1000 }
const STATUS: StatusEvent = {
    type: "status",
    game: true,
    area: { left: 0, top: 0, width: 1920, height: 1080 },
    scale: 1,
    window_mode: "MODE_BORDERLESS",
    hud_scale: 0.9,
    trigger: "stream",
    prices: PRICES,
    problems: [],
    reads: [READ],
    run: null,
    windows: "Windows 10 (build 19045)",
}

/**
 * Describe an app that works, with some parts of its status changed.
 *
 * @param changes The parts.
 * @returns What the messages are made from.
 */
function healthWith(changes: Partial<StatusEvent> = {}): Health {
    return { link: "up", status: { ...STATUS, ...changes }, hotkey: HOTKEY }
}

/**
 * Get the text of one step.
 *
 * @param name The step.
 * @param changes The parts of the status that are different.
 * @returns The step.
 */
function step(name: string, changes: Partial<StatusEvent> = {}) {
    return findSteps(healthWith(changes)).find((each) => each.name === name)!
}

test("all is well", () => {
    expect(findMessages(healthWith())).toEqual([{ text: "Ready. Prices show by themselves when rewards appear. If they do not, press Ctrl+F8.", tone: "fine" }])
    expect(findSteps(healthWith()).map(({ state }) => state)).toEqual(Array(5).fill("works"))
})

test.each(Object.keys(PROBLEMS) as Problem[])("the problem %s gets a sentence of its own", (problem) => {
    const [message, ...others] = findMessages(healthWith({ problems: [problem] }))
    expect(others).toEqual([])
    expect(message.text).toBe(PROBLEMS[problem].replace("{key}", "Ctrl+F8"))
    expect(message.tone).toBe(problem.startsWith("prices_") ? "calm" : "act")
})

test("the tray names the problem in one sentence, and only when the player can act on it", () => {
    expect(findAlert(findMessages(healthWith({ problems: ["stream_taken"] })))).toBe("Another program is using the game's log stream.")
    expect(findAlert(findMessages(healthWith({ problems: ["prices_offline"] })))).toBeNull()
})

test("a failed read stays worth a message for ten minutes", () => {
    const failed: Read = { ...READ, reason: "hidden", shown_at: null }
    expect(findMessages(healthWith({ reads: [failed] }))[0].text).toContain("another window covered it")
    expect(findMessages(healthWith({ reads: [{ ...failed, at: failed.at - 601 }] }))[0].tone).toBe("fine")
    expect(findMessages(healthWith({ reads: [{ ...failed, reward_screen: false }] }))[0].tone).toBe("fine")
})

test("fullscreen mode explains a black picture", () => {
    const messages = findMessages(healthWith({ problems: ["fullscreen"], reads: [{ ...READ, reason: "black" }] }))
    expect(messages.map(({ text }) => text)).toEqual([PROBLEMS.fullscreen])
})

test("no prices at all is worse than old ones", () => {
    const changes: Partial<StatusEvent> = { problems: ["prices_offline"], prices: { ...PRICES, have: 0, oldest_s: null } }
    expect(findMessages(healthWith(changes))[0].tone).toBe("act")
    expect([step("Prices", changes).state, step("Prices", { problems: ["prices_offline"] }).state]).toEqual(["broken", "waiting"])
})

test("a lost sidecar is told apart from one that starts", () => {
    expect(findMessages({ link: "gone", status: STATUS, hotkey: HOTKEY })[0].tone).toBe("act")
    expect(findMessages({ link: "starting", status: null, hotkey: HOTKEY })).toEqual([{ text: "Starting...", tone: "calm" }])
    expect(findSteps({ link: "silent", status: STATUS, hotkey: HOTKEY }).filter(({ state }) => state === "broken")).toHaveLength(1)
})

test("the game's row never guesses the window mode", () => {
    expect(step("Warframe").text).toMatch(/^1920 x 1080, Borderless, HUD scale 90%\./)
    expect(step("Warframe", { window_mode: null }).text).toContain("window mode unknown")
})

test("only the Prices row has a button, and it says why it cannot be pressed", () => {
    expect(findSteps(healthWith()).filter(({ refresh }) => refresh)).toHaveLength(1)
    expect(step("Prices").refresh).toMatchObject({ label: "Refresh", ready: true })
    expect(step("Prices", { prices: { ...PRICES, left: 9, refresh: "running" } }).refresh).toMatchObject({ label: "Updating", ready: false })
    expect(step("Prices", { prices: { ...PRICES, refresh: "young" } }).refresh).toMatchObject({ title: "All prices are only a few minutes old.", ready: false })
})

test("the age of the prices is in words", () => {
    expect([30, 120, 3600, 7.9 * 3600].map((oldest_s) => describePrices({ ...PRICES, oldest_s }))).toEqual(["Up to 1 minute old", "Up to 2 minutes old", "Up to 1 hour old", "Up to 7 hours old"])
    expect(describePrices({ ...PRICES, have: 20, left: 594 })).toBe("20 of 614 items so far")
})

test("the game only names the hotkey when that helps", () => {
    expect(describeFailureOnGame("black", HOTKEY)).toContain("Press Ctrl+F8")
    expect(describeFailureOnGame("black", { ...HOTKEY, works: false })).not.toContain("Press")
    expect(describeFailureOnGame("no_reader", HOTKEY)).not.toContain("Press")
})
