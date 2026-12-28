import { expect, test } from "vitest"
import { countOf, formatDay, formatPlatinum } from "./format"

/**
 * Get a local time in seconds since 1970.
 *
 * @param parts The year, the month counted from 0, the day, the hour and the minute.
 * @returns The seconds.
 */
function at(...parts: [number, number, number, number, number]): number {
    return new Date(...parts).getTime() / 1000
}

test("days are told apart at local midnight", () => {
    const now = new Date(2027, 0, 1, 0, 5)
    expect(formatDay(at(2027, 0, 1, 0, 0), now)).toBe("Today")
    expect(formatDay(at(2026, 11, 31, 23, 59), now)).toBe("Yesterday")
    expect(formatDay(at(2026, 11, 31, 0, 0), now)).toBe("Yesterday")
})

test("older days have a date, with the year only when it is another one", () => {
    const now = new Date(2026, 11, 21, 12, 0)
    expect(formatDay(at(2026, 11, 18, 21, 0), now)).toMatch(/18/)
    expect(formatDay(at(2026, 11, 18, 21, 0), now)).not.toMatch(/2026/)
    expect(formatDay(at(2025, 11, 21, 12, 0), now)).toMatch(/2025/)
})

test("prices are whole, and no real price is 0", () => {
    expect([0.4, 1.5, 2.5, 18, 24.4, 24.5, 0].map(formatPlatinum)).toEqual(["1", "2", "3", "18", "24", "25", "0"])
})

test("one of something has no s", () => {
    expect([0, 1, 2].map((count) => countOf(count, "relic"))).toEqual(["0 relics", "1 relic", "2 relics"])
})
