import { NOTES, countOf, formatClock, formatDay, formatPlatinum, wholePlatinum, isAssumed } from "../lib/format"
import type { Offer, RewardScreen, RunSummary, Totals } from "../lib/types"
import type { History } from "./useHistory"

/** Below this length a run's platinum per hour says nothing. */
const RATE_FROM_S = 15 * 60
const SECONDS_PER_HOUR = 3600

/** Props for Assumed. */
interface AssumedProps {
    /** The totals that it belongs to. */
    totals: Totals
}

/**
 * The part of a total that comes from picks that nobody saw, in a dashed box. The window's key explains it.
 *
 * @param props The totals.
 */
export function Assumed({ totals }: AssumedProps) {
    return totals.assumed ? <span className="assumed">{formatPlatinum(totals.assumed)} p</span> : null
}

/** Props for OfferButton. */
interface OfferButtonProps {
    /** The reward. */
    offer: Offer
    /** Whether it is the one that counts as picked. */
    picked: boolean
    /** Whether that is only assumed. */
    assumed: boolean
    /** Called when the player says that this was the one. */
    onPick: () => void
}

/**
 * One reward of a screen. A click makes it the picked one.
 *
 * @param props The reward and its state.
 */
function OfferButton({ offer, picked, assumed, onPick }: OfferButtonProps) {
    const note = offer.note ? NOTES[offer.note] : null
    return (
        <button className={picked && assumed ? "offer guess" : "offer"} aria-pressed={picked} onClick={onPick}>
            <span className="name">{offer.item ?? "?"}</span>
            <span className="price">
                {offer.platinum === null ? null : `${formatPlatinum(offer.platinum)} p`}
                {note ? <small>{note}</small> : null}
                {offer.ducats ? <small>{offer.ducats} d</small> : null}
            </span>
        </button>
    )
}

/** Props for ScreenRow. */
interface ScreenRowProps {
    /** The reward screen. */
    screen: RewardScreen
    /** Called with the place of the reward that the player says they picked. */
    onPick: (position: number) => void
}

/**
 * One reward screen: when it was, its rewards, and what is worth knowing about the pick.
 *
 * @param props The screen.
 */
function ScreenRow({ screen, onPick }: ScreenRowProps) {
    const best = Math.max(...screen.offers.map((offer) => wholePlatinum(offer.platinum ?? 0)))
    const missed = best > wholePlatinum(screen.offers[screen.pick]?.platinum ?? 0)
    const corrected = screen.pick_source === "player"
    return (
        <li>
            <time>{formatClock(screen.opened_at)}</time>
            <div className="offers">
                {screen.offers.map((offer) => (
                    <OfferButton key={offer.position} offer={offer} picked={offer.position === screen.pick} assumed={isAssumed(screen)} onPick={() => onPick(offer.position)} />
                ))}
            </div>
            {corrected || missed ? (
                <p>
                    {corrected ? <span className="corrected">set by you</span> : null}
                    {missed ? <span>best was {formatPlatinum(best)} p</span> : null}
                </p>
            ) : null}
        </li>
    )
}

/**
 * Work out a run's platinum per hour.
 *
 * @param run The run.
 * @param now The current time.
 * @returns Such as `42 p/h`, or null when the run is too short to tell.
 */
function describeRate(run: RunSummary, now: Date): string | null {
    const seconds = (run.ended_at ?? now.getTime() / 1000) - run.started_at
    return seconds < RATE_FROM_S ? null : `${Math.round((run.platinum * SECONDS_PER_HOUR) / seconds)} p/h`
}

/** Props for RunList. */
interface RunListProps {
    /** The runs, newest first. */
    runs: RunSummary[]
    /** Which one is open, and what the player can do. */
    history: History
}

/**
 * Every run as one line. A click on it shows its reward screens and folds the others.
 *
 * @param props The runs.
 */
export function RunList({ runs, history }: RunListProps) {
    const { open, toggle, pick, remove } = history
    const now = new Date()
    return runs.map((run) => {
        const isOpen = open?.id === run.id
        const rate = describeRate(run, now)
        const start = `${formatDay(run.started_at, now)}, ${formatClock(run.started_at)}`
        return (
            <section key={run.id}>
                <div className="run">
                    <button className="fold" aria-expanded={isOpen} onClick={() => toggle(run.id)}>
                        <svg viewBox="0 0 10 6" width="10" height="7" aria-hidden="true">
                            <path d="M1 1l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.6" />
                        </svg>
                        <b>
                            {start} - {run.ended_at === null ? "now" : formatClock(run.ended_at)}
                        </b>
                        {run.ended_at === null ? <span className="live">Running</span> : null}
                        <span className="sum">
                            {countOf(run.relics, "relic")} &middot; <b>{formatPlatinum(run.platinum)} p</b>
                            <Assumed totals={run} />
                            <small>{run.ducats} d</small>
                            {rate ? <small>{rate}</small> : null}
                        </span>
                    </button>
                    <button className="delete" aria-label={`Delete the run from ${start}`} onClick={() => remove(run)}>
                        <svg viewBox="0 0 10 10" width="9" height="9" aria-hidden="true">
                            <path d="M0.5 0.5l9 9M9.5 0.5l-9 9" stroke="currentColor" />
                        </svg>
                    </button>
                </div>
                {isOpen && open.screens ? (
                    <ol>
                        {open.screens.map((screen) => (
                            <ScreenRow key={screen.id} screen={screen} onPick={(position) => pick(screen.id, position)} />
                        ))}
                    </ol>
                ) : null}
            </section>
        )
    })
}
