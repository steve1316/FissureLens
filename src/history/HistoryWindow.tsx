import { formatClock, formatDay, formatPlatinum, isAssumed } from "../lib/format"
import type { HistoryOverview, Totals } from "../lib/types"
import { Frame } from "../windows/Frame"
import { Assumed, RunList } from "./RunList"
import { type History, useHistory } from "./useHistory"
import "./history.css"

/** Props for Total. */
interface TotalProps {
    /** Which time it is about. */
    name: string
    /** The totals. */
    totals: Totals
}

/**
 * One of the three totals at the top.
 *
 * @param props The time and its totals.
 */
function Total({ name, totals }: TotalProps) {
    return (
        <div>
            <dt>{name}</dt>
            <dd>
                {formatPlatinum(totals.platinum)} p
                <small>
                    <Assumed totals={totals} /> {totals.ducats} d
                </small>
            </dd>
        </div>
    )
}

/**
 * Check whether anything on the page is dashed. An assumed pick without a price is not in any total.
 *
 * @param overview The runs and the totals.
 * @param open The run that is unfolded, or null.
 * @returns Whether the page needs its key.
 */
function hasAssumed(overview: HistoryOverview, open: History["open"]): boolean {
    return overview.all.assumed > 0 || Boolean(open?.screens?.some(isAssumed))
}

/**
 * The History window: what the picked rewards were worth, and every reward screen by run. It is made hidden when the app starts and only hides after
 * that, so the time to undo a deletion goes on while it is closed.
 */
export function HistoryWindow() {
    const history = useHistory()
    const { overview, open, deleted, notice, undo, exportCsv } = history

    return (
        <Frame title="History">
            <div className="history">
                <div className="scroll">
                    {overview ? (
                        <>
                            <dl className="totals">
                                <Total name="Today" totals={overview.today} />
                                <Total name="This week" totals={overview.week} />
                                <Total name="All time" totals={overview.all} />
                            </dl>
                            {hasAssumed(overview, open) ? (
                                <p className="key">
                                    <span className="assumed">12 p</span>
                                    <span>
                                        Dashed means assumed: FissureLens didn't catch which card you picked, so it counted the best one, or the far left one if you didn't pick. Click an offer to fix
                                        it.
                                    </span>
                                </p>
                            ) : null}
                            {overview.runs.length ? <RunList runs={overview.runs} history={history} /> : <p className="empty">No relics yet. Rewards show here after your first relic.</p>}
                        </>
                    ) : null}
                </div>
                {deleted ? (
                    <div className="undo" role="status">
                        Deleted the run from {formatDay(deleted.started_at, new Date())}, {formatClock(deleted.started_at)}.<button onClick={undo}>Undo</button>
                    </div>
                ) : null}
                <footer>
                    <button disabled={!overview?.runs.length} onClick={exportCsv}>
                        Save as CSV...
                    </button>
                    <span role="status">{notice ?? "Item names, prices, picks and times only."}</span>
                </footer>
            </div>
        </Frame>
    )
}
