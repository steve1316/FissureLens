import { invoke } from "@tauri-apps/api/core"
import { emitTo } from "@tauri-apps/api/event"
import { type ReactNode, useEffect, useRef, useState } from "react"
import { setHotkey, useHealth, useVersion } from "../lib/api"
import { describeLastRead, describePrices, findAlert, findMessages } from "../lib/health"
import { formatPlatinum } from "../lib/format"
import type { ApiEvent, StatusEvent } from "../lib/types"
import { SETUP_PART, type SetupPart } from "../setup/events"
import { Checks } from "./Checks"
import { Frame, MINIMIZE_KEY } from "./Frame"
import { useShown } from "./useShown"

/** Props for WindowButton. */
interface WindowButtonProps {
    /** The window's name in `tauri.conf.json`. */
    label: string
    /** The button's text. */
    text: string
    /** The shapes of its icon, in a box of 24 by 24. */
    children: ReactNode
}

/**
 * A button that opens one of the other windows and closes it again. The player can also close that window with its own button, so the shell says
 * when it is open.
 *
 * @param props Which window, and how the button looks.
 */
function WindowButton({ label, text, children }: WindowButtonProps) {
    const open = useShown(label)

    return (
        <button className="tool" aria-pressed={open} onClick={() => void invoke("toggle_window", { label })}>
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
                {children}
            </svg>
            {text}
        </button>
    )
}

/**
 * Describe what the running game's rewards were worth.
 *
 * @param run The totals, or null before the first reward.
 * @returns Such as `57 p, 21 p assumed`.
 */
function describeRun(run: StatusEvent["run"]): string {
    if (!run) {
        return "-"
    }
    return `${formatPlatinum(run.platinum)} p${run.assumed ? `, ${formatPlatinum(run.assumed)} p assumed` : ""}`
}

/**
 * Open the setup, or bring it to the front.
 *
 * @param part What it should show.
 */
async function openSetup(part: SetupPart): Promise<void> {
    await emitTo("setup", SETUP_PART, part)
    await invoke("open_window", { label: "setup" })
}

/**
 * The small window: the prices, the last read, the running game's rewards and one sentence that says how things are. The Checks button opens the
 * details below it and closes them again, and the other two buttons do the same with their windows. It is there for as long as the app runs, so it
 * also keeps the tray icon up to date, turns the hotkey on and opens the setup on the first start.
 */
export function MainWindow() {
    const version = useVersion()
    const health = useHealth(onEvent)
    const [checking, setChecking] = useState(false)
    const started = useRef(false)
    const status = health.link === "up" ? health.status : null
    const messages = findMessages(health)
    const { tone } = messages[0]
    const alert = findAlert(messages)

    /**
     * Do what the saved settings ask for. They come again after every change and every new connection, and the hotkey and the setup only count once.
     *
     * @param event Any event from the sidecar.
     */
    function onEvent(event: ApiEvent): void {
        if (event.type !== "settings") {
            return
        }
        localStorage.setItem(MINIMIZE_KEY, event.minimize_to)
        void invoke("set_minimize_to", { tray: event.minimize_to === "tray" })
        if (started.current) {
            return
        }
        started.current = true
        void setHotkey(event.hotkey)
        if (!event.setup_done) {
            void openSetup("all")
        }
    }

    useEffect(() => {
        void invoke("set_alert", { alert })
    }, [alert])

    return (
        <Frame title="FissureLens" version={version} fit stretch>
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
                    <div>
                        <dt>This run</dt>
                        <dd>{describeRun(status?.run ?? null)}</dd>
                    </div>
                </dl>
                <WindowButton label="editor" text="Overlay">
                    <path d="M3 5h18v14H3z" fill="none" stroke="currentColor" strokeWidth="1.6" />
                    <path d="M6.5 9.5h4v3h-4zM13.5 9.5h4v3h-4z" fill="currentColor" />
                </WindowButton>
                <WindowButton label="history" text="History">
                    <path d="M4 6h16M4 12h16M4 18h10" fill="none" stroke="currentColor" strokeWidth="1.6" />
                </WindowButton>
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
            {checking ? <Checks health={health} version={version} onSetup={(part) => void openSetup(part)} /> : null}
        </Frame>
    )
}
