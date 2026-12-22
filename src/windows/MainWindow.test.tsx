// @vitest-environment happy-dom
import { type ReactNode, act } from "react"
import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { MainWindow } from "./MainWindow"

/** Stands in for the shell and the sidecar. */
const shell = vi.hoisted(() => ({
    invoke: vi.fn(),
    listeners: new Map<string, (event: { payload: boolean }) => void>(),
    run: null as { platinum: number; assumed: number } | null,
}))
vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }))
vi.mock("@tauri-apps/api/window", () => ({
    getCurrentWindow: () => ({
        listen: (name: string, handler: (event: { payload: boolean }) => void) => {
            shell.listeners.set(name, handler)
            return Promise.resolve(() => undefined)
        },
    }),
}))
vi.mock("../lib/api", () => ({ useVersion: () => "1.0.0", useHealth: () => ({ link: "up", status: { run: shell.run, reads: [] }, hotkey: null }) }))
vi.mock("../lib/health", () => ({ describePrices: () => "-", describeLastRead: () => "-", findAlert: () => null, findMessages: () => [{ tone: "good", text: "Ready." }] }))
vi.mock("./Checks", () => ({ Checks: () => null }))
vi.mock("./Frame", () => ({ Frame: ({ children }: { children: ReactNode }) => children }))

/** Draws the window again. */
let draw: () => Promise<void>

beforeEach(async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    shell.run = null
    const root = createRoot(document.body.appendChild(document.createElement("div")))
    draw = () => act(async () => root.render(<MainWindow />))
    await draw()
    return () => act(() => root.unmount())
})

afterEach(() => {
    document.body.replaceChildren()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
})

test("each button opens its window and follows what the shell says about it", async () => {
    const [overlay, history] = document.querySelectorAll<HTMLButtonElement>("button.tool")
    const pressed = () => [overlay, history].map((button) => button.getAttribute("aria-pressed"))
    history.click()
    expect(shell.invoke).toHaveBeenLastCalledWith("toggle_window", { label: "history" })
    overlay.click()
    expect(shell.invoke).toHaveBeenLastCalledWith("toggle_window", { label: "editor" })
    expect(pressed()).toEqual(["false", "false"])
    act(() => shell.listeners.get("history-shown")!({ payload: true }))
    expect(pressed()).toEqual(["false", "true"])
    act(() => shell.listeners.get("history-shown")!({ payload: false }))
    expect(pressed()).toEqual(["false", "false"])
})

test("the running game's rewards say how much is assumed", async () => {
    for (const [run, text] of [
        [null, "-"],
        [{ platinum: 57, assumed: 0 }, "57 p"],
        [{ platinum: 57, assumed: 21 }, "57 p, 21 p assumed"],
    ] as const) {
        shell.run = run
        await draw()
        expect(document.querySelectorAll("dd")[2].textContent).toBe(text)
    }
})
