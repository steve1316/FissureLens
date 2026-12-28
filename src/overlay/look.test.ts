import { expect, test } from "vitest"
import { LIGHT_INK, arrange, defaultLook, inkOn, makeDocument, openDocument } from "./look"

/**
 * Save the first look with some parts changed, then read it again.
 *
 * @param changes The parts.
 * @returns What comes back.
 */
function reopen(changes: object) {
    return openDocument(JSON.parse(JSON.stringify(makeDocument({ ...defaultLook(), ...changes }))))
}

test("a saved look comes back the same", () => {
    expect(reopen({})).toEqual(defaultLook())
    expect(reopen({ layout: "panel", align: "right", platinum: "above", split: 2, bestColor: "#ffc861" })).toMatchObject({ layout: "panel", align: "right", platinum: "above", split: 2 })
})

test("numbers outside their limits move inside", () => {
    const places = { stacked: { right: 9999, down: -9999 }, one_line: { right: 0.4, down: 0 }, panel: { right: -9999, down: 9999 } }
    expect(reopen({ size: 500, opacity: 0, split: 9, places })).toMatchObject({
        size: 130,
        opacity: 30,
        split: 4,
        places: { stacked: { right: 200, down: -100 }, one_line: { right: 0, down: 0 }, panel: { right: -924, down: 390 } },
    })
})

test.each([
    ["an unknown layout", { layout: "toString" }],
    ["a missing place", { places: { stacked: { right: 0, down: 0 } } }],
    ["a line twice", { lines: Array(4).fill({ field: "sold", on: true }) }],
    ["a line too few", { lines: [{ field: "sold", on: true }] }],
    ["a number that is none", { size: "100" }],
    ["a color with more in it", { bestColor: "#45c4f5;background:url(x)" }],
])("%s is refused", (_, changes) => {
    expect(reopen(changes)).toBeNull()
})

test("a document from another version is refused", () => {
    expect(openDocument({ ...makeDocument(defaultLook()), version: 2 })).toBeNull()
    expect(openDocument(null)).toBeNull()
})

test("a layout only uses what it has room for", () => {
    const look = { ...defaultLook(), split: 2, align: "right", platinum: "above" } as const
    expect(arrange(look)).toMatchObject({ align: "right", platinum: "above", columns: [{ length: 2 }, { length: 2 }] })
    expect(arrange({ ...look, layout: "one_line" })).toMatchObject({ align: "right", platinum: "left", columns: [{ length: 4 }] })
    expect(arrange({ ...look, layout: "panel" })).toMatchObject({ align: "left", platinum: "left" })
})

test("text is dark on bright backgrounds and light on dark ones", () => {
    expect(inkOn("#080d15")).toBe(LIGHT_INK)
    for (const color of ["#45c4f5", "#ffc861", "#f2f6fa"]) {
        expect(inkOn(color)).not.toBe(LIGHT_INK)
    }
})

test("a look without a good part for the kiosk keeps the rest", () => {
    const { kiosk } = defaultLook()
    for (const damaged of [undefined, "none", { lines: [{ field: "luck", on: true }], sellList: "yes", markColor: "red" }]) {
        expect(reopen({ size: 110, kiosk: damaged })).toMatchObject({ size: 110, kiosk })
    }
    const lines = [
        { field: "sold", on: false },
        { field: "platinum", on: false },
        { field: "ducats", on: true },
    ]
    // The kiosk is about platinum, so that value cannot be off.
    expect(reopen({ kiosk: { lines, sellList: false, markColor: "#123456" } })!.kiosk).toEqual({ lines: [lines[0], { field: "platinum", on: true }, lines[2]], sellList: false, markColor: "#123456" })
})
