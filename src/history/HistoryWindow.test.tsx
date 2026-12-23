// @vitest-environment happy-dom
import { type ReactNode, act } from "react"
import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import type { ApiEvent, HistoryOverview, RewardScreen, RunSummary } from "../lib/types"
import { HistoryWindow } from "./HistoryWindow"

/** Stands in for the sidecar and the Save dialog. */
const api = vi.hoisted(() => ({
    onEvent: (() => undefined) as (event: ApiEvent) => void,
    quit: (): void => undefined,
    getHistory: vi.fn(),
    getScreens: vi.fn(),
    postPick: vi.fn(),
    deleteRun: vi.fn(),
    postExport: vi.fn(),
    save: vi.fn(),
}))
vi.mock("../lib/api", () => ({
    ...api,
    useEvents: (onEvent: (event: ApiEvent) => void) => {
        api.onEvent = onEvent
        return "up"
    },
}))
vi.mock("../lib/useQuitting", () => ({ useQuitting: (onQuit: () => void) => (api.quit = onQuit) }))
vi.mock("@tauri-apps/plugin-dialog", () => ({ save: api.save }))
vi.mock("../windows/Frame", () => ({ Frame: ({ children }: { children: ReactNode }) => children }))

/** A run that is over. The newest one gets the highest id. */
const RUN = { started_at: 1000, ended_at: 9000, relics: 1, platinum: 22, assumed: 0, ducats: 60 }
/** What the sidecar has saved. */
let runs: RunSummary[]
/** How the pick of every saved screen is known. */
let source: RewardScreen["pick_source"]

beforeEach(async () => {
    vi.useFakeTimers()
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    runs = [
        { ...RUN, id: 3 },
        { ...RUN, id: 2 },
    ]
    source = "seen"
    api.getHistory.mockImplementation((without: number | null): Promise<HistoryOverview> => {
        const kept = runs.filter((run) => run.id !== without)
        const totals = { platinum: 22 * kept.length, assumed: source === "assumed_best" ? 22 : 0, ducats: 60 }
        return Promise.resolve({ runs: kept, today: totals, week: totals, all: totals })
    })
    api.getScreens.mockImplementation((id: number): Promise<RewardScreen[]> => {
        const offers = [
            { position: 0, item: `Barrel ${id}`, platinum: 22, note: null, ducats: 60 },
            { position: 1, item: null, platinum: null, note: "unsure" as const, ducats: null },
        ]
        return Promise.resolve([{ id: id * 10, opened_at: 2000, pick: source === "player" ? 1 : 0, pick_source: source, offers }])
    })
    api.postPick.mockResolvedValue(true)
    api.deleteRun.mockImplementation((id: number) => {
        runs = runs.filter((run) => run.id !== id)
        return Promise.resolve(true)
    })
    api.postExport.mockResolvedValue(true)
    const root = createRoot(document.body.appendChild(document.createElement("div")))
    await act(async () => root.render(<HistoryWindow />))
    return () => act(() => root.unmount())
})

afterEach(() => {
    document.body.replaceChildren()
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
})

/**
 * Get every element that fits.
 *
 * @param selector What to look for.
 * @returns The elements, from top to bottom.
 */
function all(selector: string): HTMLElement[] {
    return [...document.querySelectorAll<HTMLElement>(selector)]
}

/**
 * Click something and wait for what it causes.
 *
 * @param element What to click.
 */
async function click(element: HTMLElement | null | undefined): Promise<void> {
    await act(async () => element!.click())
}

/** Tell the window that something was saved. */
async function change(): Promise<void> {
    await act(async () => api.onEvent({ type: "history_changed" }))
}

/**
 * Get which runs are unfolded.
 *
 * @returns One value per run, from top to bottom.
 */
function unfolded(): (string | null)[] {
    return all(".fold").map((fold) => fold.getAttribute("aria-expanded"))
}

test("opening a run folds the one that was open", async () => {
    expect(unfolded()).toEqual(["false", "false"])
    await click(all(".fold")[0])
    expect(unfolded()).toEqual(["true", "false"])
    expect(all(".offer .name").map((name) => name.textContent)).toEqual(["Barrel 3", "?"])
    await click(all(".fold")[1])
    expect(unfolded()).toEqual(["false", "true"])
    expect(all(".offer .name").map((name) => name.textContent)).toEqual(["Barrel 2", "?"])
    await click(all(".fold")[1])
    expect(unfolded()).toEqual(["false", "false"])
})

test("a run that starts opens by itself only once, and only when nothing is open", async () => {
    runs = [{ ...RUN, id: 4, ended_at: null }, ...runs]
    await change()
    expect(unfolded()).toEqual(["true", "false", "false"])
    await click(all(".fold")[0])
    await change()
    expect(unfolded()).toEqual(["false", "false", "false"])

    await click(all(".fold")[2])
    runs = [{ ...RUN, id: 5, ended_at: null }, ...runs]
    await change()
    expect(unfolded()).toEqual(["false", "false", "false", "true"])
})

test("a click on an offer corrects the pick", async () => {
    await click(all(".fold")[0])
    await click(all(".offer")[1])
    expect(api.postPick).toHaveBeenCalledExactlyOnceWith(30, 1)
    source = "player"
    await change()
    expect(all(".offer").map((offer) => offer.getAttribute("aria-pressed"))).toEqual(["false", "true"])
    expect(document.querySelector("li p")?.textContent).toBe("set by youbest was 22 p")
})

test("the key shows only while something is assumed", async () => {
    expect(document.querySelector(".key")).toBeNull()
    source = "assumed_best"
    await change()
    expect(document.querySelector(".key")?.textContent).toContain("Dashed means assumed")
})

test("a deleted run is gone at once, and undo brings it back without a request", async () => {
    await click(all(".delete")[0])
    expect(all(".fold")).toHaveLength(1)
    await act(async () => vi.advanceTimersByTimeAsync(9_900))
    await click(document.querySelector<HTMLElement>(".undo button"))
    await act(async () => vi.advanceTimersByTimeAsync(20_000))
    expect(all(".fold")).toHaveLength(2)
    expect(document.querySelector(".undo")).toBeNull()
    expect(api.deleteRun).not.toHaveBeenCalled()
})

test("a run is deleted for good after 10 seconds, or when another one is deleted", async () => {
    const clickedAt = Date.now() / 1000
    await click(all(".delete")[0])
    await act(async () => vi.advanceTimersByTimeAsync(4_000))
    await click(all(".delete")[0])
    expect(api.deleteRun).toHaveBeenCalledExactlyOnceWith(3, clickedAt)
    expect(all(".fold")).toHaveLength(0)
    await act(async () => vi.advanceTimersByTimeAsync(10_000))
    expect(api.deleteRun).toHaveBeenLastCalledWith(2, clickedAt + 4)
    expect(document.querySelector(".undo")).toBeNull()
    expect(document.querySelector(".empty")?.textContent).toContain("No relics yet")
})

test("quitting deletes at once what could still be undone", async () => {
    await act(async () => api.quit())
    expect(api.deleteRun).not.toHaveBeenCalled()
    const clickedAt = Date.now() / 1000
    await click(all(".delete")[0])
    await act(async () => api.quit())
    expect(api.deleteRun).toHaveBeenCalledExactlyOnceWith(3, clickedAt)
})

test("the CSV leaves out a run that is about to be deleted", async () => {
    await click(all(".delete")[0])
    const button = document.querySelector<HTMLElement>("footer button")
    api.save.mockResolvedValueOnce(null)
    await click(button)
    expect(api.postExport).not.toHaveBeenCalled()
    api.save.mockResolvedValue("C:\\history.csv")
    await click(button)
    expect(api.postExport).toHaveBeenCalledExactlyOnceWith("C:\\history.csv", 3)
    expect(document.querySelector("footer span")?.textContent).toBe("Saved.")
    api.postExport.mockResolvedValue(false)
    await click(button)
    expect(document.querySelector("footer span")?.textContent).toContain("could not be saved")
})
