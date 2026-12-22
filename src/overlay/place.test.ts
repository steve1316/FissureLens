import { expect, test } from "vitest"
import { type LayoutName, type Look, defaultLook } from "./look"
import { BELOW_LABELS, CARD_FRAME, CARD_WIDTH, cardLeft, coversPick, findCovered, fitText, panelEdge, snap, stripBoxes } from "./place"

/** The right edge for a game that is as wide as most. */
const EDGE = panelEdge(1920)

/**
 * Get the first look with some parts changed.
 *
 * @param changes The parts.
 * @returns The look.
 */
function lookWith(changes: Partial<Look>): Look {
    return { ...defaultLook(), ...changes }
}

test.each([1, 2, 3, 4])("the row of %i cards has its middle in the middle", (count) => {
    expect(cardLeft(0, count)).toBe(-(cardLeft(count - 1, count) + CARD_WIDTH))
    expect(stripBoxes(defaultLook(), count, EDGE)).toHaveLength(count)
})

test("the first look hides nothing that the player needs", () => {
    for (const layout of ["stacked", "one_line", "panel"] as LayoutName[]) {
        expect(findCovered(lookWith({ layout }), 4, EDGE, false)).toEqual([])
    }
    const high = lookWith({ places: { ...defaultLook().places, stacked: { right: 0, down: 0 } } })
    expect(new Set(findCovered(high, 4, EDGE, false).map(({ name }) => name))).toEqual(new Set(["the Crafted and Owned labels"]))
})

test("only prices over a card's right corner cover the pick", () => {
    expect(coversPick(defaultLook(), 4, EDGE)).toBe(false)
    const high = lookWith({ layout: "one_line", places: { ...defaultLook().places, one_line: { right: 0, down: 0 } } })
    expect(coversPick(high, 4, EDGE)).toBe(true)
})

test("a strip is never wider than its card and grows with its lines", () => {
    const lines = defaultLook().lines.map((line) => ({ ...line, on: true }))
    const [few] = stripBoxes(lookWith({ size: 130 }), 1, EDGE)
    const [many] = stripBoxes(lookWith({ size: 130, lines }), 1, EDGE)
    expect(few.width).toBe(CARD_WIDTH)
    expect(many.height).toBeGreaterThan(few.height)
})

test("the panel stays inside a narrow game", () => {
    const edge = panelEdge(1440)
    for (const { left, width } of stripBoxes(lookWith({ layout: "panel" }), 4, edge)) {
        expect(left + width).toBe(edge)
    }
})

test("dragged prices jump to a good place nearby, and only then", () => {
    const { place, guides } = snap(defaultLook(), { right: 5, down: BELOW_LABELS + 5 }, 4)
    expect(place).toEqual({ right: 0, down: BELOW_LABELS })
    expect(guides).toHaveLength(2)
    expect(snap(defaultLook(), { right: 60, down: 80 }, 4)).toEqual({ place: { right: 60, down: 80 }, guides: [] })
    expect(snap(defaultLook(), { right: 60, down: CARD_FRAME }, 4).place.down).toBe(CARD_FRAME + 2)
})

test("the fullest strip sets the text size for all", () => {
    const roomy = { room: 200, needed: 100 }
    expect(fitText(110, [roomy, roomy])).toBe(110)
    expect(fitText(110, [roomy, { room: 200, needed: 250 }])).toBe(88)
})
