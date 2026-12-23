// @vitest-environment happy-dom
import { type ReactNode, act } from "react"
import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import type { News } from "../news/events"
import { NewsWindow } from "./NewsWindow"

/** Stands in for the shell and the main window. */
const shell = vi.hoisted(() => ({ emitTo: vi.fn(), invoke: vi.fn(), close: vi.fn(), receive: (_event: { payload: unknown }): void => undefined }))
vi.mock("@tauri-apps/api/event", () => ({ emitTo: shell.emitTo }))
vi.mock("@tauri-apps/api/core", () => ({ invoke: shell.invoke }))
vi.mock("@tauri-apps/api/window", () => ({
    getCurrentWindow: () => ({
        close: shell.close,
        listen: (_: string, handler: typeof shell.receive) => {
            shell.receive = handler
            return Promise.resolve(() => undefined)
        },
    }),
}))
vi.mock("./Frame", () => ({ Frame: ({ children }: { children: ReactNode }) => children }))

const VERSION = { version: "1.1.0", date: "2027-01-12", added: ["More."], fixed: [] }

/** Tells the window what to show. */
const send = (news: News) => act(async () => shell.receive({ payload: news }))
/** Finds a button by its text. */
const button = (text: string) => [...document.querySelectorAll("button")].find((each) => each.textContent === text)

beforeEach(async () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    const root = createRoot(document.body.appendChild(document.createElement("div")))
    await act(async () => root.render(<NewsWindow />))
    return () => act(() => root.unmount())
})

afterEach(() => {
    document.body.replaceChildren()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
})

test("it shows the changes, and Update only while there is an update", async () => {
    await send({ versions: [VERSION], canUpdate: true })
    expect([...document.querySelectorAll("h4, li")].map((each) => each.textContent)).toEqual(["New", "More."])
    button("Update")!.click()
    expect(shell.emitTo).toHaveBeenCalledExactlyOnceWith("main", "start-update")
    expect(shell.close).toHaveBeenCalledOnce()
    await send({ versions: [VERSION], canUpdate: false })
    expect(button("Update")).toBeUndefined()
})

test("GitHub opens our page, also when there are no changes to show", () => {
    expect(document.body.textContent).toContain("The changes are on GitHub.")
    button("GitHub")!.click()
    expect(shell.invoke).toHaveBeenCalledExactlyOnceWith("open_page")
})
