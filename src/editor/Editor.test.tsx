// @vitest-environment happy-dom
import { act } from "react"
import { type Root, createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { type Look, defaultLook } from "../overlay/look"
import { Editor } from "./Editor"
import type { SettingsStore } from "./useSettings"

const change = vi.fn<SettingsStore["change"]>()
const STORE: SettingsStore = { settings: { bestRule: "platinum", look: defaultLook() }, saved: true, canUndo: false, change, undo: vi.fn(), receive: vi.fn() }

/** Where the editor is drawn. */
let root: Root

/**
 * Draw the editor.
 *
 * @param look The look that it starts with.
 */
async function render(look: Look): Promise<void> {
    const sample = { showing: false, show: vi.fn(), hide: vi.fn(), receive: vi.fn() }
    const store = { ...STORE, settings: { bestRule: "platinum" as const, look } }
    await act(async () => root.render(<Editor store={store} sample={sample} status={null} />))
}

beforeEach(async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    root = createRoot(document.body.appendChild(document.createElement("div")))
    await render(defaultLook())
    return () => act(() => root.unmount())
})

afterEach(() => {
    document.body.replaceChildren()
    change.mockClear()
    vi.unstubAllGlobals()
})

test("the arrow keys move the prices, and Shift moves them faster", () => {
    const { right, down } = defaultLook().places.stacked
    const handle = document.querySelector(".handle")!
    for (const [key, shiftKey, place] of [
        ["ArrowRight", false, { right: right + 1, down }],
        ["ArrowUp", true, { right, down: down - 10 }],
    ] as const) {
        act(() => void handle.dispatchEvent(new KeyboardEvent("keydown", { key, shiftKey, bubbles: true })))
        const [settings, step] = change.mock.lastCall!
        expect([settings.look.places.stacked, step]).toEqual([place, "move"])
    }
})

test("the arrow keys start where the player sees a panel that the game's edge holds back", async () => {
    await render({ ...defaultLook(), layout: "panel", size: 130 })
    const handle = document.querySelector<HTMLElement>(".handle")!
    act(() => void handle.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true })))
    expect(change.mock.lastCall![0].look.places.panel.right).toBe(Number.parseFloat(handle.style.left) - 1)
})

test("a button changes only its own part of the look", () => {
    const button = Array.from(document.querySelectorAll("button")).find(({ textContent }) => textContent === "One line")!
    act(() => button.click())
    expect(change.mock.lastCall![0]).toEqual({ bestRule: "platinum", look: { ...defaultLook(), layout: "one_line" } })
})

test("the kiosk has a view of its own, and Reset there leaves the reward layout alone", async () => {
    const look = { ...defaultLook(), layout: "panel" as const, size: 130, kiosk: { ...defaultLook().kiosk, sellList: false } }
    await render(look)
    const click = (name: string) =>
        act(() =>
            Array.from(document.querySelectorAll("button"))
                .find(({ textContent }) => textContent === name)!
                .click(),
        )
    click("Ducat Kiosk")
    expect(document.body.textContent).toContain("Open the Ducat Kiosk in the game.")
    act(() => document.querySelector<HTMLInputElement>("input.switch:not(:checked):not(:disabled)")!.click())
    expect(change.mock.lastCall![0].look).toEqual({ ...look, kiosk: { ...look.kiosk, sellList: true } })

    click("Reset")
    expect(change.mock.lastCall![0].look).toEqual({ ...defaultLook(), layout: "panel" })
    click("Rewards")
    click("Reset")
    expect(change.mock.lastCall![0].look).toEqual({ ...defaultLook(), kiosk: look.kiosk })
})
