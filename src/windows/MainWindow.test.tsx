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
    emitTo: vi.fn(),
    setHotkey: vi.fn(),
    receive: (_event: object): void => undefined,
    link: "up",
    messages: [] as { tone: string; text: string }[],
    update: { state: "none", version: "1.0.0", running: "1.0.0", percent: 0, trouble: "other", notes: [] as object[], start: vi.fn() },
    useUpdate: vi.fn(),
    startUpdate: (): void => undefined,
}))
vi.mock("@tauri-apps/api/event", () => ({
    emitTo: shell.emitTo,
    listen: (_: string, handler: () => void) => {
        shell.startUpdate = handler
        return Promise.resolve(() => undefined)
    },
}))
vi.mock("../lib/update", async (original) => ({
    ...(await original<object>()),
    useUpdate: (...given: unknown[]) => {
        shell.useUpdate(...given)
        return shell.update
    },
}))
vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }))
vi.mock("@tauri-apps/api/window", () => ({
    Window: { getByLabel: () => Promise.resolve(null) },
    getCurrentWindow: () => ({
        listen: (name: string, handler: (event: { payload: boolean }) => void) => {
            shell.listeners.set(name, handler)
            return Promise.resolve(() => undefined)
        },
    }),
}))
vi.mock("../lib/api", () => ({
    useVersion: () => "1.0.0",
    setHotkey: shell.setHotkey,
    useHealth: (onEvent: (event: object) => void) => {
        shell.receive = onEvent
        return { link: shell.link, status: { run: shell.run, reads: [] }, hotkey: null }
    },
}))
vi.mock("../lib/health", async (original) => ({ ...(await original<object>()), describePrices: () => "-", describeLastRead: () => "-", findAlert: () => null, findMessages: () => shell.messages }))
vi.mock("./Checks", () => ({ Checks: () => null }))
vi.mock("./Frame", () => ({ MINIMIZE_KEY: "minimize-to", Frame: ({ tools, children }: { tools: ReactNode; children: ReactNode }) => [tools, children] }))

/** Draws the window again. */
let draw: () => Promise<void>

beforeEach(async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    shell.run = null
    shell.link = "up"
    shell.messages = [{ tone: "fine", text: "Ready." }]
    shell.update = { ...shell.update, state: "none", notes: [] }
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
    const settings = document.querySelector<HTMLButtonElement>("[aria-label=Settings]")!
    const pressed = () => [overlay, history, settings].map((button) => button.getAttribute("aria-pressed"))
    settings.click()
    expect(shell.invoke).toHaveBeenLastCalledWith("toggle_window", { label: "settings" })
    history.click()
    expect(shell.invoke).toHaveBeenLastCalledWith("toggle_window", { label: "history" })
    overlay.click()
    expect(shell.invoke).toHaveBeenLastCalledWith("toggle_window", { label: "editor" })
    expect(pressed()).toEqual(["false", "false", "false"])
    act(() => shell.listeners.get("history-shown")!({ payload: true }))
    act(() => shell.listeners.get("settings-shown")!({ payload: true }))
    expect(pressed()).toEqual(["false", "true", "true"])
    act(() => shell.listeners.get("history-shown")!({ payload: false }))
    expect(pressed()).toEqual(["false", "false", "true"])
})

test("the first settings turn the hotkey on and open the setup, and later ones do neither", async () => {
    const settings = { type: "settings", hotkey: "Ctrl+F7", setup_done: false }
    shell.emitTo.mockClear()
    await act(async () => shell.receive(settings))
    expect(shell.setHotkey).toHaveBeenCalledExactlyOnceWith("Ctrl+F7")
    expect(shell.emitTo).toHaveBeenCalledExactlyOnceWith("setup", "setup-part", "all")
    expect(shell.invoke).toHaveBeenLastCalledWith("open_window", { label: "setup" })
    await act(async () => shell.receive({ ...settings, hotkey: "F6" }))
    expect(shell.setHotkey).toHaveBeenCalledOnce()
    expect(shell.emitTo).toHaveBeenCalledOnce()
})

test("the shell hears where to minimize to from all settings", async () => {
    for (const minimize_to of ["taskbar", "tray"]) {
        await act(async () => shell.receive({ type: "settings", hotkey: "`", setup_done: true, minimize_to }))
        expect(shell.invoke).toHaveBeenLastCalledWith("set_minimize_to", { tray: minimize_to === "tray" })
        expect(localStorage.getItem("minimize-to")).toBe(minimize_to)
    }
})

test("the setup stays closed once it is done", async () => {
    shell.emitTo.mockClear()
    await act(async () => shell.receive({ type: "settings", hotkey: "Ctrl+F7", setup_done: true }))
    expect(shell.setHotkey).toHaveBeenCalledOnce()
    expect(shell.emitTo).not.toHaveBeenCalled()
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

test("an update stands in for the calm lines, but never for the ones to act on", async () => {
    const lines = () => [...document.querySelectorAll(".say p")].map((line) => line.textContent)
    const buttons = () => [...document.querySelectorAll(".say button")].map((button) => button.textContent)
    expect(lines()).toEqual(["Ready."])
    expect(buttons()).toEqual(["Checks"])
    shell.update = { ...shell.update, state: "found", version: "1.1.0" }
    await draw()
    expect(lines()).toEqual(["FissureLens 1.1.0 is out."])
    expect(buttons()).toEqual(["What's new", "Update", "Checks"])
    shell.messages = [{ tone: "act", text: "Do this." }]
    shell.update = { ...shell.update, state: "loading" }
    await draw()
    expect(lines()).toEqual(["Do this.", "Downloading 1.1.0, 0%. FissureLens opens again by itself."])
    expect(buttons()).toEqual(["What's new", "Checks"])
})

test("What's new hears what to show, and its Update button starts the update", async () => {
    const notes = [{ version: "1.1.0" }]
    shell.update = { ...shell.update, state: "found", version: "1.1.0", notes }
    await draw()
    shell.emitTo.mockClear()
    await act(async () => document.querySelector<HTMLButtonElement>(".say button")!.click())
    expect(shell.emitTo).toHaveBeenCalledExactlyOnceWith("news", "news", { versions: notes, canUpdate: true })
    expect(shell.invoke).toHaveBeenLastCalledWith("open_window", { label: "news" })
    shell.startUpdate()
    expect(shell.update.start).toHaveBeenCalledOnce()
})

test("updates know when rewards are open, and which version ran last", async () => {
    const given = () => shell.useUpdate.mock.lastCall
    expect(given()).toEqual([false, null])
    await act(async () => shell.receive({ type: "settings", hotkey: "`", setup_done: true, seen_version: "0.9.0" }))
    await act(async () => shell.receive({ type: "screen_opened" }))
    expect(given()).toEqual([true, "0.9.0"])
    await act(async () => shell.receive({ type: "screen_closed" }))
    expect(given()).toEqual([false, "0.9.0"])
    // An update must not close the app at the Ducat Kiosk either, and a reward screen there stays the reason after the kiosk has gone.
    await act(async () => shell.receive({ type: "kiosk_read" }))
    expect(given()![0]).toBe(true)
    await act(async () => shell.receive({ type: "screen_opened" }))
    await act(async () => shell.receive({ type: "kiosk_closed" }))
    expect(given()![0]).toBe(true)
    // The sidecar died, so nobody will say that the screen was closed.
    shell.link = "starting"
    await draw()
    expect(given()![0]).toBe(false)
})
