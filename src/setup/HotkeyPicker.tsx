import { useEffect, useEffectEvent, useRef, useState } from "react"
import { type Hotkey, postChoices, setHotkey } from "../lib/api"
import { type Pressed, readKeys, sayKey, spellKeys } from "../lib/hotkey"
import { Keys } from "../windows/Keys"

/** How long Ctrl, Alt and Shift still count after they went up. Nobody lets go of all keys at the same moment. */
const LET_GO_MS = 500

/** Props for HotkeyPicker. */
interface Props {
    /** The key that reads the screen now, or null before the shell has named it. */
    hotkey: Hotkey | null
}

/** What the last try led to. */
interface Outcome {
    /** The sentence for the player. */
    text: string
    /** Whether the player has to try again. */
    bad: boolean
}

/**
 * Say that another program has a hotkey.
 *
 * @param key The hotkey.
 * @returns The sentence.
 */
function describeTaken(key: string): string {
    return `Another program already uses ${sayKey(spellKeys(key))}. Try other keys.`
}

/**
 * Shows the hotkey and lets the player press another one. The current one is off while the player picks, so pressing it reads nothing. However the
 * picking ends, a hotkey is on again afterwards: the new one, or the old one.
 *
 * @param props The current hotkey.
 */
export function HotkeyPicker({ hotkey }: Props) {
    const [picking, setPicking] = useState(false)
    const [outcome, setOutcome] = useState<Outcome | null>(null)
    // What goes on when the picking ends.
    const wanted = useRef("")

    /** Let the player press keys. */
    function onChange(): void {
        wanted.current = hotkey?.key ?? ""
        setOutcome(null)
        setPicking(true)
    }

    /**
     * Try the keys that the player pressed.
     *
     * @param pressed What they mean.
     * @param isOver Tells whether the picking has ended in the meantime.
     */
    const onPressed = useEffectEvent(async (pressed: Pressed, isOver: () => boolean) => {
        if ("problem" in pressed) {
            setOutcome({ text: pressed.problem, bad: true })
            return
        }
        const { key } = pressed
        const works = await setHotkey(key)
        if (isOver()) {
            return
        }
        if (!works) {
            setOutcome({ text: describeTaken(key), bad: true })
            return
        }
        wanted.current = key
        setPicking(false)
        const saved = await postChoices({ hotkey: key })
        setOutcome(
            saved
                ? { text: "Saved. The new hotkey works from now on.", bad: false }
                : { text: "The new hotkey works until FissureLens closes, but it could not be saved. Try again in a moment.", bad: true },
        )
    })

    useEffect(() => {
        if (!picking) {
            return
        }
        let over = false
        /** The last press, until its key is up. A key that goes on while it is down would count as pressed at once. */
        let held: { code: string; pressed: Pressed } | null = null
        /** Which of Ctrl, Alt and Shift the last press had. */
        let modifiers = { ctrlKey: false, altKey: false, shiftKey: false }
        /** When one of them last went up. */
        let letGoAt = -Infinity

        /**
         * Remember what the player presses.
         *
         * @param event The key press.
         */
        function onDown(event: KeyboardEvent): void {
            event.preventDefault()
            if (event.code === "Escape") {
                setPicking(false)
                return
            }
            const { ctrlKey, altKey, shiftKey } = event
            modifiers = { ctrlKey, altKey, shiftKey }
            const pressed = readKeys(event)
            if (pressed && !event.repeat) {
                held = { code: event.code, pressed }
            }
        }

        /**
         * Try the keys once they are up. When another program uses them, Windows only tells us that the key went up, and not that it went down.
         *
         * @param event The key that went up.
         */
        function onUp(event: KeyboardEvent): void {
            event.preventDefault()
            if (held?.code === event.code) {
                void onPressed(held.pressed, () => over)
                held = null
                return
            }
            if (!readKeys(event)) {
                letGoAt = performance.now()
            } else if (!held) {
                const { code, keyCode, key, metaKey } = event
                const { ctrlKey, altKey, shiftKey } = performance.now() - letGoAt < LET_GO_MS ? modifiers : event
                const missed = readKeys({ code, keyCode, key, metaKey, ctrlKey, altKey, shiftKey })
                if (missed && "key" in missed) {
                    void onPressed(missed, () => over)
                }
            }
        }

        /** Stop when the player goes elsewhere. */
        function onBlur(): void {
            setPicking(false)
        }

        void setHotkey(null)
        window.addEventListener("keydown", onDown)
        window.addEventListener("keyup", onUp)
        window.addEventListener("blur", onBlur)
        return () => {
            over = true
            window.removeEventListener("keydown", onDown)
            window.removeEventListener("keyup", onUp)
            window.removeEventListener("blur", onBlur)
            void setHotkey(wanted.current)
        }
    }, [picking])

    return (
        <>
            <h2>Your hotkey</h2>
            <p>Prices show by themselves. If they ever do not, this key reads the screen at once.</p>
            <div className="row">
                <kbd className={picking ? "picking" : undefined}>{picking ? "Press the new keys..." : hotkey ? <Keys name={hotkey.key} /> : "-"}</kbd>
                <button disabled={!hotkey} onClick={picking ? () => setPicking(false) : onChange}>
                    {picking ? "Cancel" : "Change"}
                </button>
            </div>
            <p className={outcome?.bad ? "outcome bad" : "outcome"} role="status">
                {outcome?.text ?? (hotkey && !hotkey.works && !picking ? describeTaken(hotkey.key) : "")}
            </p>
        </>
    )
}
