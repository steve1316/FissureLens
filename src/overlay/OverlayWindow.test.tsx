// @vitest-environment happy-dom
import { act } from "react"
import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import type { ApiEvent, KioskReadEvent, RewardsReadEvent, SettingsEvent } from "../lib/types"
import { OverlayWindow } from "./OverlayWindow"
import { defaultLook, makeDocument } from "./look"
import { HIDE_SAMPLE, SAMPLE_MS } from "./sample"

/** What the overlay listens to, by the event's name. */
const listeners = vi.hoisted(() => new Map<string, () => void>())
/** Stands in for the overlay's own window. */
const overlay = vi.hoisted(() => ({
    setPosition: vi.fn(),
    setSize: vi.fn(),
    show: vi.fn(),
    hide: vi.fn(),
    listen: (name: string, handler: () => void) => {
        listeners.set(name, handler)
        return Promise.resolve(() => undefined)
    },
}))
vi.mock("@tauri-apps/api/event", () => ({ listen: () => Promise.resolve(() => undefined) }))
vi.mock("@tauri-apps/api/webviewWindow", () => ({ getCurrentWebviewWindow: () => overlay }))
const ANSWERS: Record<string, unknown> = { get_api: { port: 1, token: "token" }, get_hotkey: { key: "Ctrl+F8", works: true }, get_stage: "started" }
vi.mock("@tauri-apps/api/core", () => ({ invoke: (command: string) => Promise.resolve(ANSWERS[command]) }))

const PRICES: RewardsReadEvent = {
    type: "rewards_read",
    screen: 1,
    window: { left: -2560, top: 0, width: 2560, height: 1440 },
    scale: 1.33,
    price_age_s: 60,
    cards: [{ left: 100, top: 200, width: 320, height: 320, name: "Lex Prime Barrel", platinum: 12, ducats: 45, volume: 64, note: null, vaulted: false, best: true }],
}

const SETTINGS: SettingsEvent = {
    type: "settings",
    best_rule: "platinum",
    overlay: null,
    hotkey: "Ctrl+F8",
    setup_done: true,
    seen_version: "",
    minimize_to: "taskbar",
    kiosk_on: true,
    kiosk_limits: { "15": 5, "25": 5, "45": 10, "65": 10, "100": 20 },
}
const SAMPLE: ApiEvent = { type: "sample", count: 4, window: PRICES.window, scale: 1.33 }

/** The connection that the window opened last. */
let socket: FakeSocket

/** A connection to a sidecar that does not exist. */
class FakeSocket {
    /** Called when the connection is there. */
    onopen?: () => void
    /** Called for every event. */
    onmessage?: (message: { data: string }) => void
    /** Called when the connection is gone. */
    onclose?: () => void

    /** Remember this connection as the last one. */
    constructor() {
        socket = this
    }

    /** Do nothing, because there is nothing to close. */
    close() {}
}

beforeEach(async () => {
    vi.clearAllMocks()
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    vi.stubGlobal("WebSocket", FakeSocket)
    vi.stubGlobal(
        "fetch",
        vi.fn(() => Promise.resolve()),
    )
    const root = createRoot(document.body.appendChild(document.createElement("div")))
    await act(async () => root.render(<OverlayWindow />))
    await act(async () => socket.onopen?.())
    return () => act(() => root.unmount())
})

afterEach(() => {
    document.body.replaceChildren()
    vi.unstubAllGlobals()
})

/**
 * Let the sidecar send an event.
 *
 * @param event The event.
 */
async function send(event: ApiEvent): Promise<void> {
    await act(async () => socket.onmessage?.({ data: JSON.stringify(event) }))
}

test("prices lie over the game until the screen closes", async () => {
    await send(PRICES)
    expect(overlay.setPosition).toHaveBeenCalledWith(expect.objectContaining({ x: -2560, y: 0 }))
    expect(overlay.show).toHaveBeenCalledOnce()
    expect(document.body.textContent).toContain("64 sold")

    await send({ type: "screen_closed", screen: 1 })
    expect(document.body.textContent).toBe("")
    await vi.waitFor(() => expect(overlay.hide).toHaveBeenCalledOnce())
})

test("the sidecar hears whether the prices lie over the corner that marks the pick", async () => {
    const high = defaultLook()
    high.layout = "one_line"
    high.places.one_line = { right: 0, down: 0 }
    for (const [look, covers_pick] of [
        [defaultLook(), false],
        [high, true],
    ] as const) {
        await send({ ...SETTINGS, overlay: makeDocument(look) })
        await send(PRICES)
        await vi.waitFor(() => expect(fetch).toHaveBeenLastCalledWith(expect.stringContaining("/shown"), expect.objectContaining({ body: JSON.stringify({ screen: 1, covers_pick }) })))
    }
})

test("a lost connection takes the prices away", async () => {
    await send(PRICES)
    await act(async () => socket.onclose?.())
    expect(document.body.textContent).toBe("")
    await vi.waitFor(() => expect(overlay.hide).toHaveBeenCalledOnce())
})

test("new settings change the prices that are on the game", async () => {
    await send(PRICES)
    expect(document.querySelector(".stacked")).not.toBeNull()
    await send({ ...SETTINGS, overlay: makeDocument({ ...defaultLook(), layout: "panel" }) })
    expect(document.querySelector(".panel")).not.toBeNull()
    expect(document.body.textContent).toContain("64 sold")
    await send({ ...SETTINGS, overlay: { version: 1, look: "damaged" } })
    expect(document.querySelector(".stacked")).not.toBeNull()
})

test("samples go away by themselves and never count as shown", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] })
    try {
        await send(SAMPLE)
        await act(() => vi.advanceTimersByTimeAsync(SAMPLE_MS - 1))
        expect(document.body.textContent).toContain("33 sold")
        // The time starts when they are painted, which takes up to a tenth of a second.
        await act(() => vi.advanceTimersByTimeAsync(200))
        expect(document.body.textContent).toBe("")
        expect(fetch).not.toHaveBeenCalled()
    } finally {
        vi.useRealTimers()
    }
})

test("the editor can take samples away, but never real prices", async () => {
    await send(SAMPLE)
    await act(async () => listeners.get(HIDE_SAMPLE)?.())
    expect(document.body.textContent).toBe("")
    await send(PRICES)
    await act(async () => listeners.get(HIDE_SAMPLE)?.())
    expect(document.body.textContent).toContain("64 sold")
})

test("a failed read says so on the game", async () => {
    await send({ type: "read_failed", screen: 1, reason: "no_rewards", window: PRICES.window, scale: 1.33 })
    expect(document.body.textContent).toBe("No item names found. Press Ctrl+F8 to try again.")
})

test("the kiosk's halves go one at a time, and new labels do not move the window", async () => {
    const place = { left: 100, top: 200, width: 240, height: 36 }
    const read: KioskReadEvent = {
        type: "kiosk_read",
        session: 1,
        window: PRICES.window,
        scale: 1.33,
        price_age_s: 60,
        age_left: 0,
        age_top: 0,
        chips: [{ ...place, row: 0, column: 0, platinum: 12, ducats: 45, volume: 64, note: null, amber: false }],
        sell_list: [{ ...place, platinum: 77, note: null, amber: false, weak: false }],
        total: null,
        warning: null,
    }
    await send(read)
    await send({ ...read, chips: [{ ...read.chips[0], platinum: 13 }] })
    expect(overlay.setPosition).toHaveBeenCalledOnce()
    expect(document.body.textContent).toContain("13p")

    await send({ type: "kiosk_hidden", session: 1, part: "grid" })
    expect(document.body.textContent).toBe("77p")
    await send(read)
    await send({ type: "kiosk_hidden", session: 1, part: "sell_list" })
    expect(document.body.textContent).toContain("12p")
    expect(document.body.textContent).not.toContain("77p")

    await send({ type: "kiosk_closed", session: 1 })
    expect(document.body.textContent).toBe("")
    await vi.waitFor(() => expect(overlay.hide).toHaveBeenCalledOnce())
})
