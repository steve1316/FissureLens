// @vitest-environment happy-dom
import { act } from "react"
import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import type { AppSettings } from "../lib/api"
import type { SettingsEvent } from "../lib/types"
import { defaultLook, makeDocument } from "../overlay/look"
import { type SettingsStore, useSettings } from "./useSettings"

/** Stands in for the request that saves. */
const postSettings = vi.hoisted(() => vi.fn())
vi.mock("../lib/api", () => ({ postSettings }))
/** What the hook wants to do when the app ends. */
let quit: () => void
vi.mock("../lib/useQuitting", () => ({ useQuitting: (onQuit: () => void) => (quit = onQuit) }))

/** What the hook returned last. */
let store: SettingsStore
/** Takes the component away. */
let unmount: () => void

/** Runs the hook and nothing else. */
function Probe() {
    store = useSettings(true)
    return null
}

/**
 * Get settings with another size.
 *
 * @param size The size in percent.
 * @returns The settings.
 */
function sized(size: number): AppSettings {
    return { bestRule: "platinum", look: { ...defaultLook(), size } }
}

/**
 * Make the event that carries the saved copy.
 *
 * @param settings What was saved.
 * @returns The event.
 */
function savedAs({ bestRule, look }: AppSettings): SettingsEvent {
    return {
        type: "settings",
        best_rule: bestRule,
        overlay: makeDocument(look),
        hotkey: "Ctrl+F8",
        setup_done: true,
        seen_version: "",
        minimize_to: "taskbar",
        kiosk_on: true,
        kiosk_limits: { "15": 5, "25": 5, "45": 10, "65": 10, "100": 20 },
    }
}

beforeEach(async () => {
    vi.useFakeTimers()
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    postSettings.mockReset().mockResolvedValue(true)
    const root = createRoot(document.createElement("div"))
    await act(async () => root.render(<Probe />))
    act(() => store.receive(savedAs({ ...sized(90), bestRule: "ducats" })))
    unmount = () => act(() => root.unmount())
})

afterEach(() => {
    unmount()
    vi.useRealTimers()
    vi.unstubAllGlobals()
})

test("the saved copy counts only once", () => {
    expect(store.settings).toEqual({ ...sized(90), bestRule: "ducats" })
    act(() => store.change(sized(120)))
    act(() => store.receive(savedAs({ ...sized(90), bestRule: "ducats" })))
    expect(store.settings).toEqual(sized(120))
})

test("quick changes are saved once, and a failed save is sent again", async () => {
    postSettings.mockResolvedValueOnce(false)
    act(() => store.change(sized(110)))
    act(() => store.change(sized(120)))
    await act(() => vi.advanceTimersByTimeAsync(400))
    expect([postSettings.mock.calls, store.saved]).toEqual([[[sized(120)]], false])
    await act(() => vi.advanceTimersByTimeAsync(1000))
    expect(postSettings).toHaveBeenCalledOnce()
    await act(() => vi.advanceTimersByTimeAsync(1500))
    expect([postSettings.mock.calls.length, store.saved]).toEqual([2, true])
})

test("quitting saves the last change at once, and nothing when it is already saved", async () => {
    await act(async () => quit())
    expect(postSettings).not.toHaveBeenCalled()
    act(() => store.change(sized(120)))
    await act(async () => quit())
    expect(postSettings).toHaveBeenCalledExactlyOnceWith(sized(120))
})

test("a held key is one step to undo", () => {
    for (const size of [95, 100, 105]) {
        act(() => store.change(sized(size), "size"))
    }
    act(() => store.change(sized(130)))
    act(() => store.undo())
    expect(store.settings).toEqual(sized(105))
    act(() => store.undo())
    expect([store.settings!.look.size, store.canUndo]).toEqual([90, false])
})
