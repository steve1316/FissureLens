// @vitest-environment happy-dom
import { type ReactNode, act } from "react"
import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import type { SettingsStore } from "../editor/useSettings"
import { defaultLook } from "../overlay/look"
import { EditorWindow } from "./EditorWindow"

/** Stands in for the shell and the saved settings. */
const fake = vi.hoisted(() => ({
    listeners: new Map<string, (event: { payload: unknown }) => void>(),
    settings: null as SettingsStore["settings"],
    change: vi.fn(),
}))
vi.mock("@tauri-apps/api/window", () => ({
    getCurrentWindow: () => ({
        listen: (name: string, handler: (event: { payload: unknown }) => void) => {
            fake.listeners.set(name, handler)
            return Promise.resolve(() => undefined)
        },
    }),
}))
vi.mock("../lib/api", () => ({ useHealth: () => ({ link: "up", status: null }) }))
vi.mock("../editor/useSettings", () => ({ useSettings: () => ({ settings: fake.settings, change: fake.change }) }))
vi.mock("../editor/useSample", () => ({ useSample: () => ({}) }))
vi.mock("../editor/Editor", () => ({ Editor: () => null }))
vi.mock("./Frame", () => ({ Frame: ({ children }: { children: ReactNode }) => children }))

beforeEach(() => vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true))

afterEach(() => {
    vi.unstubAllGlobals()
    vi.clearAllMocks()
})

test("a layout that was picked in the setup changes only the layout", async () => {
    const look = { ...defaultLook(), size: 120 }
    fake.settings = { bestRule: "ducats", look }
    const root = createRoot(document.createElement("div"))
    await act(async () => root.render(<EditorWindow />))
    act(() => fake.listeners.get("pick-layout")!({ payload: "panel" }))
    expect(fake.change).toHaveBeenCalledExactlyOnceWith({ bestRule: "ducats", look: { ...look, layout: "panel" } })
    act(() => root.unmount())
})
