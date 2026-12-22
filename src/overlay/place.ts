// Where things are, in units: a pixel at 1920x1080 and 100% HUD. The overlay and the editor both use this, so they cannot disagree.
//
// Boxes are measured from the middle of the row of cards and from the cards' top edge. This file is pure math.

import { type LayoutName, type Look, type Place, arrange, limitPlace } from "./look"

// `api/layout/fit.py` has the same four numbers, so change both together.
/** Distance between the centers of two neighboring cards. */
export const CARD_PITCH = 242
/** Width of a card's art. */
export const CARD_WIDTH = 240
/** Height of a card's art. */
export const CARD_HEIGHT = 238
/** How far the cards' top edge sits above the window's middle. */
export const CARD_TOP = 316.5

/** How far the whole card reaches down, with the line under its name. */
export const CARD_FRAME = 264
/** Height of the small text in each layout. `overlay.css` has the same numbers, so change both together. */
export const SMALL_TEXT: Record<LayoutName, number> = { stacked: 16, one_line: 15, panel: 14 }

/** The game's countdown above the cards. */
export const TIMER: UnitBox = { left: -144, top: -95, width: 288, height: 68 }

/** Prices that are dragged this close to a good place jump to it. */
const SNAP = 7
/** Where the prices start by default, right below the game's own labels. */
export const BELOW_LABELS = 35
/** Touching by less than this covers nothing that matters. */
const TOUCH = 3
/** The game's mark on the picked card, in the editor's warning. */
const PICK_CORNER = "the corner that marks your pick"
/** Space that the panel leaves at the right edge of the game. */
const PANEL_MARGIN = 10

/** A rectangle in units. */
export interface UnitBox {
    /** Left edge, from the middle of the row of cards. */
    left: number
    /** Top edge, from the cards' top edge. */
    top: number
    /** Width. */
    width: number
    /** Height. */
    height: number
}

/** A part of the game's screen that the prices can hide. */
export interface GamePart {
    /** What the player would call it. */
    name: string
    /** Where it is. */
    box: UnitBox
}

/** How much space the text of one strip has and wants. */
interface Fit {
    /** Width of the strip. */
    room: number
    /** Width that the text needs at full size, in the same measure. */
    needed: number
}

/**
 * Get where a card starts.
 *
 * @param index The card's place from the left, starting at 0.
 * @param count How many cards there are.
 * @returns Its left edge, from the middle of the row.
 */
export function cardLeft(index: number, count: number): number {
    return (index - (count - 1) / 2) * CARD_PITCH - CARD_WIDTH / 2
}

/**
 * Get how far to the right the panel may reach.
 *
 * @param width The game's width in units.
 * @returns The limit, from the middle of the row.
 */
export function panelEdge(width: number): number {
    return width / 2 - PANEL_MARGIN
}

/**
 * Work out where the prices go.
 *
 * @param look The look.
 * @param count How many rewards there are.
 * @param rightEdge What `panelEdge` gives. The panel moves left when it would pass it.
 * @returns One box per reward, left to right, or top to bottom in the panel.
 */
export function stripBoxes(look: Look, count: number, rightEdge: number): UnitBox[] {
    const { right, down } = look.places[look.layout]
    const size = look.size / 100
    const { columns, platinum } = arrange(look)
    // A warning takes the place of the copies sold. It needs a line of its own when that one is off.
    const rows = Math.max(...columns.map((lines) => lines.filter((line) => line.on || line.field === "sold").length))
    const indexes = Array.from({ length: count }, (_, index) => index)
    if (look.layout === "panel") {
        const width = 430 * size
        const height = Math.max(44, 10 + 16 * rows) * size
        return indexes.map((index) => ({ left: Math.min(right, rightEdge - width), top: down + index * (height + 3 * size), width, height }))
    }
    const oneLine = look.layout === "one_line"
    // Two columns need the whole card.
    const full = oneLine || columns.every((lines) => lines.some(({ on }) => on))
    const width = full ? CARD_WIDTH : Math.min(CARD_WIDTH, 206 * size)
    const stack = platinum === "above" ? 52 + 19 * rows : Math.max(54, 16 + 19 * rows)
    const height = (oneLine ? 30 : stack) * size
    return indexes.map((index) => ({ left: cardLeft(index, count) + right, top: down, width, height }))
}

/**
 * Shrink the text until the fullest strip can hold it. All strips get the same size, because four sizes in a row look broken.
 *
 * @param size The size that the player chose, in percent.
 * @param strips The room in every strip, and what its text needs at that size.
 * @returns The text size to use, in whole percent.
 */
export function fitText(size: number, strips: Fit[]): number {
    const tightest = Math.min(1, ...strips.map(({ room, needed }) => room / needed))
    return tightest < 1 ? Math.floor(size * tightest) : size
}

/**
 * Put dragged prices on the nearest good place: the card's edges or middle, and the space below the game's labels or below the card.
 *
 * @param look The look. The panel does not snap.
 * @param place Where the player dragged the prices.
 * @param count How many rewards there are.
 * @returns The place to use, and a line for each direction that snapped.
 */
export function snap(look: Look, place: Place, count: number): { place: Place; guides: UnitBox[] } {
    const { right, down } = limitPlace(look.layout, place)
    if (look.layout === "panel") {
        return { place: { right, down }, guides: [] }
    }
    const [{ width, height }] = stripBoxes(look, 1, 0)
    const near = (value: number, places: number[]) => places.find((each) => Math.abs(value - each) < SNAP)
    const across = near(right, [0, (CARD_WIDTH - width) / 2, CARD_WIDTH - width])
    const along = near(down, [0, BELOW_LABELS, CARD_FRAME - height, CARD_FRAME + 2])
    const left = cardLeft(0, count)
    const guides: UnitBox[] = []
    if (across !== undefined) {
        // The line marks the edge or the middle of the card that the prices now share.
        const share = width === CARD_WIDTH ? 0 : across / (CARD_WIDTH - width)
        guides.push({ left: left + share * (CARD_WIDTH - 2), top: 0, width: 2, height: CARD_FRAME })
    }
    if (along !== undefined) {
        guides.push({ left, top: along, width: count * CARD_PITCH - (CARD_PITCH - CARD_WIDTH), height: 2 })
    }
    return { place: limitPlace(look.layout, { right: across ?? right, down: along ?? down }), guides }
}

/**
 * Get where the game's tooltip opens. The second card has the one that hides the most.
 *
 * @param count How many rewards there are.
 * @returns Its box.
 */
export function tooltipBox(count: number): UnitBox {
    return { left: cardLeft(Math.min(1, count - 1), count) - 90, top: 267, width: 418, height: 196 }
}

/**
 * List the parts of the game's screen that the player needs to see.
 *
 * @param count How many rewards there are.
 * @param tooltip Whether the game's tooltip is open.
 * @returns The parts.
 */
function gameParts(count: number, tooltip: boolean): GamePart[] {
    const parts: GamePart[] = [{ name: "the timer", box: TIMER }]
    for (let index = 0; index < count; index += 1) {
        const left = cardLeft(index, count)
        parts.push(
            { name: "the Crafted and Owned labels", box: { left, top: 0, width: 96, height: 32 } },
            { name: "the reward's name", box: { left: left + 6, top: 186, width: 228, height: 56 } },
            { name: PICK_CORNER, box: { left: left + 210, top: 0, width: 30, height: 30 } },
            { name: "the player names", box: { left, top: 277, width: CARD_WIDTH, height: 112 } },
        )
    }
    if (tooltip) {
        parts.push({ name: "the game's tooltip", box: tooltipBox(count) })
    }
    return parts
}

/**
 * Find what the prices would hide.
 *
 * @param look The look.
 * @param count How many rewards there are.
 * @param rightEdge What `panelEdge` gives.
 * @param tooltip Whether the game's tooltip is open.
 * @returns The hidden pieces, each with the name of its part. One part can have several pieces.
 */
export function findCovered(look: Look, count: number, rightEdge: number, tooltip: boolean): GamePart[] {
    const pieces: GamePart[] = []
    for (const { name, box } of gameParts(count, tooltip)) {
        for (const strip of stripBoxes(look, count, rightEdge)) {
            const left = Math.max(box.left, strip.left)
            const top = Math.max(box.top, strip.top)
            const width = Math.min(box.left + box.width, strip.left + strip.width) - left
            const height = Math.min(box.top + box.height, strip.top + strip.height) - top
            if (width > TOUCH && height > TOUCH) {
                pieces.push({ name, box: { left, top, width, height } })
            }
        }
    }
    return pieces
}

/**
 * Check whether the prices hide the game's mark on the picked card.
 *
 * @param look The look.
 * @param count How many rewards there are.
 * @param rightEdge What `panelEdge` gives.
 * @returns Whether they lie over any card's corner.
 */
export function coversPick(look: Look, count: number, rightEdge: number): boolean {
    return findCovered(look, count, rightEdge, false).some(({ name }) => name === PICK_CORNER)
}
