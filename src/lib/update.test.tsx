// @vitest-environment happy-dom
import { act } from "react"
import { createRoot } from "react-dom/client"
import { afterEach, beforeEach, expect, test, vi } from "vitest"
import { type UpdateState, describeUpdate, useUpdate } from "./update"

/** What the shell answers to one command. */
interface Answer {
    /** Let the command work. */
    resolve: (value: unknown) => void
    /** Let it fail. */
    reject: (reason: unknown) => void
}

/** Stands in for the shell. */
const shell = vi.hoisted(() => ({ calls: [] as string[], holds: [] as unknown[], answers: {} as Record<string, Answer>, progress: (_percent: number): void => undefined, postChoices: vi.fn() }))
vi.mock("@tauri-apps/api/core", () => ({
    Channel: class {
        constructor(handler: (percent: number) => void) {
            shell.progress = handler
        }
    },
    invoke: (name: string, args?: { on?: boolean }) => {
        if (name === "hold_updates") {
            shell.holds.push(args?.on)
            return Promise.resolve()
        }
        shell.calls.push(name)
        return new Promise((resolve, reject) => (shell.answers[name] = { resolve, reject }))
    },
}))
vi.mock("./api", () => ({ useVersion: () => "1.0.0", postChoices: shell.postChoices }))
vi.mock("../../CHANGELOG.md?raw", () => ({
    default: "## 1.0.0 - 2027-01-12\n### New\n- This one.\n## 0.9.0 - 2027-01-01\n### New\n- The one before.\n## 0.8.0 - 2026-12-24\n### New\n- An old one.\n",
}))

const FOUND = { version: "1.1.0", notes: "## 1.1.0 - 2027-02-01\n### New\n- More.\n## 1.0.0 - 2027-01-12\n### New\n- This one.\n" }
const HOUR = 60 * 60 * 1000

/** What the hook said last. */
let update: UpdateState
/** Runs the hook again. */
let draw: (rewardsOpen: boolean, seen?: string | null) => Promise<void>

/** Counts how often the shell was asked for something. */
const count = (name: string) => shell.calls.filter((call) => call === name).length
/** Lets a command work. */
const resolve = (name: string, value?: unknown) => act(async () => shell.answers[name].resolve(value))
/** Lets a command fail. */
const reject = (name: string, reason: unknown) => act(async () => shell.answers[name].reject(reason))
/** Lets time pass. */
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))

/** Runs the hook and shows nothing. */
function Probe({ rewardsOpen, seen }: { rewardsOpen: boolean; seen: string | null }) {
    update = useUpdate(rewardsOpen, seen)
    return null
}

/** Goes on until an update was found and started. */
async function startUpdate(): Promise<void> {
    await draw(false)
    await pass(0)
    await resolve("check_update", FOUND)
    await act(async () => update.start())
}

beforeEach(() => {
    vi.useFakeTimers()
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true)
    shell.calls = []
    shell.holds = []
    const root = createRoot(document.createElement("div"))
    draw = (rewardsOpen, seen = null) => act(async () => root.render(<Probe rewardsOpen={rewardsOpen} seen={seen} />))
    return () => act(() => root.unmount())
})

afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
})

test("it checks at the start and once a day, and an hour after a check that failed", async () => {
    await draw(false)
    await pass(0)
    await resolve("check_update", null)
    expect(update.state).toBe("none")
    await pass(24 * HOUR - 1)
    expect(count("check_update")).toBe(1)
    await pass(1)
    expect(count("check_update")).toBe(2)
    await reject("check_update", "other")
    expect(update.state).toBe("none")
    await pass(HOUR)
    expect(count("check_update")).toBe(3)
})

test("no check runs while rewards are open", async () => {
    await draw(true)
    await pass(48 * HOUR)
    expect(shell.calls).toEqual([])
    await draw(false)
    await pass(0)
    await draw(true)
    expect(shell.calls).toEqual(["check_update"])
    expect(shell.holds).toEqual([true, false, true])
    await reject("check_update", "other")
    await draw(false)
    await pass(0)
    expect(count("check_update")).toBe(2)
})

test("an update downloads, installs and shows only what is newer", async () => {
    await startUpdate()
    expect(update).toMatchObject({ state: "loading", version: "1.1.0", percent: 0 })
    expect(update.notes.map(({ version }) => version)).toEqual(["1.1.0"])
    await act(async () => shell.progress(40))
    expect(describeUpdate(update)).toEqual({ text: "Downloading 1.1.0, 40%. FissureLens opens again by itself.", tone: "news" })
    await act(async () => update.start())
    expect(count("download_update")).toBe(1)
    await resolve("download_update", true)
    expect(update.state).toBe("installing")
    expect(count("install_update")).toBe(1)
})

test("a reward screen stops the download, and it starts over after the screen", async () => {
    await startUpdate()
    await act(async () => shell.progress(40))
    await draw(true)
    expect(shell.holds).toEqual([false, true])
    await resolve("download_update", false)
    expect(update.state).toBe("loading")
    expect(count("download_update")).toBe(1)
    await draw(false)
    expect(count("download_update")).toBe(2)
    expect(update.percent).toBe(0)
})

test("a reward screen that opens when the download ends keeps the install waiting", async () => {
    await startUpdate()
    await act(async () => {
        shell.answers.download_update.resolve(true)
        await draw(true)
    })
    await pass(HOUR)
    expect(update.state).toBe("installing")
    expect(count("install_update")).toBe(0)
    await draw(false)
    expect(count("install_update")).toBe(1)
})

test("an install that a reward screen kept from starting is asked for again", async () => {
    await startUpdate()
    await resolve("download_update", true)
    await draw(true)
    await resolve("install_update", false)
    expect(update.state).toBe("installing")
    await draw(false)
    expect(count("install_update")).toBe(2)
})

test("a download that stops without a reward screen counts as failed", async () => {
    await startUpdate()
    await resolve("download_update", false)
    expect(update.state).toBe("failed")
})

test("a failure is forgotten when an even newer version is out", async () => {
    await startUpdate()
    await reject("download_update", "folder")
    await pass(24 * HOUR)
    await resolve("check_update", FOUND)
    expect(update.state).toBe("failed")
    await pass(24 * HOUR)
    await resolve("check_update", { ...FOUND, version: "1.2.0" })
    expect(describeUpdate(update)?.text).toBe("FissureLens 1.2.0 is out.")
})

test("a step that fails says why, and the player can try again", async () => {
    await startUpdate()
    await reject("download_update", "folder")
    expect(describeUpdate(update)?.text).toContain("cannot write to its own folder")
    await act(async () => update.start())
    await resolve("download_update", true)
    await reject("install_update", "other")
    expect(describeUpdate(update)?.text).toBe("The update did not work. FissureLens 1.0.0 still runs.")
    await act(async () => update.start())
    expect(count("download_update")).toBe(3)
})

test("the first start after an update shows everything since the last version", async () => {
    await draw(false, "0.8.0")
    expect(shell.postChoices).toHaveBeenCalledExactlyOnceWith({ seen_version: "1.0.0" })
    expect(shell.calls).toContain("clean_update")
    // The settings come again with the new version, and the line stays until the next start.
    await draw(false, "1.0.0")
    expect(describeUpdate(update)?.text).toBe("Updated to 1.0.0.")
    expect(update.notes.map(({ version }) => version)).toEqual(["1.0.0", "0.9.0"])
})

test.each([
    ["the very first start", "", 1],
    ["any other start", "1.0.0", 0],
    ["an older exe", "1.2.0", 1],
])("%s says nothing", async (_, seen, saves) => {
    await draw(false, seen)
    expect(describeUpdate(update)).toBeNull()
    expect(shell.postChoices).toHaveBeenCalledTimes(saves)
})
