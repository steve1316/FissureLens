import { invoke } from "@tauri-apps/api/core"
import { useEffect, useState } from "react"
import { useHealth, useVersion } from "../lib/api"
import { describeLastRead, describePrices, findAlert, findMessages } from "../lib/health"
import { Checks } from "./Checks"
import { Frame } from "./Frame"

/**
 * The small window: the prices, the last read and one sentence that says how things are. The Checks button opens the details below it and closes
 * them again. It also keeps the tray icon up to date, because it is there for as long as the app runs.
 */
export function MainWindow() {
    const version = useVersion()
    const health = useHealth()
    const [checking, setChecking] = useState(false)
    const status = health.link === "up" ? health.status : null
    const messages = findMessages(health)
    const { tone } = messages[0]
    const alert = findAlert(messages)

    useEffect(() => {
        void invoke("set_alert", { alert })
    }, [alert])

    return (
        <Frame title="FissureLens" version={version} fit>
            <div className="summary">
                <dl>
                    <div>
                        <dt>Prices</dt>
                        <dd>{status ? describePrices(status.prices) : "-"}</dd>
                    </div>
                    <div>
                        <dt>Last read</dt>
                        <dd>{status ? describeLastRead(status.reads[0]) : "-"}</dd>
                    </div>
                </dl>
            </div>
            <div className={`say ${tone}`}>
                <div role="status">
                    {messages.map(({ text }) => (
                        <p key={text}>{text}</p>
                    ))}
                </div>
                <button aria-expanded={checking} onClick={() => setChecking(!checking)}>
                    Checks
                    <svg viewBox="0 0 10 6" width="9" height="6" aria-hidden="true">
                        <path d="M1 1l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.6" />
                    </svg>
                </button>
            </div>
            {checking ? <Checks health={health} version={version} /> : null}
        </Frame>
    )
}
