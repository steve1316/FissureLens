import { useHealth } from "../lib/api"
import { describeLastRead, describePrices, findMessages } from "../lib/health"
import type { StatusEvent } from "../lib/types"
import "./home.css"

/** How reward screens are noticed. */
const TRIGGERS: Record<StatusEvent["trigger"], string> = {
    stream: "Noticed at once",
    log: "Noticed late, from the game's log file",
    none: "Only with {key}",
}

/**
 * The main window: what works, what does not, and what to do about it.
 */
export function Home() {
    const health = useHealth()
    const { link, status, hotkey } = health
    const rows =
        link === "up" && status && hotkey
            ? [
                  ["Warframe", status.game ? `Running, HUD scale ${Math.round(status.hud_scale * 100)}%` : "Not running, or minimized"],
                  ["Reward screens", TRIGGERS[status.trigger].replace("{key}", hotkey.key)],
                  ["Prices", describePrices(status.prices)],
                  ["Read the screen now", hotkey.key],
                  ["Last read", describeLastRead(status.reads[0])],
              ]
            : []
    return (
        <main className="home">
            <h1>FissureLens</h1>
            {findMessages(health).map(({ text, tone }) => (
                <p key={text} className={tone === "act" ? "problem" : undefined}>
                    {text}
                </p>
            ))}
            <dl>
                {rows.map(([label, value]) => (
                    <div key={label}>
                        <dt>{label}</dt>
                        <dd>{value}</dd>
                    </div>
                ))}
            </dl>
        </main>
    )
}
