import { renderToStaticMarkup } from "react-dom/server"
import { expect, test } from "vitest"
import type { Card, Note } from "../lib/types"
import { RewardOverlay } from "./RewardOverlay"

const HOUR = 3600
const CARD: Card = { left: 100, top: 200, width: 240, height: 240, name: "Lex Prime Barrel", platinum: 12.34, ducats: 45, volume: 64, note: null, best: false }

/**
 * Draw cards.
 *
 * @param cards The cards.
 * @param scale Physical pixels per unit.
 * @param priceAgeS Age of the oldest price in seconds.
 * @returns The HTML.
 */
function draw(cards: Card[], scale = 1, priceAgeS = HOUR): string {
    return renderToStaticMarkup(<RewardOverlay cards={cards} scale={scale} priceAgeS={priceAgeS} pixelRatio={1} />)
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
    ["asking", {}, ["12.3", "p", "45 ducats", "asking"]],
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
