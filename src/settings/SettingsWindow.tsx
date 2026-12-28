import { invoke } from "@tauri-apps/api/core"
import { type ReactNode, useEffect, useState } from "react"
import { postChoices, useHealth } from "../lib/api"
import { describeHotkey } from "../lib/hotkey"
import type { ApiEvent, Choices } from "../lib/types"
import { openSetup } from "../setup/events"
import { Choice } from "../windows/Choice"
import { Frame, MINIMIZE_KEY } from "../windows/Frame"
import { Keys } from "../windows/Keys"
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
    /** The controls. Left out when they stand below the row. */
    children?: ReactNode
}

/** The places for the minimized window and their names. */
const PLACES: [MinimizeTo, string][] = [
    ["taskbar", "Taskbar"],
    ["tray", "Tray"],
]
/** How long after the last key a typed number is saved. */
const TYPING_MS = 600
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

/** Props for PlatinumBox. */
interface PlatinumBoxProps {
    /** What the kiosk pays for the parts that the limit is for. */
    ducats: string
    /** The saved number. */
    value: number
    /** Whether it cannot be changed now. */
    disabled: boolean
    /** Saves a new number. Returns whether that worked. */
    onChange: (next: number) => Promise<boolean>
}

/**
 * A box for one platinum limit. It saves a moment after the last key, so that typing 15 does not save 1 first.
 *
 * @param props See `PlatinumBoxProps`.
 */
function PlatinumBox({ ducats, value, disabled, onChange }: PlatinumBoxProps) {
    // What is typed, or null while the box shows the saved number. It stays until that number is saved, or the old one would show for a moment.
    const [typed, setTyped] = useState<string | null>(null)
    const next = typed !== null && /^\d{1,3}$/.test(typed) && Number(typed) >= 1 ? Number(typed) : null

    /**
     * Save a number, and go back to the saved one if that does not work.
     *
     * @param number The number.
     */
    async function save(number: number): Promise<void> {
        if (!(await onChange(number))) {
            setTyped(null)
        }
    }

    /** Save what is typed right away. Anything that is not a number from 1 to 999 goes back to the saved one. */
    function finish(): void {
        if (next === null || next === value) {
            setTyped(null)
        } else {
            void save(next)
        }
    }

    useEffect(() => {
        if (next === null) {
            return
        }
        if (next === value) {
            setTyped(null)
            return
        }
        const timer = window.setTimeout(() => void save(next), TYPING_MS)
        return () => window.clearTimeout(timer)
        // `onChange` is a new function on every draw, and that must not start the wait again.
    }, [next, value])

    return (
        <label>
            {ducats} ducats
            <input
                type="number"
                min={1}
                max={999}
                aria-label={`Mark parts for ${ducats} ducats from this many platinum`}
                value={typed ?? value}
                disabled={disabled}
                onChange={(event) => setTyped(event.target.value)}
                onBlur={finish}
                onKeyDown={(event) => event.key === "Enter" && finish()}
            />
        </label>
    )
}

/** The Settings window. Every change counts at once, so there is no button to confirm it. */
export function SettingsWindow() {
    const shown = useShown("settings")
    const { link, hotkey } = useHealth(onEvent)
    // The main window goes by the same copy until the settings arrive.
    const [place, setPlace] = useState<MinimizeTo>(() => (localStorage.getItem(MINIMIZE_KEY) === "tray" ? "tray" : "taskbar"))
    const [startup, setStartup] = useState<Startup | null>(null)
    // The choices about the Ducat Kiosk, or null until they arrive.
    const [kiosk, setKiosk] = useState<Pick<Choices, "kiosk_on" | "kiosk_limits"> | null>(null)
    // Which change did not work, until the next one or until the window opens again.
    const [failed, setFailed] = useState<"place" | "startup" | "kiosk" | null>(null)

    /**
     * Take the saved choice. It also comes back after every change, so the control never shows something that is not saved.
     *
     * @param event Any event from the sidecar.
     */
    function onEvent(event: ApiEvent): void {
        if (event.type === "settings") {
            setPlace(event.minimize_to)
            setKiosk({ kiosk_on: event.kiosk_on, kiosk_limits: event.kiosk_limits })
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
     * Save a choice about the Ducat Kiosk.
     *
     * @param change The one that changes.
     * @returns Whether it was saved.
     */
    async function onKiosk(change: Partial<Choices>): Promise<boolean> {
        const saved = await postChoices(change)
        setFailed(saved ? null : "kiosk")
        return saved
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
                <h2>Ducat Kiosk</h2>
                <Row
                    name="Prices at the Ducat Kiosk"
                    text={failed === "kiosk" ? "That could not be saved. Try again in a moment." : "Under every part, and beside the sell list."}
                    bad={failed === "kiosk"}
                >
                    <input
                        type="checkbox"
                        className="switch"
                        aria-label="Prices at the Ducat Kiosk"
                        checked={kiosk?.kiosk_on ?? true}
                        disabled={!kiosk || link !== "up"}
                        onChange={() => kiosk && void onKiosk({ kiosk_on: !kiosk.kiosk_on })}
                    />
                </Row>
                <Row name="Mark parts worth at least" text="In platinum, for each ducat value. Marked in color, and counted in the warning above the sell list." off={!kiosk?.kiosk_on} />
                <div className={kiosk?.kiosk_on ? "limits" : "limits off"}>
                    {Object.entries(kiosk?.kiosk_limits ?? {}).map(([ducats, limit]) => (
                        <PlatinumBox key={ducats} ducats={ducats} value={limit} disabled={!kiosk?.kiosk_on || link !== "up"} onChange={(next) => onKiosk({ kiosk_limits: { [ducats]: next } })} />
                    ))}
                </div>
                <h2>Hotkey and setup</h2>
                <Row name="Hotkey" text={hotkey && !hotkey.works ? describeHotkey(hotkey) : "Reads the screen at once, if prices do not show."} bad={hotkey?.works === false}>
                    <kbd>{hotkey ? <Keys name={hotkey.key} /> : "-"}</kbd>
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
