// @vitest-environment happy-dom
import { type ReactNode, act } from "react"
import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import type { ApiEvent, SettingsEvent } from "../lib/types"
import { SettingsWindow } from "./SettingsWindow"

/** Stands in for the shell, the registry and the sidecar. */
const fake = vi.hoisted(() => ({
    invoke: vi.fn(),
    emitTo: vi.fn(),
    postChoices: vi.fn(),
    works: true,
    startup: { on: false, minimized: true },
    listeners: new Map<string, (event: { payload: boolean }) => void>(),
    receive: (_event: ApiEvent): void => undefined,
}))
vi.mock("@tauri-apps/api/core", () => ({ invoke: fake.invoke }))
vi.mock("@tauri-apps/api/event", () => ({ emitTo: fake.emitTo }))
vi.mock("@tauri-apps/api/window", () => ({
    Window: { getByLabel: () => Promise.resolve(null) },
    getCurrentWindow: () => ({
        listen: (name: string, handler: (event: { payload: boolean }) => void) => {
            fake.listeners.set(name, handler)
            return Promise.resolve(() => undefined)
        },
    }),
}))
vi.mock("../lib/api", () => ({
    postChoices: fake.postChoices,
    useHealth: (onEvent: (event: ApiEvent) => void) => {
        fake.receive = onEvent
        return { link: "up", status: null, hotkey: { key: "Ctrl+F8", works: fake.works } }
    },
}))
vi.mock("../windows/Frame", () => ({ MINIMIZE_KEY: "minimize-to", Frame: ({ children }: { children: ReactNode }) => children }))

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

/**
 * Get the words on the page.
 *
 * @returns All of them.
 */
function text(): string {
    return document.body.textContent
}

/**
 * Click a button.
 *
 * @param name What it says.
 */
async function click(name: string): Promise<void> {
    await act(async () => [...document.querySelectorAll("button")].find((button) => button.textContent === name)!.click())
}

/**
 * Find a switch.
 *
 * @param name Its label.
 * @returns The switch.
 */
function find(name: string): HTMLInputElement {
    return document.querySelector<HTMLInputElement>(`input[aria-label="${name}"]`)!
}

/** Tell the page that its window opened. */
async function open(): Promise<void> {
    await act(async () => fake.listeners.get("settings-shown")!({ payload: true }))
}

beforeEach(async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    fake.works = true
    fake.startup = { on: false, minimized: true }
    fake.postChoices.mockResolvedValue(true)
    fake.invoke.mockImplementation((command: string, args: typeof fake.startup) => {
        if (command === "set_startup") {
            fake.startup = { ...args }
        }
        return Promise.resolve(command.endsWith("_startup") ? { ...fake.startup } : undefined)
    })
    const root = createRoot(document.body.appendChild(document.createElement("div")))
    await act(async () => root.render(<SettingsWindow />))
    await act(async () => fake.receive(SETTINGS))
    await open()
    return () => act(() => root.unmount())
})

afterEach(() => {
    localStorage.clear()
    document.body.replaceChildren()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
})

test("the place to minimize to changes once it is saved", async () => {
    expect(text()).toContain("It stays on the taskbar.")
    await click("Tray")
    expect(fake.postChoices).toHaveBeenCalledExactlyOnceWith({ minimize_to: "tray" })
    await act(async () => fake.receive({ ...SETTINGS, minimize_to: "tray" }))
    expect(text()).toContain("Click the tray icon to bring it back.")
})

test("the last known place shows while the saved one is not there", async () => {
    localStorage.setItem("minimize-to", "tray")
    const page = document.body.appendChild(document.createElement("div"))
    const root = createRoot(page)
    await act(async () => root.render(<SettingsWindow />))
    expect(page.textContent).toContain("Click the tray icon to bring it back.")
    act(() => root.unmount())
})

test("a change in Task Manager shows when the player comes back", async () => {
    await act(async () => find("Start with Windows").click())
    expect(find("Start with Windows").checked).toBe(true)
    fake.startup = { on: false, minimized: true }
    await act(async () => window.dispatchEvent(new Event("focus")))
    expect(find("Start with Windows").checked).toBe(false)
})

test("a failed save says so and leaves the control as it was", async () => {
    fake.postChoices.mockResolvedValue(false)
    await click("Tray")
    expect(text()).toContain("That could not be saved.")
    expect(document.querySelector('[aria-pressed="true"]')!.textContent).toBe("Taskbar")
})

test("starting minimized needs starting with Windows", async () => {
    expect([find("Start minimized").disabled, text()]).toEqual([true, expect.stringContaining("Needs Start with Windows.")])
    await act(async () => find("Start with Windows").click())
    expect(fake.startup).toEqual({ on: true, minimized: true })
    expect([find("Start minimized").disabled, text()]).toEqual([false, expect.stringContaining("Only when Windows starts it.")])
    await act(async () => find("Start minimized").click())
    expect(fake.startup).toEqual({ on: true, minimized: false })
})

test("the switch shows what Windows says, also when it says no", async () => {
    fake.invoke.mockResolvedValue({ on: false, minimized: true })
    await act(async () => find("Start with Windows").click())
    expect([find("Start with Windows").checked, text()]).toEqual([false, expect.stringContaining("Windows did not allow that change.")])
    fake.invoke.mockResolvedValue({ on: true, minimized: true })
    await act(async () => fake.listeners.get("settings-shown")!({ payload: false }))
    await open()
    expect([find("Start with Windows").checked, text()]).toEqual([true, expect.not.stringContaining("Windows did not allow that change.")])
})

test("the buttons lead to the setup and the folder", async () => {
    await click("Change")
    expect(fake.emitTo).toHaveBeenLastCalledWith("setup", "setup-part", "hotkey")
    await click("Open setup")
    expect(fake.emitTo).toHaveBeenLastCalledWith("setup", "setup-part", "all")
    await click("Open folder")
    expect(fake.invoke).toHaveBeenLastCalledWith("open_data_folder")
})

test("a hotkey that another program has says so", async () => {
    fake.works = false
    await open()
    await act(async () => fake.receive({ ...SETTINGS, minimize_to: "tray" }))
    expect(document.querySelector("p.bad")!.textContent).toBe("Another program uses Ctrl+F8, so it does not work here.")
})

/**
 * Type into one of the limits.
 *
 * @param ducats Which one.
 * @param text What to type.
 * @returns The box.
 */
async function type(ducats: number, text: string): Promise<HTMLInputElement> {
    const box = find(`Mark parts for ${ducats} ducats from this many platinum`)
    await act(async () => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(box, text)
        box.dispatchEvent(new Event("input", { bubbles: true }))
    })
    return box
}

test("every ducat value has a limit that is saved on its own", async () => {
    expect([...document.querySelectorAll<HTMLInputElement>(".limits input")].map(({ value }) => value)).toEqual(["5", "5", "10", "10", "20"])
    vi.useFakeTimers()
    try {
        await type(45, "3")
        const box = await type(45, "30")
        expect(fake.postChoices).not.toHaveBeenCalled()
        await act(() => vi.advanceTimersByTimeAsync(1000))
        // The typed number stays until the saved one arrives, or the old one would flash up.
        expect([fake.postChoices.mock.calls, box.value]).toEqual([[[{ kiosk_limits: { "45": 30 } }]], "30"])
    } finally {
        vi.useRealTimers()
    }
})

test("a limit that is no number from 1 to 999 goes back", async () => {
    for (const wrong of ["0", "1000", ""]) {
        const box = await type(100, wrong)
        await act(async () => void box.dispatchEvent(new FocusEvent("focusout", { bubbles: true })))
        expect(box.value).toBe("20")
    }
    expect(fake.postChoices).not.toHaveBeenCalled()
})

test("the limits rest while the kiosk's prices are off", async () => {
    await act(async () => find("Prices at the Ducat Kiosk").click())
    expect(fake.postChoices).toHaveBeenCalledExactlyOnceWith({ kiosk_on: false })
    await act(async () => fake.receive({ ...SETTINGS, kiosk_on: false }))
    expect([...document.querySelectorAll<HTMLInputElement>(".limits input")].every(({ disabled }) => disabled)).toBe(true)
})
