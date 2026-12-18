// @vitest-environment happy-dom
import { act } from "react"
import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import type { AppSettings } from "../lib/api"
import { defaultLook, makeDocument } from "../overlay/look"
import { type SettingsStore, useSettings } from "./useSettings"

/** Stands in for the request that saves. */
const postSettings = vi.hoisted(() => vi.fn())
vi.mock("../lib/api", () => ({ postSettings }))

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

beforeEach(async () => {
    vi.useFakeTimers()
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    postSettings.mockReset().mockResolvedValue(true)
    const root = createRoot(document.createElement("div"))
    await act(async () => root.render(<Probe />))
    act(() => store.receive({ type: "settings", best_rule: "ducats", overlay: makeDocument(sized(90).look) }))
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
    act(() => store.receive({ type: "settings", best_rule: "ducats", overlay: makeDocument(sized(90).look) }))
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
