// @vitest-environment happy-dom
import { act } from "react"
import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { Frame, MINIMIZE_KEY } from "./Frame"

/** Stands in for the shell. */
const invoke = vi.hoisted(() => vi.fn())
vi.mock("@tauri-apps/api/core", () => ({ invoke }))
/** Stands in for the window. */
const own = vi.hoisted(() => ({
    minimized: false,
    onResize: () => undefined as void,
    setSize: vi.fn(),
    setPosition: vi.fn(),
    outerPosition: () => Promise.resolve({ x: 0, y: 0 }),
    isMinimized: () => Promise.resolve(own.minimized),
    onResized: (handler: () => void) => {
        own.onResize = handler
        return Promise.resolve(() => undefined)
    },
}))
const MONITOR = { scaleFactor: 1, workArea: { position: { x: 0, y: 0 }, size: { width: 1920, height: 1040 } } }
vi.mock("@tauri-apps/api/window", () => ({ getCurrentWindow: () => own, currentMonitor: () => Promise.resolve(MONITOR) }))

/** Tells the page that the content has another height. */
let notice: () => void
/** How tall the content is. */
let height: number

beforeEach(async () => {
    vi.clearAllMocks()
    height = 147
    own.minimized = false
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    vi.stubGlobal(
        "ResizeObserver",
        class {
            /** Keep the handler. */
            constructor(handler: () => void) {
                notice = handler
            }

            /** Do nothing, because the test says when the height changes. */
            observe() {}

            /** Do nothing, because nothing is observed. */
            disconnect() {}
        },
    )
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(() => new DOMRect(0, 0, 442, height))
    const root = createRoot(document.body.appendChild(document.createElement("div")))
    await act(async () => root.render(<Frame title="FissureLens" fit children={null} />))
    await act(async () => notice())
    return () => act(() => root.unmount())
})

afterEach(() => {
    document.body.replaceChildren()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
})

test("only the main window shows itself", async () => {
    await vi.waitFor(() => expect(own.setSize).toHaveBeenCalled())
    expect(invoke).not.toHaveBeenCalled()
})

test("the main window tells the shell where it goes when it is minimized", async () => {
    for (const place of ["taskbar", "tray"]) {
        localStorage.setItem(MINIMIZE_KEY, place)
        const root = createRoot(document.createElement("div"))
        await act(async () => root.render(<Frame title="FissureLens" fit stretch children={null} />))
        await vi.waitFor(() => expect(invoke).toHaveBeenLastCalledWith("show_first", { tray: place === "tray" }))
        act(() => root.unmount())
    }
})

test("the window is as tall as its content", async () => {
    await vi.waitFor(() => expect(own.setSize).toHaveBeenLastCalledWith(expect.objectContaining({ height: 147 })))
    height = 200
    notice()
    await vi.waitFor(() => expect(own.setSize).toHaveBeenLastCalledWith(expect.objectContaining({ height: 200 })))
})

test("a height that changed while the window was minimized counts when it comes back", async () => {
    await vi.waitFor(() => expect(own.setSize).toHaveBeenLastCalledWith(expect.objectContaining({ height: 147 })))
    own.setSize.mockClear()
    own.minimized = true
    height = 200
    notice()
    await new Promise((done) => setTimeout(done, 20))
    expect(own.setSize).not.toHaveBeenCalled()

    own.minimized = false
    own.onResize()
    await vi.waitFor(() => expect(own.setSize).toHaveBeenLastCalledWith(expect.objectContaining({ height: 200 })))
})
