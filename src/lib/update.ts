import { Channel, invoke } from "@tauri-apps/api/core"
import { useEffect, useMemo, useRef, useState } from "react"
import changelog from "../../CHANGELOG.md?raw"
import { postChoices, useVersion } from "./api"
import { type Version, compareVersions, parseChangelog, versionsAfter } from "./changelog"
import type { Message } from "./health"

/** How long to wait after a check that worked, and after one that did not. */
const DAY_MS = 24 * 60 * 60 * 1000
const HOUR_MS = 60 * 60 * 1000

/** Why a step did not work, see `src-tauri/src/update.rs`. */
type Trouble = "folder" | "other"

/** A newer version, as the shell describes it. */
interface Found {
    /** Such as `1.1.0`. */
    version: string
    /** The release's changelog. */
    notes: string
}

/** Where an update is, and what the player can read about it. */
export interface UpdateState {
    /** `done` means that this is the first start after an update. */
    state: "none" | "found" | "loading" | "installing" | "failed" | "done"
    /** The version that the state is about. */
    version: string
    /** The version that runs right now. */
    running: string
    /** How much of it is here, from 0 to 100. */
    percent: number
    /** Why it failed. */
    trouble: Trouble
    /** What is new in it, newest first. */
    notes: Version[]
    /** Start the update, or try it again. It does nothing when there is none or when it is running already. */
    start: () => void
}

/**
 * Look for updates once a day, and install one when the player asks for it. None of it happens while a reward screen is open. A download stops then,
 * and starts over when the screen is closed.
 *
 * @param rewardsOpen Whether a reward screen or the Ducat Kiosk is open.
 * @param seen The version that ran last, which is empty on the very first start. Null before the settings are there.
 * @returns How things are.
 */
export function useUpdate(rewardsOpen: boolean, seen: string | null): UpdateState {
    const running = useVersion()
    const [found, setFound] = useState<Found | null>(null)
    const [state, setState] = useState<"found" | "loading" | "installing" | "failed">("found")
    const [percent, setPercent] = useState(0)
    const [trouble, setTrouble] = useState<Trouble>("other")
    const [checkAt, setCheckAt] = useState(0)
    // The version before this one, when this is the first start after an update.
    const [before, setBefore] = useState<string | null>(null)
    const busy = state === "loading" || state === "installing"
    const notes = useMemo(() => {
        if (found) {
            return versionsAfter(parseChangelog(found.notes), running)
        }
        return before ? versionsAfter(parseChangelog(changelog), before) : []
    }, [found, running, before])

    // Settled once the shell knows whether a reward screen is open. It stops what is running then, and refuses everything new.
    const told = useRef<Promise<unknown>>(Promise.resolve())

    useEffect(() => {
        // One after the other, so the shell never ends up with the older of two answers. This effect comes first, because the others wait for it.
        told.current = told.current.then(() => invoke("hold_updates", { on: rewardsOpen }))
    }, [rewardsOpen])

    useEffect(() => {
        if (rewardsOpen || busy) {
            return
        }
        let current = true

        /** Ask the server once. A check that does not work says nothing, because the player did not ask for it. */
        async function check(): Promise<void> {
            await told.current
            const answer = await invoke<Found | null>("check_update").catch(() => undefined)
            if (!current) {
                return
            }
            if (answer !== undefined) {
                setFound(answer)
                if (answer?.version !== found?.version) {
                    setState("found")
                }
            }
            setCheckAt(Date.now() + (answer === undefined ? HOUR_MS : DAY_MS))
        }

        const timer = window.setTimeout(() => void check(), Math.max(0, checkAt - Date.now()))
        return () => {
            current = false
            window.clearTimeout(timer)
        }
    }, [rewardsOpen, busy, checkAt, found])

    useEffect(() => {
        if (state !== "loading" || rewardsOpen) {
            return
        }
        let current = true
        const progress = new Channel<number>((value) => {
            if (current) {
                setPercent(value)
            }
        })
        setPercent(0)

        /** Download it. Only a reward screen stops that, and then this answer does not count any more. */
        async function download(): Promise<void> {
            await told.current
            const whole = await invoke<boolean>("download_update", { progress })
            if (current) {
                if (whole) {
                    setState("installing")
                } else {
                    fail("other")
                }
            }
        }

        download().catch((reason: Trouble) => {
            if (current) {
                fail(reason)
            }
        })
        return () => {
            current = false
        }
    }, [state, rewardsOpen])

    useEffect(() => {
        if (state !== "installing" || rewardsOpen) {
            return
        }
        // The app ends when this works. When a reward screen opened just before, nothing happens, and it is asked again after the screen.
        told.current.then(() => invoke("install_update")).catch(fail)
    }, [state, rewardsOpen])

    useEffect(() => {
        if (seen === null || !running) {
            return
        }
        // The settings are there, so this version works and the one before it can go.
        void invoke("clean_update")
        if (seen !== running) {
            void postChoices({ seen_version: running })
            if (seen && compareVersions(running, seen) > 0) {
                setBefore(seen)
            }
        }
    }, [seen, running])

    /**
     * Give up until the player tries again.
     *
     * @param reason Why.
     */
    function fail(reason: Trouble): void {
        setTrouble(reason)
        setState("failed")
    }

    /** Start the download, or only the install when the download is still there. */
    function start(): void {
        if (found && canUpdate(state)) {
            setState("loading")
        }
    }

    const shared = { running, percent, trouble, notes, start }
    return found ? { ...shared, state, version: found.version } : { ...shared, state: before ? "done" : "none", version: running }
}

/**
 * Say how the update is.
 *
 * @param update The update.
 * @returns One line for the main window, or null when there is nothing to say.
 */
export function describeUpdate({ state, version, running, percent, trouble }: UpdateState): Message | null {
    const texts: Record<UpdateState["state"], string | null> = {
        none: null,
        found: `FissureLens ${version} is out.`,
        loading: `Downloading ${version}, ${percent}%. FissureLens opens again by itself.`,
        installing: `Starting ${version}.`,
        failed:
            trouble === "folder"
                ? `The update did not work, because FissureLens cannot write to its own folder. Move FissureLens to another one, or get ${version} from GitHub.`
                : `The update did not work. FissureLens ${running} still runs.`,
        done: `Updated to ${version}.`,
    }
    const text = texts[state]
    return text === null ? null : { text, tone: "news" }
}

/**
 * Tell whether the player can start the update right now.
 *
 * @param state Where the update is.
 * @returns Whether to show the button.
 */
export function canUpdate(state: UpdateState["state"]): boolean {
    return state === "found" || state === "failed"
}
