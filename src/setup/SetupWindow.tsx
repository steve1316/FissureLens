import { emitTo } from "@tauri-apps/api/event"
import { getCurrentWindow } from "@tauri-apps/api/window"
import { useEffect, useEffectEvent, useMemo, useState } from "react"
import { useSample } from "../editor/useSample"
import { postChoices, useHealth } from "../lib/api"
import { checkSetup } from "../lib/health"
import type { ApiEvent, SettingsEvent } from "../lib/types"
import { type LayoutName, defaultLook, openDocument } from "../overlay/look"
import { Frame } from "../windows/Frame"
import { Steps } from "../windows/Steps"
import { useShown } from "../windows/useShown"
import { HotkeyPicker } from "./HotkeyPicker"
import { LookPicker } from "./LookPicker"
import { PICK_LAYOUT, SETUP_PART, type SetupPart } from "./events"
import "./setup.css"

/** The steps of the whole setup. */
const STEPS = ["game", "hotkey", "look"] as const
/** How many sample prices to show on the game. */
const SAMPLES = 4

/** Close the window. The shell only hides it. */
function close(): void {
    void getCurrentWindow().close()
}

/**
 * The setup: the game, the hotkey and the look, one after the other. It opens by itself until the player has been through it once. Settings can
 * open it again, or only its hotkey step. Like the other windows it is made hidden and only ever hides.
 */
export function SetupWindow() {
    const health = useHealth(onEvent)
    const sample = useSample()
    const shown = useShown("setup")
    const [settings, setSettings] = useState<SettingsEvent | null>(null)
    const [part, setPart] = useState<SetupPart>("all")
    const [index, setIndex] = useState(0)
    // The layout that was just picked, until the editor has saved it.
    const [picked, setPicked] = useState<LayoutName | null>(null)
    const [notice, setNotice] = useState("")
    const status = health.link === "up" ? health.status : null
    // Read once, because the pictures measure their text again for every new look.
    const saved = useMemo(() => settings && (openDocument(settings.overlay) ?? defaultLook()), [settings])
    const look = saved && { ...saved, layout: picked ?? saved.layout }
    const fullscreen = status?.problems.includes("fullscreen")
    const whole = part === "all"
    const step = whole ? STEPS[index] : "hotkey"
    const last = index === STEPS.length - 1

    /**
     * Handle an event from the sidecar.
     *
     * @param event The event.
     */
    function onEvent(event: ApiEvent): void {
        sample.receive(event)
        if (event.type === "settings") {
            setSettings(event)
            setPicked(null)
        }
    }

    /**
     * Go to a step. The samples on the game belong to the last one, so they never stay behind.
     *
     * @param next The step's place in the list.
     */
    function goTo(next: number): void {
        if (sample.showing) {
            sample.hide()
        }
        setNotice("")
        setIndex(next)
    }

    /**
     * Start from the beginning.
     *
     * @param next The part to show.
     */
    const start = useEffectEvent((next: SetupPart) => {
        goTo(0)
        setPart(next)
    })

    /** Clean up, however the window was closed. */
    const onClosed = useEffectEvent(() => {
        start("all")
        if (!settings?.setup_done) {
            void postChoices({ setup_done: true })
        }
    })

    useEffect(() => {
        if (shown) {
            return () => onClosed()
        }
    }, [shown])

    useEffect(() => {
        const listening = getCurrentWindow().listen<SetupPart>(SETUP_PART, (event) => start(event.payload))
        return () => void listening.then((stop) => stop())
    }, [])

    /**
     * Pick a layout. The editor's window changes and saves it, because it is the only one that writes the look.
     *
     * @param layout The layout.
     */
    function onPick(layout: LayoutName): void {
        if (layout !== look?.layout) {
            setPicked(layout)
            void emitTo("editor", PICK_LAYOUT, layout)
        }
    }

    /** Put sample prices on the game, or say that it did not work. */
    async function onShow(): Promise<void> {
        setNotice((await sample.show(SAMPLES)) ? "" : "That did not work. It needs Warframe on the screen and no reward screen open.")
    }

    /**
     * Say what Show in-game does, or why it is off.
     *
     * @returns The sentence.
     */
    function describeShow(): string {
        if (!status?.game) {
            return "Start Warframe to see them in place."
        }
        return fullscreen ? "Fullscreen hides them. Set Borderless or Windowed first." : notice || "Shows them on the game, where they will be."
    }

    return (
        <Frame title="FissureLens - Setup" fit>
            <div className={whole ? "setup whole" : "setup"}>
                {step === "game" ? (
                    <>
                        <h2>Your game</h2>
                        <Steps steps={checkSetup(health)} />
                        <p className="hint">
                            FissureLens is a fan project, not made or approved by Digital Extremes. It only reads the screen, the game's log and its display settings, and never changes the game or
                            sends it anything.
                        </p>
                    </>
                ) : null}
                {step === "hotkey" ? <HotkeyPicker hotkey={health.hotkey} /> : null}
                {step === "look" ? (
                    <>
                        <h2>How prices look</h2>
                        <p>Pick one to start with. Colors, size, place and more are in the Overlay window.</p>
                        <LookPicker look={look} onPick={onPick} />
                        <div className="row">
                            <button disabled={!status?.game || fullscreen} onClick={() => (sample.showing ? sample.hide() : void onShow())}>
                                {sample.showing ? "Hide in-game" : "Show in-game"}
                            </button>
                            <span className="hint" role="status">
                                {describeShow()}
                            </span>
                        </div>
                    </>
                ) : null}
            </div>
            <footer className="dialog-bar setup-bar">
                {whole && !last ? (
                    <button className="plain" onClick={close}>
                        Skip setup
                    </button>
                ) : null}
                <span>{whole ? `${index + 1} of ${STEPS.length}` : null}</span>
                {whole && index ? <button onClick={() => goTo(index - 1)}>Back</button> : null}
                <button className="main" onClick={whole && !last ? () => goTo(index + 1) : close}>
                    {!whole ? "Done" : last ? "Finish" : "Next"}
                </button>
            </footer>
        </Frame>
    )
}
