import type { CSSProperties } from "react"
import { KIOSK_NOTES, formatKioskWarning, formatNoTotal, formatOldPrices, formatPlatinum } from "../lib/format"
import type { KioskChip, KioskReadEvent } from "../lib/types"
import { KIOSK_LARGEST, type KioskField, LIGHT_INK, type Look, inkOn } from "./look"
import "./overlay.css"
import "./kiosk.css"

/** A label's rectangle in physical pixels. */
interface Place {
    /** Left edge from the game window's top left corner. */
    left: number
    /** Top edge, measured the same way. */
    top: number
    /** Width. */
    width: number
    /** Height. */
    height: number
}

/** Props for KioskOverlay. */
interface Props {
    /** What to draw and where. */
    event: KioskReadEvent
    /** The reward overlay's saved look. The labels take their size, opacity and color from it. */
    look: Look
    /** Physical pixels per CSS pixel. */
    pixelRatio: number
}

/**
 * The price labels on the Ducat Kiosk. It draws what the sidecar decided and knows nothing about windows.
 *
 * @param props See `Props`.
 * @returns The labels, placed over the game.
 */
export function KioskOverlay({ event, look, pixelRatio }: Props) {
    const unit = event.scale / pixelRatio
    const ink = inkOn(look.cardColor)
    const style = {
        "--unit": `${unit}px`,
        "--text": `${(unit * Math.min(look.size, KIOSK_LARGEST)) / 100}px`,
        "--ink": ink,
        "--card": `color-mix(in srgb, ${look.cardColor} ${look.opacity}%, transparent)`,
        "--mark": look.kiosk.markColor,
        "--mark-ink": inkOn(look.kiosk.markColor),
    } as CSSProperties
    /**
     * Turn a label's place into CSS pixels.
     *
     * @param label The label.
     * @returns Its style.
     */
    const placeOf = (label: Place): CSSProperties => ({
        left: label.left / pixelRatio,
        top: label.top / pixelRatio,
        width: label.width / pixelRatio,
        height: label.height / pixelRatio,
    })
    /**
     * Draw a large number of platinum.
     *
     * @param platinum The number.
     * @returns The number with its small `p`.
     */
    const drawPlatinum = (platinum: number) => (
        <span className="value first">
            {formatPlatinum(platinum)}
            <small>p</small>
        </span>
    )
    /**
     * Draw what stands under a tile. A warning takes the place of the count, always shows and never is the large value.
     *
     * @param chip The label.
     * @returns Its values in the player's order.
     */
    const drawValues = (chip: KioskChip) => {
        const values: Record<KioskField, [string, string] | null> = {
            platinum: chip.platinum === null ? null : [formatPlatinum(chip.platinum), "p"],
            ducats: chip.ducats === null ? null : [String(chip.ducats), "d"],
            sold: chip.note || chip.volume === null ? null : [String(chip.volume), "sold"],
        }
        const first = look.kiosk.lines.find(({ field, on }) => on && values[field])?.field
        return look.kiosk.lines.map(({ field, on }) => {
            if (field === "sold" && chip.note) {
                return (
                    <span key={field} className="word weak">
                        {KIOSK_NOTES[chip.note]}
                    </span>
                )
            }
            const value = on ? values[field] : null
            if (!value) {
                return null
            }
            return field === "sold" && field !== first ? (
                <span key={field} className="word">
                    {value.join(" ")}
                </span>
            ) : (
                <span key={field} className={field === first ? "value first" : "value"}>
                    {value[0]}
                    <small>{value[1]}</small>
                </span>
            )
        })
    }
    const { total, warning } = event
    const oldPrices = formatOldPrices(event.price_age_s)
    return (
        <div className={`overlay kiosk ${ink === LIGHT_INK ? "" : "bright"}`} style={style}>
            {oldPrices ? (
                <div className="age" style={{ left: event.age_left / pixelRatio, top: event.age_top / pixelRatio }}>
                    {oldPrices}
                </div>
            ) : null}
            {event.chips.map((chip) => (
                <div key={`${chip.row} ${chip.column}`} className={`chip ${chip.amber ? "amber" : ""}`} style={placeOf(chip)}>
                    {drawValues(chip)}
                </div>
            ))}
            {(look.kiosk.sellList ? event.sell_list : []).map((chip, row) => (
                <div key={`sell list ${row}`} className={`chip ${chip.amber ? "amber" : ""} ${chip.weak ? "dashed" : ""}`} style={placeOf(chip)}>
                    {chip.platinum !== null ? drawPlatinum(chip.platinum) : <span className="word weak">{chip.note ? KIOSK_NOTES[chip.note] : ""}</span>}
                </div>
            ))}
            {total && look.kiosk.sellList ? (
                <div className={`chip total ${total.state === "sum" && total.weak ? "dashed" : ""}`} style={placeOf(total)}>
                    {total.platinum !== null ? drawPlatinum(total.platinum) : <span className="word weak">{formatNoTotal(total)}</span>}
                </div>
            ) : null}
            {warning ? (
                <div className={`chip warning ${warning.count > 0 ? "amber" : ""}`} style={placeOf(warning)}>
                    {formatKioskWarning(warning)}
                </div>
            ) : null}
        </div>
    )
}
