import { renderToStaticMarkup } from "react-dom/server"
import { expect, test } from "vitest"
import type { Card, Note } from "../lib/types"
import { type Field, type LayoutName, type Line, type Look, defaultLook } from "./look"
import { RewardOverlay } from "./RewardOverlay"

const HOUR = 3600
const CARD: Card = { left: 100, top: 200, width: 240, height: 240, name: "Lex Prime Barrel", platinum: 12.34, ducats: 45, volume: 64, note: null, vaulted: false, best: false }

/**
 * Draw cards.
 *
 * @param cards The cards.
 * @param scale Physical pixels per unit.
 * @param priceAgeS Age of the oldest price in seconds.
 * @param changes The parts of the look that are different.
 * @returns The HTML.
 */
function draw(cards: Card[], scale = 1, priceAgeS = HOUR, changes: Partial<Look> = {}): string {
    return renderToStaticMarkup(<RewardOverlay cards={cards} look={{ ...defaultLook(), ...changes }} scale={scale} priceAgeS={priceAgeS} pixelRatio={1} rightEdge={950} />)
}

/**
 * Take the text out of some HTML.
 *
 * @param html The HTML.
 * @returns Every piece of text, in order.
 */
function texts(html: string): string[] {
    return html.split(/<[^>]*>/).filter(Boolean)
}

test.each([1, 2, 3, 4])("%i cards give as many strips", (count) => {
    const strip = ["12.3", "p", "45 ducats", "64 sold"]
    expect(texts(draw(Array<Card>(count).fill(CARD)))).toEqual(Array(count).fill(strip).flat())
})

test.each<[Note, Partial<Card>, string[]]>([
    ["unsure", { name: null, platinum: null, ducats: null, volume: null }, ["unsure"]],
    ["not_tradable", { platinum: null, ducats: 0, volume: null }, ["not tradable"]],
    ["no_price", { platinum: null, volume: null }, ["no price", "45 ducats"]],
    ["asking", {}, ["12.3", "p", "45 ducats", "asking price"]],
    ["few_sales", {}, ["12.3", "p", "45 ducats", "few sales"]],
])("the note %s is spelled out", (note, card, lines) => {
    expect(texts(draw([{ ...CARD, ...card, note }]))).toEqual(lines)
})

test("a smaller HUD shrinks the text and drops none of it", () => {
    for (const scale of [0.33, 0.5, 1, 2]) {
        expect(texts(draw([CARD], scale))).toEqual(texts(draw([CARD])))
        expect(draw([CARD], scale)).toContain(`--unit:${scale}px`)
    }
})

test("only prices older than 8 hours say how old they are", () => {
    expect(draw([CARD], 1, 8 * HOUR)).not.toContain("hours old")
    expect(texts(draw([CARD], 1, 9.5 * HOUR)).join("")).toContain("Prices are 9 hours old")
})

/**
 * List lines that are all on, in some order.
 *
 * @param fields The order.
 * @returns The lines.
 */
function linesOf(...fields: Field[]): Line[] {
    return fields.map((field) => ({ field, on: true }))
}

test.each<[LayoutName, string[]]>([
    ["stacked", ["12.3", "p", "vaulted", "3.6 d/p", "64 sold", "45 ducats"]],
    ["one_line", ["12.3", "p", "vaulted", "3.6 d/p", "64 sold", "45d"]],
    ["panel", ["Lex Prime Barrel", "12.3", "p", "vaulted", "3.6 d/p", "64 sold", "45 ducats"]],
])("the layout %s keeps the player's order", (layout, expected) => {
    expect(texts(draw([{ ...CARD, vaulted: true }], 1, HOUR, { layout, lines: linesOf("vaulted", "ratio", "sold", "ducats") }))).toEqual(expected)
})

test("a warning shows even when the copies sold are off", () => {
    const lines = defaultLook().lines.map((line) => ({ ...line, on: false }))
    expect(texts(draw([CARD], 1, HOUR, { lines }))).toEqual(["12.3", "p"])
    expect(texts(draw([{ ...CARD, note: "few_sales" }], 1, HOUR, { lines }))).toEqual(["12.3", "p", "few sales"])
})

test("only the best card is solid and has its own color", () => {
    const html = draw([CARD, { ...CARD, best: true }], 1, HOUR, { opacity: 50 })
    expect(html.match(/color-mix/g)).toHaveLength(1)
    expect(html).toMatch(/best bright[^>]*background:#45c4f5/)
})
