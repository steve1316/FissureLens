import { invoke } from "@tauri-apps/api/core"
import { listen } from "@tauri-apps/api/event"
import { type ReactNode, useEffect, useEffectEvent, useRef, useState } from "react"
import { setHotkey, useHealth, useVersion } from "../lib/api"
import { addNews, describeLastRead, describePrices, findAlert, findMessages } from "../lib/health"
import { formatPlatinum } from "../lib/format"
import type { ApiEvent, StatusEvent } from "../lib/types"
import { canUpdate, describeUpdate, useUpdate } from "../lib/update"
import { START_UPDATE, openNews, sendNews } from "../news/events"
import { openSetup } from "../setup/events"
import { Checks } from "./Checks"
import { Frame, MINIMIZE_KEY } from "./Frame"
import { useToggle } from "./useShown"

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
 * A large button that opens one of the other windows and closes it again.
 *
 * @param props Which window, and how the button looks.
 */
function WindowButton({ label, text, children }: WindowButtonProps) {
    return (
        <button className="tool" {...useToggle(label)}>
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
                {children}
            </svg>
            {text}
        </button>
    )
}

/** The gear in the title bar. The settings are not needed often, so it is smaller than the other two buttons. */
function SettingsButton() {
    return (
        <button aria-label="Settings" title="Settings" {...useToggle("settings")}>
            <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                <circle cx="12" cy="12" r="3.4" />
                <circle cx="12" cy="12" r="6.6" />
                <path d="M12 2.5v3.2M12 18.3v3.2M2.5 12h3.2M18.3 12h3.2M5.3 5.3l2.3 2.3M16.4 16.4l2.3 2.3M5.3 18.7l2.3-2.3M16.4 7.6l2.3-2.3" />
            </svg>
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
 * The small window: the prices, the last read, the running game's rewards and one sentence that says how things are. The Checks button opens the
 * details below it and closes them again, and the other two buttons do the same with their windows. It is there for as long as the app runs, so it
 * also keeps the tray icon up to date, turns the hotkey on, opens the setup on the first start and looks for updates.
 */
export function MainWindow() {
    const version = useVersion()
    const health = useHealth(onEvent)
    const [checking, setChecking] = useState(false)
    const started = useRef(false)
    const [rewardsOpen, setRewardsOpen] = useState(false)
    const [kioskOpen, setKioskOpen] = useState(false)
    const [seen, setSeen] = useState<string | null>(null)
    const update = useUpdate(rewardsOpen || kioskOpen, seen)
    const status = health.link === "up" ? health.status : null
    const line = describeUpdate(update)
    const news = { versions: update.notes, canUpdate: canUpdate(update.state) }
    const messages = addNews(findMessages(health), line)
    const { tone } = messages[0]
    const alert = findAlert(messages)

    /**
     * Do what the saved settings ask for. They come again after every change and every new connection, and the hotkey and the setup only count once.
     *
     * @param event Any event from the sidecar.
     */
    function onEvent(event: ApiEvent): void {
        if (event.type === "screen_opened" || event.type === "screen_closed") {
            setRewardsOpen(event.type === "screen_opened")
        }
        if (event.type === "kiosk_read" || event.type === "kiosk_closed") {
            setKioskOpen(event.type === "kiosk_read")
        }
        if (event.type !== "settings") {
            return
        }
        localStorage.setItem(MINIMIZE_KEY, event.minimize_to)
        void invoke("set_minimize_to", { tray: event.minimize_to === "tray" })
        if (started.current) {
            return
        }
        started.current = true
        setSeen(event.seen_version)
        void setHotkey(event.hotkey)
        if (!event.setup_done) {
            void openSetup("all")
        }
    }

    useEffect(() => {
        void invoke("set_alert", { alert })
    }, [alert])

    useEffect(() => {
        // Without the sidecar nobody would say that the screen was closed.
        if (health.link !== "up") {
            setRewardsOpen(false)
            setKioskOpen(false)
        }
    }, [health.link])

    useEffect(() => {
        // The window can be open while the update moves on, and its button has to go then.
        void sendNews({ versions: update.notes, canUpdate: canUpdate(update.state) })
    }, [update.state, update.notes])

    const startUpdate = useEffectEvent(() => update.start())

    useEffect(() => {
        const listening = listen(START_UPDATE, () => startUpdate())
        return () => void listening.then((stop) => stop())
    }, [])

    return (
        <Frame title="FissureLens" version={version} fit stretch tools={<SettingsButton />}>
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
                    {messages.map(({ text, tone }) => (
                        <p key={text} className={tone}>
                            {text}
                        </p>
                    ))}
                </div>
                {line ? <button onClick={() => void openNews(news)}>What's new</button> : null}
                {news.canUpdate ? (
                    <button className="main" onClick={update.start}>
                        Update
                    </button>
                ) : null}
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
