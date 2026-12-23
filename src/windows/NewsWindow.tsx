import { invoke } from "@tauri-apps/api/core"
import { emitTo } from "@tauri-apps/api/event"
import { getCurrentWindow } from "@tauri-apps/api/window"
import { useEffect, useState } from "react"
import { formatDate } from "../lib/format"
import { NEWS, type News, START_UPDATE } from "../news/events"
import { Frame } from "./Frame"

/** Props for Changes. */
interface ChangesProps {
    /** The heading. */
    title: string
    /** The changes below it. */
    changes: string[]
}

/**
 * One group of changes. Without any there is no heading either.
 *
 * @param props The heading and the changes.
 */
function Changes({ title, changes }: ChangesProps) {
    if (changes.length === 0) {
        return null
    }
    return (
        <>
            <h4>{title}</h4>
            <ul>
                {changes.map((change) => (
                    <li key={change}>{change}</li>
                ))}
            </ul>
        </>
    )
}

/** Close the window. */
function close(): void {
    void getCurrentWindow().close()
}

/** What is new in the versions that the player does not have yet, or just got. The main window says which ones those are. */
export function NewsWindow() {
    const [{ versions, canUpdate }, setNews] = useState<News>({ versions: [], canUpdate: false })

    useEffect(() => {
        const listening = getCurrentWindow().listen<News>(NEWS, (event) => setNews(event.payload))
        return () => void listening.then((stop) => stop())
    }, [])

    /** Let the main window start the update. It also shows how far it is. */
    function update(): void {
        void emitTo("main", START_UPDATE)
        close()
    }

    return (
        <Frame title="FissureLens - What's new" fit>
            <div className="notes" tabIndex={0} role="region" aria-label="Changes">
                {versions.map(({ version, date, added, fixed }) => (
                    <section key={version}>
                        <h3>
                            {version}
                            <small>{formatDate(date)}</small>
                        </h3>
                        <Changes title="New" changes={added} />
                        <Changes title="Fixed" changes={fixed} />
                    </section>
                ))}
                {versions.length === 0 ? <p>The changes are on GitHub.</p> : null}
            </div>
            <footer className="dialog-bar notes-bar">
                <button onClick={() => void invoke("open_page")}>GitHub</button>
                <button onClick={close}>Close</button>
                {canUpdate ? (
                    <button className="main" onClick={update}>
                        Update
                    </button>
                ) : null}
            </footer>
        </Frame>
    )
}
