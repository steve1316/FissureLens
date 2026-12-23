import { expect, test } from "vitest"
import { type Health, PROBLEMS, checkSetup, describeDetails, describeFailureOnGame, describePrices, findAlert, findMessages, findSteps } from "./health"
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

test("a sidecar that could not start gets the same reason in every window", () => {
    const health: Health = { link: "blocked", status: null, hotkey: HOTKEY }
    const [message] = findMessages(health)
    expect(message).toMatchObject({ tone: "act", text: expect.stringContaining("could not unpack or start its files") })
    expect(findSteps(health).filter(({ state }) => state === "broken")).toEqual([{ name: "Reading", state: "broken", text: message.text }])
    expect(checkSetup(health)).toEqual([{ name: "Warframe", state: "broken", text: message.text }])
})

test("the game's row never guesses the window mode", () => {
    expect(step("Warframe").text).toMatch(/^1920 x 1080, Borderless, HUD scale 90%\./)
    expect(step("Warframe", { window_mode: null }).text).toContain("window mode unknown")
})

test("the Prices row has a button that says why it cannot be pressed", () => {
    expect(findSteps(healthWith()).flatMap(({ button }) => button?.label ?? [])).toEqual(["Refresh"])
    expect(step("Prices").button).toMatchObject({ label: "Refresh", ready: true })
    expect(step("Prices", { prices: { ...PRICES, left: 9, refresh: "running" } }).button).toMatchObject({ label: "Updating", ready: false })
    expect(step("Prices", { prices: { ...PRICES, refresh: "young" } }).button).toMatchObject({ title: "All prices are only a few minutes old.", ready: false })
})

test("a hotkey that another program has is a message and a line in the details, and no step", () => {
    const health: Health = { ...healthWith(), hotkey: { key: "`", works: false } }
    expect(findMessages(health)[0]).toMatchObject({ tone: "act", text: expect.stringContaining("Pick another one in Settings.") })
    expect(findSteps(health).map(({ name }) => name)).not.toContain("Hotkey")
    expect(describeDetails("1.0.0", health)).toContain("Hotkey: broken. Another program uses the ` key, so it does not work here.")
    expect(describeDetails("1.0.0", healthWith())).toContain("Hotkey: works. Press Ctrl+F8 to read the screen at once.")
})

test("the setup says what the game needs, and goes on without it", () => {
    expect(checkSetup(healthWith()).map(({ name, state }) => [name, state])).toEqual([
        ["Warframe", "works"],
        ["Display mode", "works"],
        ["HUD scale", "works"],
        ["Language", "works"],
    ])
    expect(checkSetup(healthWith({ problems: ["fullscreen", "language"] })).map(({ state }) => state)).toEqual(["works", "broken", "works", "broken"])
    expect(checkSetup(healthWith({ window_mode: null }))[1]).toMatchObject({ state: "waiting", text: "Not known yet." })
    expect(checkSetup(healthWith({ game: false, area: null }))).toMatchObject([{ name: "Warframe", state: "waiting" }])
    expect(checkSetup({ link: "gone", status: STATUS, hotkey: HOTKEY })).toMatchObject([{ name: "Warframe", state: "broken" }])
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
