import { type CSSProperties, useEffectEvent, useLayoutEffect, useRef } from "react"
import type { Card, Note } from "../lib/types"
import { type Field, LIGHT_INK, type Line, type Look, arrange, inkOn } from "./look"
import { fitText, stripBoxes } from "./place"
import "./overlay.css"

/** Older prices than this get a line that says so. It is how long a price counts as fresh. */
const OLD_PRICE_S = 8 * 3600
/** From this price on a decimal says nothing, and the number needs the room. */
const WHOLE_FROM = 100
/** How much of the space at a strip's right end the text has to leave free. */
const FREE_END = 0.6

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
    /** How to draw them. */
    look: Look
    /** Physical pixels per unit. */
    scale: number
    /** Age of the oldest price shown in seconds, or null when none is shown. */
    priceAgeS: number | null
    /** Physical pixels per CSS pixel. */
    pixelRatio: number
    /** What `panelEdge` gives for the game's width. */
    rightEdge: number
    /** Called with the text size that fits, in percent. */
    onFit?: (text: number) => void
}

/** One line of small text. */
interface LineText {
    /** What it says. */
    text: string
    /** Whether it is a warning. */
    weak: boolean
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
 * Write one of the lines that the player can choose.
 *
 * @param field Which line.
 * @param card The card.
 * @param short Whether there is little room.
 * @returns The text, or null when there is nothing to say.
 */
function formatField(field: Field, card: Card, short: boolean): string | null {
    switch (field) {
        case "ducats":
            return card.ducats ? `${card.ducats}${short ? "d" : " ducats"}` : null
        case "sold":
            return card.platinum === null ? null : `${card.volume} sold`
        case "ratio":
            return card.ducats && card.platinum ? `${(card.ducats / card.platinum).toFixed(1)} d/p` : null
        case "vaulted":
            return card.vaulted ? "vaulted" : null
    }
}

/**
 * List the small text of one column.
 *
 * @param card The card.
 * @param column The lines of the column.
 * @param short Whether there is little room.
 * @returns The texts. A weak price always has its warning, in place of the copies sold or at the end of that column.
 */
function listTexts(card: Card, column: Line[], short: boolean): LineText[] {
    const warning = card.platinum !== null && card.note ? NOTES[card.note] : null
    const texts: LineText[] = []
    for (const { field, on } of column) {
        const replaced = field === "sold" && warning !== null
        const text = replaced ? warning : formatField(field, card, short)
        if (on && text) {
            texts.push({ text, weak: replaced })
        }
    }
    if (warning && column.some(({ field, on }) => field === "sold" && !on)) {
        texts.push({ text: warning, weak: true })
    }
    return texts
}

/**
 * What one card is worth: the price, or a word when there is none, and the small text.
 *
 * @param props The card and the look.
 */
function Worth({ card, look }: { card: Card; look: Look }) {
    const columns = arrange(look)
        .columns.map((column) => listTexts(card, column, look.layout === "one_line"))
        .filter((texts) => texts.length)
    return (
        <>
            {card.platinum === null ? (
                <span className="word">{card.note && NOTES[card.note]}</span>
            ) : (
                <span className="platinum">
                    {formatPlatinum(card.platinum)}
                    <small>p</small>
                </span>
            )}
            {columns.length ? (
                <span className="columns">
                    {columns.map((texts, index) => (
                        <span key={index} className="lines">
                            {texts.map(({ text, weak }) => (
                                <span key={text} className={weak ? "weak" : undefined}>
                                    {text}
                                </span>
                            ))}
                        </span>
                    ))}
                </span>
            ) : null}
        </>
    )
}

/**
 * Measure how much room a strip's text needs.
 *
 * @param strip The strip, with its text at full size.
 * @returns The strip's width, and the width that would hold everything.
 */
function measure(strip: Element): { room: number; needed: number } {
    const { columnGap, flexDirection, paddingLeft } = getComputedStyle(strip)
    const widths = Array.from(strip.children, (child) => child.getBoundingClientRect().width)
    // With the platinum on top, the widest part decides.
    const text = flexDirection === "column" ? Math.max(...widths) : widths.reduce((sum, width) => sum + width, parseFloat(columnGap) * (widths.length - 1))
    return { room: strip.getBoundingClientRect().width, needed: text + parseFloat(paddingLeft) * (1 + FREE_END) }
}

/**
 * Draw the prices over the cards. It knows nothing about windows or events, so the editor's preview uses it too.
 *
 * @param props The cards, the look and how big to draw them.
 */
export function RewardOverlay({ cards, look, scale, priceAgeS, pixelRatio, rightEdge, onFit }: Props) {
    const root = useRef<HTMLDivElement>(null)
    const reportFit = useEffectEvent((text: number) => onFit?.(text))
    const first = cards[0]
    const last = cards[cards.length - 1]
    const unit = scale / pixelRatio
    const middle = (first.left + last.left + last.width) / 2 / pixelRatio
    const top = first.top / pixelRatio
    const boxes = stripBoxes(look, cards.length, rightEdge)
    const { align, platinum } = arrange(look)

    // Runs before the first paint, so the player never sees text that is too big. The place and the side are left out on purpose: they cannot change
    // what fits, and measuring again on every move would slow down a drag.
    useLayoutEffect(() => {
        const style = root.current!.style
        style.setProperty("--text", `${(unit * look.size) / 100}px`)
        const text = fitText(look.size, Array.from(root.current!.querySelectorAll(".strip"), measure))
        style.setProperty("--text", `${(unit * text) / 100}px`)
        reportFit(text)
    }, [cards, look.layout, look.lines, look.split, look.platinum, look.size, look.bestColor, look.cardColor, unit])

    return (
        <div ref={root} className="overlay" style={{ "--unit": `${unit}px` } as CSSProperties}>
            {cards.map((card, index) => {
                const box = boxes[index]
                const color = card.best ? look.bestColor : look.cardColor
                const ink = inkOn(color)
                const style = {
                    "--ink": ink,
                    left: middle + box.left * unit,
                    top: top + box.top * unit,
                    width: box.width * unit,
                    height: box.height * unit,
                    // The best card is always solid, so that it stands out on any background.
                    background: card.best ? color : `color-mix(in srgb, ${color} ${look.opacity}%, transparent)`,
                } as CSSProperties
                const className = ["strip", look.layout, `text_${align}`, `platinum_${platinum}`, card.best ? "best" : "", ink === LIGHT_INK ? "" : "bright"].join(" ")
                return (
                    <div key={index} className={className} style={style}>
                        {look.layout === "panel" ? (
                            <>
                                <span className="name">{card.name ?? `Reward ${index + 1}`}</span>
                                <span className="worth">
                                    <Worth card={card} look={look} />
                                </span>
                            </>
                        ) : (
                            <Worth card={card} look={look} />
                        )}
                    </div>
                )
            })}
            {priceAgeS !== null && priceAgeS > OLD_PRICE_S ? (
                // A single card sits right below the countdown, so the line goes beside it.
                <div className="age" style={{ left: (last.left + last.width) / pixelRatio + (cards.length > 1 ? -99 : 110) * unit, top: last.top / pixelRatio - 39 * unit }}>
                    Prices are {Math.floor(priceAgeS / 3600)} hours old
                </div>
            ) : null}
        </div>
    )
}
