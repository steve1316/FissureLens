import { useState } from "react"
import { postRefresh } from "../lib/api"
import { type Health, describeDetails, describeRead, findSteps } from "../lib/health"
import type { SetupPart } from "../setup/events"
import { Steps } from "./Steps"

/** What the last press on Copy details did. */
interface Copied {
    /** The text. */
    text: string
    /** Whether it is on the clipboard. */
    worked: boolean
}

/** Props for Checks. */
interface Props {
    /** What is known. */
    health: Health
    /** The app's version, for the copied text. */
    version: string
    /** Called with the part of the setup to open. */
    onSetup: (part: SetupPart) => void
}

/**
 * The part of the main window that the Checks button opens: the steps between a reward screen and its prices, the hotkey and the last reads. The
 * first broken step tells the player where to look.
 *
 * @param props What is known.
 */
export function Checks({ health, version, onSetup }: Props) {
    const [copied, setCopied] = useState<Copied | null>(null)
    const reads = health.status?.reads ?? []

    /** Put the facts on the clipboard, and show what they are. */
    async function onCopy(): Promise<void> {
        const text = describeDetails(version, health)
        const worked = await navigator.clipboard.writeText(text).then(
            () => true,
            () => false,
        )
        setCopied({ text, worked })
    }

    return (
        <div className="checks">
            <Steps steps={findSteps(health)} onPress={(does) => (does === "refresh" ? void postRefresh() : onSetup("hotkey"))} />
            <h2>Last reads</h2>
            {reads.length ? (
                <table>
                    <tbody>
                        {reads.map((read) => {
                            const { time, result } = describeRead(read)
                            return (
                                <tr key={read.at} className={read.reason ? "failed" : undefined}>
                                    <td>{time}</td>
                                    <td>{result}</td>
                                </tr>
                            )
                        })}
                    </tbody>
                </table>
            ) : (
                <p className="hint">None yet. The last ten show here until FissureLens closes.</p>
            )}
            <div className="copy">
                <button onClick={() => void onCopy()}>Copy details</button>
                <span className="hint" role="status">
                    {copied ? (copied.worked ? "Copied. Nothing was sent." : "Copying did not work. Select the text below.") : "For when you ask somebody for help."}
                </span>
                <button onClick={() => onSetup("all")}>Open setup</button>
            </div>
            {copied ? <pre>{copied.text}</pre> : null}
        </div>
    )
}
