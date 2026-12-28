import { renderToStaticMarkup } from "react-dom/server"
import { expect, test } from "vitest"
import type { KioskChip, KioskReadEvent, KioskSellListChip, Note } from "../lib/types"
import { KioskOverlay } from "./KioskOverlay"
import { type KioskLine, type KioskLook, defaultLook } from "./look"

const PLACE = { left: 100, top: 200, width: 240, height: 36 }
const CHIP: KioskChip = { ...PLACE, row: 0, column: 0, platinum: 24.5, ducats: 45, volume: 64, note: null, amber: false }
const ROW: KioskSellListChip = { ...PLACE, platinum: 50, note: null, amber: false, weak: false }
const EVENT: KioskReadEvent = {
    type: "kiosk_read",
    session: 1,
    window: { left: 0, top: 0, width: 2560, height: 1440 },
    scale: 1.33,
    price_age_s: 60,
    age_left: 0,
    age_top: 0,
    chips: [CHIP],
    sell_list: [],
    total: null,
    warning: null,
}
const LINES: KioskLine[] = [
    { field: "platinum", on: true },
    { field: "ducats", on: true },
    { field: "sold", on: true },
]

/**
 * Draw the kiosk's labels.
 *
 * @param changes What is different in the event.
 * @param kiosk What is different in the kiosk's look.
 * @param pixelRatio Physical pixels per CSS pixel.
 * @returns The HTML.
 */
function draw(changes: Partial<KioskReadEvent>, kiosk: Partial<KioskLook> = {}, pixelRatio = 1): string {
    const look = defaultLook()
    return renderToStaticMarkup(<KioskOverlay event={{ ...EVENT, ...changes }} look={{ ...look, kiosk: { ...look.kiosk, lines: LINES, ...kiosk } }} pixelRatio={pixelRatio} />)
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

test("a tile shows its values in the player's order, and the first one is large", () => {
    expect(texts(draw({}))).toEqual(["25", "p", "45", "d", "64 sold"])
    const html = draw({}, { lines: [LINES[1], LINES[0], { field: "sold", on: false }] })
    expect(texts(html)).toEqual(["45", "d", "25", "p"])
    expect(html.match(/value first">([^<]*)/g)).toEqual(['value first">45'])
})

test.each<[Note, Partial<KioskChip>, string[]]>([
    ["unsure", { platinum: null, ducats: null, volume: null }, ["unsure"]],
    ["no_price", { platinum: null, volume: null }, ["45", "d", "no price"]],
    ["asking", {}, ["25", "p", "45", "d", "asking"]],
    ["few_sales", {}, ["25", "p", "45", "d", "few sales"]],
])("the note %s takes the place of the copies sold, also when those are off", (note, chip, expected) => {
    for (const on of [true, false]) {
        expect(texts(draw({ chips: [{ ...CHIP, ...chip, note }] }, { lines: [LINES[0], LINES[1], { field: "sold", on }] }))).toEqual(expected)
    }
})

test("only a part that is worth more in platinum has the marked color", () => {
    const html = draw({ chips: [CHIP, { ...CHIP, column: 1, amber: true }] }, { markColor: "#123456" })
    expect(html.match(/class="chip amber"/g)).toHaveLength(1)
    expect(html).toContain("--mark:#123456")
})

test("the sell list has a price per row, a total and a warning", () => {
    const warning = { ...PLACE, kind: "exact" as const, count: 2, missing: 0 }
    const total = { ...PLACE, state: "sum" as const, platinum: 75, weak: true, missing: 0 }
    const event = {
        chips: [],
        sell_list: [
            { ...ROW, amber: true },
            { ...ROW, platinum: null, note: "unsure" as const },
        ],
        total,
        warning,
    }
    const sentence = "2 parts in the sell list are worth more in platinum"
    expect(texts(draw(event))).toEqual(["50", "p", "unsure", "75", "p", sentence])
    // Without its prices the warning still protects the player.
    expect(texts(draw(event, { sellList: false }))).toEqual([sentence])
    expect(texts(draw({ ...event, total: { ...total, state: "no_price", platinum: null, missing: 1 }, warning: null }))).toContain("1 row without a price")
})

test("labels lie on the game's own pixels", () => {
    expect(draw({}, {}, 2)).toContain("left:50px;top:100px;width:120px;height:18px")
})
