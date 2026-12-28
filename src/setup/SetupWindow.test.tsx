// @vitest-environment happy-dom
import { type ReactNode, act } from "react"
import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import type { ApiEvent, SettingsEvent } from "../lib/types"
import { defaultLook, makeDocument } from "../overlay/look"
import { SetupWindow } from "./SetupWindow"

/** Stands in for the shell and the sidecar. */
const fake = vi.hoisted(() => ({
    listeners: new Map<string, (event: { payload: unknown }) => void>(),
    close: vi.fn(),
    emitTo: vi.fn(),
    setHotkey: vi.fn(),
    postChoices: vi.fn(),
    hideSample: vi.fn(),
    showing: false,
    visible: false,
    receive: (_event: ApiEvent): void => undefined,
}))
vi.mock("@tauri-apps/api/event", () => ({ emitTo: fake.emitTo }))
vi.mock("@tauri-apps/api/window", () => ({
    Window: { getByLabel: () => Promise.resolve({ isVisible: () => Promise.resolve(fake.visible) }) },
    getCurrentWindow: () => ({
        close: fake.close,
        listen: (name: string, handler: (event: { payload: unknown }) => void) => {
            fake.listeners.set(name, handler)
            return Promise.resolve(() => undefined)
        },
    }),
}))
vi.mock("../lib/api", () => ({
    setHotkey: fake.setHotkey,
    postChoices: fake.postChoices,
    useHealth: (onEvent: (event: ApiEvent) => void) => {
        fake.receive = onEvent
        return { link: "up", status: null, hotkey: { key: "Ctrl+F8", works: true } }
    },
}))
vi.mock("../editor/useSample", () => ({ useSample: () => ({ showing: fake.showing, receive: () => undefined, show: vi.fn(), hide: fake.hideSample }) }))
vi.mock("../windows/Frame", () => ({ Frame: ({ children }: { children: ReactNode }) => children }))

const SETTINGS: SettingsEvent = {
    type: "settings",
    best_rule: "platinum",
    overlay: makeDocument(defaultLook()),
    hotkey: "Ctrl+F8",
    setup_done: false,
    seen_version: "",
    minimize_to: "taskbar",
    kiosk_on: true,
    kiosk_limits: { "15": 5, "25": 5, "45": 10, "65": 10, "100": 20 },
}

/** Takes the window away. */
let unmount: () => void
/** Draws the window again. */
let draw: () => Promise<void>

/**
 * Tell the window something, the way the shell and the other windows do.
 *
 * @param name The event.
 * @param payload What it carries.
 */
async function tell(name: string, payload: unknown): Promise<void> {
    await act(async () => fake.listeners.get(name)!({ payload }))
}

/**
 * Click a button.
 *
 * @param text What it says.
 */
async function click(text: string): Promise<void> {
    await act(async () => [...document.querySelectorAll("button")].find((button) => button.textContent === text)!.click())
}

/**
 * Send a key event to the page.
 *
 * @param type Whether the key goes down or up.
 * @param code The place of the key.
 * @param keyCode Windows' number for the key.
 * @param ctrlKey Whether Ctrl is down.
 */
async function key(type: "keydown" | "keyup", code: string, keyCode: number, ctrlKey = false): Promise<void> {
    await act(async () => void window.dispatchEvent(new KeyboardEvent(type, { code, keyCode, ctrlKey })))
}

/**
 * Get the words on the page.
 *
 * @returns All of them.
 */
function text(): string {
    return document.body.textContent
}

/** Load the window's page. */
async function open(): Promise<void> {
    const root = createRoot(document.body.appendChild(document.createElement("div")))
    unmount = () => act(() => root.unmount())
    draw = () => act(async () => root.render(<SetupWindow />))
    await draw()
    await act(async () => fake.receive(SETTINGS))
}

beforeEach(async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    fake.showing = false
    fake.visible = false
    fake.setHotkey.mockResolvedValue(true)
    fake.postChoices.mockResolvedValue(true)
    await open()
    await tell("setup-shown", true)
    return () => unmount()
})

afterEach(() => {
    document.body.replaceChildren()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
})

test("the setup goes through three steps, and closing it at any of them ends it for good", async () => {
    expect(text()).toContain("Your game")
    await click("Next")
    expect(text()).toContain("Your hotkey")
    await click("Next")
    expect(text()).toContain("How prices look")
    expect(fake.postChoices).not.toHaveBeenCalled()
    await click("Finish")
    expect(fake.close).toHaveBeenCalledOnce()
    await tell("setup-shown", false)
    expect(fake.postChoices).toHaveBeenCalledExactlyOnceWith({ setup_done: true })
    expect(text()).toContain("Your game")

    await act(async () => fake.receive({ ...SETTINGS, setup_done: true }))
    await tell("setup-shown", true)
    await tell("setup-shown", false)
    expect(fake.postChoices).toHaveBeenCalledOnce()
})

test("a page that loads after its window opened still knows that it is open", async () => {
    unmount()
    fake.postChoices.mockClear()
    fake.visible = true
    await open()
    await tell("setup-shown", false)
    expect(fake.postChoices).toHaveBeenCalledExactlyOnceWith({ setup_done: true })
})

test("Settings can open the hotkey alone", async () => {
    await tell("setup-part", "hotkey")
    expect(text()).toContain("Your hotkey")
    expect([...document.querySelectorAll("button")].map((button) => button.textContent)).toEqual(["Change", "Done"])
})

test("samples on the game never stay behind", async () => {
    fake.showing = true
    await draw()
    await tell("setup-shown", false)
    expect(fake.hideSample).toHaveBeenCalled()
})

test("a picked look goes to the editor's window, and the saved one counts in the end", async () => {
    await click("Next")
    await click("Next")
    const pressed = () => document.querySelector(".looks [aria-pressed=true]")!.textContent
    expect(pressed()).toContain("Stacked")
    await act(async () => document.querySelectorAll<HTMLButtonElement>(".looks button")[2].click())
    expect(fake.emitTo).toHaveBeenCalledExactlyOnceWith("editor", "pick-layout", "panel")
    expect(pressed()).toContain("One panel")
    await act(async () => fake.receive(SETTINGS))
    expect(pressed()).toContain("Stacked")
})

test("a new hotkey is tried when its key is up, and then saved", async () => {
    await click("Next")
    await click("Change")
    expect(fake.setHotkey).toHaveBeenLastCalledWith(null)
    await key("keydown", "F7", 118, true)
    expect(fake.setHotkey).toHaveBeenCalledOnce()
    await key("keyup", "F7", 118, true)
    expect(fake.postChoices).toHaveBeenCalledExactlyOnceWith({ hotkey: "Ctrl+F7" })
    expect(fake.setHotkey).toHaveBeenLastCalledWith("Ctrl+F7")
    expect(text()).toContain("Saved.")
})

test("an answer that comes after Cancel changes nothing", async () => {
    await click("Next")
    await click("Change")
    let answer = (_works: boolean): void => undefined
    fake.setHotkey.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)))
    await key("keydown", "F7", 118)
    await key("keyup", "F7", 118)
    await click("Cancel")
    await act(async () => answer(true))
    expect(fake.setHotkey).toHaveBeenLastCalledWith("Ctrl+F8")
    expect(fake.postChoices).not.toHaveBeenCalled()
    expect(text()).not.toContain("Saved.")
})

test("Ctrl counts for a taken key when it goes up first, but not when it was up long before", async () => {
    await click("Next")
    await click("Change")
    vi.useFakeTimers({ toFake: ["performance"] })
    await key("keydown", "ControlLeft", 17, true)
    await key("keyup", "ControlLeft", 17)
    await key("keyup", "F9", 120)
    expect(fake.postChoices).toHaveBeenLastCalledWith({ hotkey: "Ctrl+F9" })

    await click("Change")
    await key("keydown", "ControlLeft", 17, true)
    await key("keyup", "ControlLeft", 17)
    vi.advanceTimersByTime(2000)
    await key("keyup", "F9", 120)
    expect(fake.postChoices).toHaveBeenLastCalledWith({ hotkey: "F9" })
    vi.useRealTimers()
})

test("a taken hotkey is named, and however the picking ends the old one works again", async () => {
    await click("Next")
    for (const end of [
        () => click("Cancel"),
        () => key("keydown", "Escape", 27),
        () => act(async () => void window.dispatchEvent(new Event("blur"))),
        () => click("Next"),
        () => tell("setup-shown", false),
    ]) {
        await tell("setup-part", "all")
        await click("Next")
        await click("Change")
        fake.setHotkey.mockResolvedValueOnce(false)
        // Windows keeps the press of a taken key to itself. Only its end arrives.
        await key("keydown", "ControlLeft", 17, true)
        await key("keyup", "F9", 120, true)
        expect(text()).toContain("Another program already uses Ctrl + F9.")
        await end()
        expect(fake.setHotkey).toHaveBeenLastCalledWith("Ctrl+F8")
    }
    expect(fake.postChoices).not.toHaveBeenCalledWith(expect.objectContaining({ hotkey: expect.anything() }))
})
