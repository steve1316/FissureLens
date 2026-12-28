// What a look is: its parts, their limits, how it starts and how it is checked.
//
// Looks come from the disk. Nothing reaches the page before `parseLook` has built a fresh copy from checked values only.

/** How the prices are laid out: a strip per card with stacked text or one line, or one panel for all rewards. */
export type LayoutName = "stacked" | "one_line" | "panel"

/** A line that the player can turn on and move. Platinum is not one, because it always shows. */
export type Field = "ducats" | "sold" | "ratio" | "vaulted"

/** Which side of its strip the text stands on. */
export type Align = "left" | "center" | "right"

/** Where the platinum stands, seen from the lines. */
export type PlatinumSide = "left" | "right" | "above"

/** What makes a reward the best one. */
export type BestRule = "platinum" | "ducats"

/** Where the prices sit, in units. */
export interface Place {
    /** Distance to the right, from the middle of the row of cards for the panel and from each card's left edge otherwise. */
    right: number
    /** Distance down from the cards' top edge. */
    down: number
}

/** One line and whether it shows. */
export interface Line {
    /** Which line. */
    field: Field
    /** Whether it shows. */
    on: boolean
}

/** A value on a label under a tile of the Ducat Kiosk. */
export type KioskField = "platinum" | "ducats" | "sold"

/** One value and whether it shows. */
export interface KioskLine {
    /** Which value. */
    field: KioskField
    /** Whether it shows. Platinum always does. */
    on: boolean
}

/** What is different at the Ducat Kiosk. Size, opacity and the labels' color are the same as for the rewards. */
export interface KioskLook {
    /** Every value once, in the order they show. The first one is large and bold. */
    lines: KioskLine[]
    /** Whether the sell list has prices and a platinum total. Its warning always shows. */
    sellList: boolean
    /** Background of the parts that are worth more in platinum. */
    markColor: string
}

/** Everything about how the prices look. */
export interface Look {
    /** The chosen layout. */
    layout: LayoutName
    /** The place in each layout, so that trying another one loses nothing. */
    places: Record<LayoutName, Place>
    /** Every line once, in the order they show. */
    lines: Line[]
    /** How many of the lines stand in the first column. The others stand in the second one. */
    split: number
    /** Which side the text stands on. */
    align: Align
    /** Where the platinum stands. */
    platinum: PlatinumSide
    /** Size in percent. */
    size: number
    /** How solid the normal cards are, in percent. */
    opacity: number
    /** Background of the best card, such as `#45c4f5`. */
    bestColor: string
    /** Background of the other cards. */
    cardColor: string
    /** What is different at the Ducat Kiosk. */
    kiosk: KioskLook
}

/** How the text stands in the chosen layout. */
export interface Arrangement {
    /** The lines of each column. */
    columns: Line[][]
    /** Which side the text stands on. */
    align: Align
    /** Where the platinum stands. */
    platinum: PlatinumSide
}

/** The smallest and largest value of a number. */
interface Range {
    /** The smallest. */
    min: number
    /** The largest. */
    max: number
}

/** The layouts and their names. */
export const LAYOUTS: [LayoutName, string][] = [
    ["stacked", "Stacked"],
    ["one_line", "One line"],
    ["panel", "One panel"],
]
/** How far the prices may go to the side in each layout. */
const RIGHT: Record<LayoutName, Range> = { stacked: { min: -200, max: 200 }, one_line: { min: -200, max: 200 }, panel: { min: -924, max: 546 } }
/** How far the prices may go up and down. */
const DOWN: Range = { min: -100, max: 390 }
/** Limits for `size`. Above this the strips would be as wide as the cards. */
export const SIZE: Range = { min: 80, max: 130 }
/** The biggest size at the Ducat Kiosk. More does not fit under a tile. */
export const KIOSK_LARGEST = 120
/** Limits for `opacity`. */
export const OPACITY: Range = { min: 30, max: 100 }
/** Every side the text can stand on. */
const ALIGNS: Align[] = ["left", "center", "right"]
/** Every place for the platinum. */
const PLATINUM_SIDES: PlatinumSide[] = ["left", "right", "above"]
/** Goes up when saved looks need to be changed. */
const VERSION = 1
/** A background that is brighter than this gets dark text. */
const BRIGHT_FROM = 0.2

/** Text color on dark backgrounds. */
export const LIGHT_INK = "#f2f6fa"
/** Text color on bright backgrounds. */
const DARK_INK = "#04202d"

/**
 * Get the look that the app starts with.
 *
 * @returns A fresh copy.
 */
export function defaultLook(): Look {
    return {
        layout: "stacked",
        places: { stacked: { right: 1, down: 35 }, one_line: { right: 1, down: 35 }, panel: { right: 496, down: 0 } },
        lines: [
            { field: "ducats", on: true },
            { field: "sold", on: true },
            { field: "ratio", on: false },
            { field: "vaulted", on: false },
        ],
        split: 4,
        align: "left",
        platinum: "left",
        size: 100,
        opacity: 75,
        bestColor: "#45c4f5",
        cardColor: "#080d15",
        kiosk: {
            lines: [
                { field: "platinum", on: true },
                { field: "ducats", on: true },
                { field: "sold", on: true },
            ],
            sellList: true,
            markColor: "#f0b232",
        },
    }
}

/**
 * Tell whether a value is an object with fields.
 *
 * @param value Anything.
 * @returns Whether its fields can be read.
 */
function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === "object" && value !== null && !Array.isArray(value)
}

/**
 * Make a number whole and move it inside its limits.
 *
 * @param value The number.
 * @param range The limits.
 * @returns The number to use.
 */
function clamp(value: number, range: Range): number {
    return Math.min(range.max, Math.max(range.min, Math.round(value)))
}

/**
 * Check a number from outside.
 *
 * @param value Anything.
 * @param range The limits.
 * @returns A whole number inside the limits, or null when it is no number.
 */
function parseNumber(value: unknown, range: Range): number | null {
    return typeof value === "number" && Number.isFinite(value) ? clamp(value, range) : null
}

/**
 * Check a color from outside.
 *
 * @param value Anything.
 * @returns A color such as `#45c4f5`, or null.
 */
function parseColor(value: unknown): string | null {
    return typeof value === "string" && /^#[0-9a-f]{6}$/.test(value) ? value : null
}

/**
 * Check the lines from outside.
 *
 * @param value Anything.
 * @param expected Every line that there has to be.
 * @returns Every line exactly once, or null.
 */
function parseLines<Name extends string>(value: unknown, expected: { field: Name; on: boolean }[]): { field: Name; on: boolean }[] | null {
    if (!Array.isArray(value) || value.length !== expected.length) {
        return null
    }
    const lines: { field: Name; on: boolean }[] = []
    for (const line of value) {
        const field = isRecord(line) ? expected.find((each) => each.field === line.field)?.field : undefined
        if (!field || typeof line.on !== "boolean" || lines.some((each) => each.field === field)) {
            return null
        }
        lines.push({ field, on: line.on })
    }
    return lines
}

/**
 * Move a place inside the limits of its layout.
 *
 * @param layout The layout.
 * @param place The place.
 * @returns The nearest allowed place, in whole units.
 */
export function limitPlace(layout: LayoutName, place: Place): Place {
    return { right: clamp(place.right, RIGHT[layout]), down: clamp(place.down, DOWN) }
}

/**
 * Check the Ducat Kiosk's part of a look from outside. Looks that were saved before it existed have none, and a damaged one must not cost the rest.
 *
 * @param value Anything.
 * @returns The checked part. Whatever is missing or wrong is as the app starts with it.
 */
function parseKiosk(value: unknown): KioskLook {
    const usual = defaultLook().kiosk
    if (!isRecord(value)) {
        return usual
    }
    const lines = parseLines(value.lines, usual.lines)?.map((line) => (line.field === "platinum" ? { ...line, on: true } : line))
    return {
        lines: lines ?? usual.lines,
        sellList: typeof value.sellList === "boolean" ? value.sellList : usual.sellList,
        markColor: parseColor(value.markColor) ?? usual.markColor,
    }
}

/**
 * Check a look from outside.
 *
 * @param value Anything.
 * @returns A new look made of checked values only, or null when a part is missing or wrong.
 */
function parseLook(value: unknown): Look | null {
    if (!isRecord(value) || !isRecord(value.places)) {
        return null
    }
    const places: Partial<Record<LayoutName, Place>> = {}
    for (const layout of Object.keys(RIGHT) as LayoutName[]) {
        const place = value.places[layout]
        const right = isRecord(place) ? parseNumber(place.right, RIGHT[layout]) : null
        const down = isRecord(place) ? parseNumber(place.down, DOWN) : null
        if (right === null || down === null) {
            return null
        }
        places[layout] = { right, down }
    }
    const layout = (Object.keys(RIGHT) as LayoutName[]).find((name) => name === value.layout)
    const lines = parseLines(value.lines, defaultLook().lines)
    const split = parseNumber(value.split, { min: 0, max: defaultLook().lines.length })
    const align = ALIGNS.find((name) => name === value.align)
    const platinum = PLATINUM_SIDES.find((name) => name === value.platinum)
    const size = parseNumber(value.size, SIZE)
    const opacity = parseNumber(value.opacity, OPACITY)
    const bestColor = parseColor(value.bestColor)
    const cardColor = parseColor(value.cardColor)
    if (!layout || !lines || split === null || !align || !platinum || size === null || opacity === null || !bestColor || !cardColor) {
        return null
    }
    return { layout, places: places as Record<LayoutName, Place>, lines, split, align, platinum, size, opacity, bestColor, cardColor, kiosk: parseKiosk(value.kiosk) }
}

/**
 * Make the document that the sidecar saves for us.
 *
 * @param look The look.
 * @returns Something that `openDocument` understands.
 */
export function makeDocument(look: Look): object {
    return { version: VERSION, look }
}

/**
 * Read the saved document.
 *
 * @param value Anything.
 * @returns The look, or null when it is missing, damaged or from another version.
 */
export function openDocument(value: unknown): Look | null {
    return isRecord(value) && value.version === VERSION ? parseLook(value.look) : null
}

/**
 * Work out how the text stands. Not every layout has room for every choice. The look keeps them all, so that going back loses nothing.
 *
 * @param look The look.
 * @returns What the layout uses.
 */
export function arrange({ layout, lines, split, align, platinum }: Look): Arrangement {
    if (layout === "one_line") {
        return { columns: [lines], align, platinum: platinum === "above" ? "left" : platinum }
    }
    const columns = [lines.slice(0, split), lines.slice(split)]
    return layout === "panel" ? { columns, align: "left", platinum: "left" } : { columns, align, platinum }
}

/**
 * Choose the text color for a background.
 *
 * @param color The background, such as `#45c4f5`.
 * @returns A dark color on bright backgrounds, otherwise a light one.
 */
export function inkOn(color: string): string {
    const [red, green, blue] = [1, 3, 5].map((at) => {
        const part = parseInt(color.slice(at, at + 2), 16) / 255
        return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4
    })
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue > BRIGHT_FROM ? DARK_INK : LIGHT_INK
}
