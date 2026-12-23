// @vitest-environment happy-dom
import { act } from "react"
import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { type Link, useEvents } from "./api"

const ANSWERS: Record<string, unknown> = { get_api: { port: 1, token: "token" } }
vi.mock("@tauri-apps/api/core", () => ({ invoke: (command: string) => Promise.resolve(ANSWERS[command]) }))

/** Every connection that was tried. */
let sockets: FakeSocket[]
/** Every state that was drawn, without repeats. */
let links: Link[]

/** A connection to a sidecar that does not exist. */
class FakeSocket {
    /** Called when the connection is there. */
    onopen?: () => void
    /** Called when the connection is gone. */
    onclose?: () => void

    /** Remember this connection. */
    constructor() {
        sockets.push(this)
    }

    /** Do nothing, because there is nothing to close. */
    close() {}
}

/** Write down how the connection is. */
function Probe() {
    const link = useEvents(() => undefined)
    if (links.at(-1) !== link) {
        links.push(link)
    }
    return null
}

/**
 * Lose the newest connection, and wait until after the next try.
 */
async function drop(): Promise<void> {
    await act(async () => sockets.at(-1)!.onclose?.())
    await act(() => vi.advanceTimersByTimeAsync(1500))
}

beforeEach(async () => {
    sockets = []
    links = []
    vi.useFakeTimers()
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    vi.stubGlobal("WebSocket", FakeSocket)
    const root = createRoot(document.createElement("div"))
    await act(async () => root.render(<Probe />))
    await act(async () => sockets[0].onopen?.())
    return () => act(() => root.unmount())
})

afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
})

test("a lost connection comes back", async () => {
    ANSWERS.get_stage = "started"
    await drop()
    await act(async () => sockets[1].onopen?.())
    expect(links).toEqual(["starting", "up", "starting", "up"])
})

test.each([
    ["started", "silent"],
    ["unpacking", "starting"],
])("a minute without an answer from a sidecar that is %s means %s", async (stage, link) => {
    ANSWERS.get_stage = stage
    for (let second = 0; second < 60; second += 1) {
        await drop()
    }
    expect(links.at(-1)).toBe(link)
})

test.each(["gone", "blocked"] as const)("a sidecar that was given up stays %s", async (ending) => {
    ANSWERS.get_stage = ending
    await drop()
    await drop()
    expect(links.at(-1)).toBe(ending)
    expect(links.filter((link) => link === ending)).toHaveLength(1)
    expect(sockets).toHaveLength(1)
})
