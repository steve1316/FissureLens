import { invoke } from "@tauri-apps/api/core"
import { type ReactNode, useEffect, useState } from "react"
import { postChoices, useHealth } from "../lib/api"
import { describeHotkey, spellKeys } from "../lib/hotkey"
import type { ApiEvent, Choices } from "../lib/types"
import { openSetup } from "../setup/events"
import { Choice } from "../windows/Choice"
import { Frame, MINIMIZE_KEY } from "../windows/Frame"
import { useShown } from "../windows/useShown"
import "./settings.css"

/** Where the main window goes when the player minimizes it. */
type MinimizeTo = Choices["minimize_to"]

/** How FissureLens starts with Windows. The registry keeps it, see `src-tauri/src/startup.rs`. */
interface Startup {
    /** Whether Windows starts it. */
    on: boolean
    /** Whether that is minimized. */
    minimized: boolean
}

/** Props for Row. */
interface RowProps {
    /** What can be changed. */
    name: ReactNode
    /** What it means now. */
    text?: string
    /** Whether the text is about a problem. */
    bad?: boolean
    /** Whether it cannot be changed now. */
    off?: boolean
    /** The controls. */
    children: ReactNode
}

/** The places for the minimized window and their names. */
const PLACES: [MinimizeTo, string][] = [
    ["taskbar", "Taskbar"],
    ["tray", "Tray"],
]
/** What each place means. */
const PLACE_TEXTS: Record<MinimizeTo, string> = {
    taskbar: "It stays on the taskbar.",
    tray: "The window hides. Click the tray icon to bring it back.",
}

/**
 * One setting: its name and meaning on the left and its controls on the right.
 *
 * @param props The texts and the controls.
 */
function Row({ name, text, bad = false, off = false, children }: RowProps) {
    return (
        <div className={off ? "line off" : "line"}>
            <div>
                {name}
                {text ? (
                    <p className={bad ? "hint bad" : "hint"} role="status">
                        {text}
                    </p>
                ) : null}
            </div>
            {children}
        </div>
    )
}

/** The Settings window. Every change counts at once, so there is no button to confirm it. */
export function SettingsWindow() {
    const shown = useShown("settings")
    const { link, hotkey } = useHealth(onEvent)
    // The main window goes by the same copy until the settings arrive.
    const [place, setPlace] = useState<MinimizeTo>(() => (localStorage.getItem(MINIMIZE_KEY) === "tray" ? "tray" : "taskbar"))
    const [startup, setStartup] = useState<Startup | null>(null)
    // Which change did not work, until the next one or until the window opens again.
    const [failed, setFailed] = useState<"place" | "startup" | null>(null)

    /**
     * Take the saved choice. It also comes back after every change, so the control never shows something that is not saved.
     *
     * @param event Any event from the sidecar.
     */
    function onEvent(event: ApiEvent): void {
        if (event.type === "settings") {
            setPlace(event.minimize_to)
        }
    }

    useEffect(() => {
        if (!shown) {
            return
        }
        setFailed(null)
        /** Ask Windows again when the player comes back, because Task Manager can also change it. */
        const load = (): void => void invoke<Startup>("get_startup").then(setStartup)
        load()
        window.addEventListener("focus", load)
        return () => window.removeEventListener("focus", load)
    }, [shown])

    /**
     * Save where the main window goes.
     *
     * @param next The place.
     */
    async function onPlace(next: MinimizeTo): Promise<void> {
        setFailed((await postChoices({ minimize_to: next })) ? null : "place")
    }

    /**
     * Change how FissureLens starts with Windows.
     *
     * @param next What the player wants.
     */
    async function onStartup(next: Startup): Promise<void> {
        const now = await invoke<Startup>("set_startup", { ...next })
        // While it is off, Windows remembers nothing about the second switch.
        setStartup(now.on ? now : { ...now, minimized: next.minimized })
        setFailed(now.on === next.on && (!now.on || now.minimized === next.minimized) ? null : "startup")
    }

    return (
        <Frame title="Settings" fit>
            <div className="settings">
                <h2>Window</h2>
                <Row name="When I minimize" text={failed === "place" ? "That could not be saved. Try again in a moment." : PLACE_TEXTS[place]} bad={failed === "place"}>
                    <Choice label="When I minimize" options={PLACES} value={place} disabled={link === "up" ? [] : ["taskbar", "tray"]} onChange={(next) => void onPlace(next)} />
                </Row>
                <h2>Start</h2>
                <Row name="Start with Windows" text={failed === "startup" ? "Windows did not allow that change." : undefined} bad>
                    <input
                        type="checkbox"
                        className="switch"
                        aria-label="Start with Windows"
                        checked={startup?.on ?? false}
                        disabled={!startup}
                        onChange={() => startup && void onStartup({ ...startup, on: !startup.on })}
                    />
                </Row>
                <Row name="Start minimized" text={startup?.on ? "Only when Windows starts it." : "Needs Start with Windows."} off={!startup?.on}>
                    <input
                        type="checkbox"
                        className="switch"
                        aria-label="Start minimized"
                        checked={startup?.minimized ?? true}
                        disabled={!startup?.on}
                        onChange={() => startup && void onStartup({ ...startup, minimized: !startup.minimized })}
                    />
                </Row>
                <h2>Hotkey and setup</h2>
                <Row name="Hotkey" text={hotkey && !hotkey.works ? describeHotkey(hotkey) : "Reads the screen at once, if prices do not show."} bad={hotkey?.works === false}>
                    <kbd>{hotkey ? spellKeys(hotkey.key) : "-"}</kbd>
                    <button aria-label="Change the hotkey" onClick={() => void openSetup("hotkey")}>
                        Change
                    </button>
                </Row>
                <Row name="First-run setup" text="Check your game, pick a hotkey and choose a look.">
                    <button onClick={() => void openSetup("all")}>Open setup</button>
                </Row>
                <h2>Your data</h2>
                <Row name={<code>%LOCALAPPDATA%\FissureLens</code>} text="Settings, prices and history.">
                    <button onClick={() => void invoke("open_data_folder")}>Open folder</button>
                </Row>
            </div>
        </Frame>
    )
}
