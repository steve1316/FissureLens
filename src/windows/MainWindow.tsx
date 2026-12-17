import { useHealth, useVersion } from "../lib/api"
import { describeLastRead, describePrices, findMessages } from "../lib/health"
import { Frame } from "./Frame"

/** The small window: the prices, the last read and one sentence that says how things are. */
export function MainWindow() {
    const version = useVersion()
    const health = useHealth()
    const status = health.link === "up" ? health.status : null
    const messages = findMessages(health)
    const { tone } = messages[0]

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
            </div>
        </Frame>
    )
}
