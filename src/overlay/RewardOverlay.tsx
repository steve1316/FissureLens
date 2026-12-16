import type { CSSProperties } from "react"
import type { Card, Note } from "../lib/types"
import "./overlay.css"

/** Older prices than this get a line that says so. It is how long a price counts as fresh. */
const OLD_PRICE_S = 8 * 3600
/** From this price on a decimal says nothing, and the number needs the room. */
const WHOLE_FROM = 100

/** What stands in place of the number, or beside it for a weak price. */
const NOTES: Record<Note, string> = {
    unsure: "unsure",
    not_tradable: "not tradable",
    no_price: "no price",
    asking: "asking",
    few_sales: "few sales",
}

/** Props for RewardOverlay. */
interface Props {
    /** The cards, left to right. */
    cards: Card[]
    /** Physical pixels per unit. */
    scale: number
    /** Age of the oldest price shown in seconds, or null when none is shown. */
    priceAgeS: number | null
    /** Physical pixels per CSS pixel. */
    pixelRatio: number
}

/**
 * Write a price with one decimal at most.
 *
 * @param platinum The price.
 * @returns Such as `12` or `3.5`.
 */
function formatPlatinum(platinum: number): string {
    return String(platinum >= WHOLE_FROM ? Math.round(platinum) : Math.round(platinum * 10) / 10)
}

/**
 * The price strip on top of one card.
 *
 * @param card The card.
 * @param pixelRatio Physical pixels per CSS pixel.
 */
function PriceStrip({ card, pixelRatio }: { card: Card; pixelRatio: number }) {
    const note = card.note && NOTES[card.note]
    return (
        <div className={card.best ? "strip best" : "strip"} style={{ left: card.left / pixelRatio, top: card.top / pixelRatio }}>
            {card.platinum === null ? (
                <span className="word">{note}</span>
            ) : (
                <span className="platinum">
                    {formatPlatinum(card.platinum)}
                    <small>p</small>
                </span>
            )}
            <span className="lines">
                {card.ducats ? <span>{card.ducats} ducats</span> : null}
                {card.platinum === null ? null : <span className={note ? "weak" : undefined}>{note ?? `${card.volume} sold`}</span>}
            </span>
        </div>
    )
}

/**
 * Draw the prices over the cards. It knows nothing about windows or events, so a preview can use it too.
 *
 * @param props The cards and how big to draw them.
 */
export function RewardOverlay({ cards, scale, priceAgeS, pixelRatio }: Props) {
    const last = cards[cards.length - 1]
    const unit = scale / pixelRatio
    return (
        <div className="overlay" style={{ "--unit": `${unit}px` } as CSSProperties}>
            {cards.map((card, index) => (
                <PriceStrip key={index} card={card} pixelRatio={pixelRatio} />
            ))}
            {priceAgeS !== null && priceAgeS > OLD_PRICE_S ? (
                // A single card sits right below the countdown, so the line goes beside it.
                <div className="age" style={{ left: (last.left + last.width) / pixelRatio + (cards.length > 1 ? -99 : 110) * unit, top: last.top / pixelRatio - 39 * unit }}>
                    Prices are {Math.floor(priceAgeS / 3600)} hours old
                </div>
            ) : null}
        </div>
    )
}
