import { useEffect, useRef, useState } from "react"
import { type AppSettings, postSettings } from "../lib/api"
import type { SettingsEvent } from "../lib/types"
import { useQuitting } from "../lib/useQuitting"
import { defaultLook, openDocument } from "../overlay/look"

/** How long the player has to pause before a change is saved. */
const SAVE_MS = 300
/** How long to wait after a save that failed. */
const RETRY_MS = 2000
/** How many steps can be undone. */
const UNDO_STEPS = 60
/** Changes of the same kind that follow each other this quickly are one step. */
const SAME_STEP_MS = 1000

/** The settings and everything around them. */
interface State {
    /** What the player sees, or null before the sidecar has sent the saved copy. */
    settings: AppSettings | null
    /** Earlier settings, oldest first. */
    past: AppSettings[]
    /** Whether the saved copy is the same as `settings`. */
    saved: boolean
}

/** What the editor works with. */
export interface SettingsStore {
    /** The current settings, or null while the app starts. */
    settings: AppSettings | null
    /** Whether they are on the disk. */
    saved: boolean
    /** Whether there is something to undo. */
    canUndo: boolean
    /** Use new settings. Quick changes with the same key count as one undo step. */
    change: (next: AppSettings, key?: string) => void
    /** Go back one step. */
    undo: () => void
    /** Take the saved copy from the sidecar. */
    receive: (event: SettingsEvent) => void
}

/**
 * Keep the look and the best pick rule. This window is the only one that writes them. It reads the saved copy once and knows best from then on, so
 * an older copy from a restarted sidecar never replaces the player's work.
 *
 * @param connected Whether there is a connection to the sidecar.
 * @returns The settings and how to change them.
 */
export function useSettings(connected: boolean): SettingsStore {
    const [{ settings, past, saved }, setState] = useState<State>({ settings: null, past: [], saved: true })
    const [failures, setFailures] = useState(0)
    const lastChange = useRef({ key: "", at: 0 })
    // One save at a time, so that an older one can never arrive last.
    const lastSave = useRef(Promise.resolve())

    /** Save the settings after every save that is already on its way. */
    function save(): void {
        if (!settings || saved) {
            return
        }
        lastSave.current = lastSave.current.then(async () => {
            if (await postSettings(settings)) {
                setFailures(0)
                setState((state) => (state.settings === settings ? { ...state, saved: true } : state))
            } else {
                setFailures((count) => count + 1)
            }
        })
    }

    useEffect(() => {
        if (!settings || saved || !connected) {
            return
        }
        const timer = window.setTimeout(save, failures ? RETRY_MS : SAVE_MS)
        return () => window.clearTimeout(timer)
    }, [settings, saved, connected, failures])

    // There is no time left to wait for the player's next change.
    useQuitting(save)

    return {
        settings,
        saved,
        canUndo: past.length > 0,
        change(next, key = "") {
            const now = Date.now()
            const sameStep = key !== "" && key === lastChange.current.key && now - lastChange.current.at < SAME_STEP_MS
            lastChange.current = { key, at: now }
            setState((state) => ({
                settings: next,
                past: sameStep || !state.settings ? state.past : [...state.past, state.settings].slice(-UNDO_STEPS),
                saved: false,
            }))
        },
        undo() {
            lastChange.current = { key: "", at: 0 }
            setState((state) => (state.past.length ? { settings: state.past[state.past.length - 1], past: state.past.slice(0, -1), saved: false } : state))
        },
        receive(event) {
            setState((state) => (state.settings ? state : { ...state, settings: { bestRule: event.best_rule, look: openDocument(event.overlay) ?? defaultLook() } }))
        },
    }
}
