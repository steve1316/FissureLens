import { save } from "@tauri-apps/plugin-dialog"
import { useEffect, useRef, useState } from "react"
import { deleteRun, getHistory, getScreens, postExport, postPick, useEvents } from "../lib/api"
import type { HistoryOverview, RewardScreen, RunSummary } from "../lib/types"
import { useQuitting } from "../lib/useQuitting"

/** How long a deleted run can be brought back. */
const UNDO_MS = 10_000

/** A run and its reward screens. */
interface OpenRun {
    /** The run's id. */
    id: number
    /** Its screens, newest first. Null until they arrive. */
    screens: RewardScreen[] | null
}

/** What the History window shows and can do. */
export interface History {
    /** Every run and the totals, without a run that is about to be deleted. Null until they arrive. */
    overview: HistoryOverview | null
    /** The run that is unfolded, or null. */
    open: OpenRun | null
    /** The run that the player deleted a moment ago and can still bring back. */
    deleted: RunSummary | null
    /** How the last thing went that the player asked for, or null. */
    notice: string | null
    /** Unfold a run and fold the others, or fold it when it is open. */
    toggle: (run: number) => void
    /** Correct which reward was picked. */
    pick: (screen: number, position: number) => void
    /** Delete a run, with some time to undo it. */
    remove: (run: RunSummary) => void
    /** Bring the deleted run back. */
    undo: () => void
    /** Ask where to, then save everything as a CSV file. */
    exportCsv: () => void
}

/**
 * Keep the saved rewards up to date for as long as the window lives. They are loaded again whenever something about them was saved.
 *
 * @returns The rewards and everything that the player can do with them.
 */
export function useHistory(): History {
    const [overview, setOverview] = useState<HistoryOverview | null>(null)
    const [open, setOpen] = useState<OpenRun | null>(null)
    const [deleted, setDeleted] = useState<RunSummary | null>(null)
    const [notice, setNotice] = useState<string | null>(null)
    // The same as `open` and `deleted`, for answers that arrive later.
    const openId = useRef<number | null>(null)
    const deletedId = useRef<number | null>(null)
    // When the player clicked on delete, in seconds since 1970.
    const clickedAt = useRef(0)
    // Counts the loads, so that an old answer never replaces a newer one.
    const loads = useRef(0)
    // The running run that was unfolded by itself. That happens once for each, or it would undo what the player did.
    const unfolded = useRef<number | null>(null)
    const timer = useRef<number | undefined>(undefined)
    const link = useEvents((event) => {
        if (event.type === "history_changed") {
            void load()
        }
    })
    // Nobody can undo it any more.
    useQuitting(() => void finishDelete())

    useEffect(() => {
        if (link !== "up") {
            return
        }
        void load()
        /** Load again when the player comes back, because `Today` may be over. */
        const onFocus = (): void => void load()
        window.addEventListener("focus", onFocus)
        return () => window.removeEventListener("focus", onFocus)
    }, [link])

    /** Load the overview and the open run's screens. */
    async function load(): Promise<void> {
        const number = ++loads.current
        const answer = await getHistory(deletedId.current)
        if (!answer || number !== loads.current) {
            return
        }
        const running = answer.runs.find((run) => run.ended_at === null)
        if (running && running.id !== unfolded.current) {
            unfolded.current = running.id
            openId.current ??= running.id
        }
        const id = openId.current
        const screens = id === null ? null : await getScreens(id)
        if (number === loads.current) {
            setOverview(answer)
            setOpen(id === null ? null : { id, screens })
        }
    }

    /**
     * Change which run is open.
     *
     * @param run The run's id, or null for none.
     */
    function show(run: number | null): void {
        openId.current = run
        setOpen(run === null ? null : { id: run, screens: null })
        void load()
    }

    /** Delete the run that is waiting for it, because its time is up or another one takes its place. */
    async function finishDelete(): Promise<void> {
        window.clearTimeout(timer.current)
        const id = deletedId.current
        if (id === null) {
            return
        }
        const gone = await deleteRun(id, clickedAt.current)
        // The player can have deleted another run by now.
        if (deletedId.current === id) {
            deletedId.current = null
            setDeleted(null)
        }
        if (!gone) {
            setNotice("The run could not be deleted.")
        }
        void load()
    }

    /**
     * Delete a run, with some time to undo it.
     *
     * @param run The run.
     */
    function remove(run: RunSummary): void {
        void finishDelete()
        deletedId.current = run.id
        clickedAt.current = Date.now() / 1000
        setDeleted(run)
        setNotice(null)
        timer.current = window.setTimeout(() => void finishDelete(), UNDO_MS)
        if (openId.current === run.id) {
            show(null)
        } else {
            void load()
        }
    }

    /** Bring the deleted run back. */
    function undo(): void {
        window.clearTimeout(timer.current)
        deletedId.current = null
        setDeleted(null)
        void load()
    }

    /**
     * Correct which reward was picked. The sidecar then says that the history changed, and that draws it.
     *
     * @param screen The reward screen's id.
     * @param position The reward's place from the left, starting at 0.
     */
    async function pick(screen: number, position: number): Promise<void> {
        setNotice((await postPick(screen, position)) ? null : "The change could not be saved.")
    }

    /** Ask where to, then save everything as a CSV file. */
    async function exportCsv(): Promise<void> {
        const path = await save({ defaultPath: "FissureLens history.csv", filters: [{ name: "CSV", extensions: ["csv"] }] })
        if (path) {
            const saved = await postExport(path, deletedId.current)
            setNotice(saved ? "Saved." : "The file could not be saved. Is it open in another program?")
        }
    }

    return {
        overview,
        open,
        deleted,
        notice,
        toggle: (run) => show(openId.current === run ? null : run),
        pick: (screen, position) => void pick(screen, position),
        remove,
        undo,
        exportCsv: () => void exportCsv(),
    }
}
