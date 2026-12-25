// How the windows and the overlay write prices, days and times.

import type { Note, RewardScreen } from "./types"

/** From this price on a decimal says nothing, and the number needs the room. */
const WHOLE_FROM = 100

/** What stands in place of the number, or beside it for a weak price. */
export const NOTES: Record<Note, string> = {
    unsure: "unsure",
    not_tradable: "not tradable",
    no_price: "no price",
    asking: "asking price",
    few_sales: "few sales",
}

/**
 * Write a price with one decimal at most.
 *
 * @param platinum The price.
 * @returns Such as `12` or `3.5`.
 */
export function formatPlatinum(platinum: number): string {
    return String(platinum >= WHOLE_FROM ? Math.round(platinum) : Math.round(platinum * 10) / 10)
}

/**
 * Write a time of day.
 *
 * @param seconds The time in seconds since 1970.
 * @returns Such as `10:43 PM`.
 */
export function formatClock(seconds: number): string {
    return new Date(seconds * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })
}

/**
 * Write a day the way people say it.
 *
 * @param seconds The time in seconds since 1970.
 * @param now The current time.
 * @returns `Today`, `Yesterday`, or such as `Wed, Dec 16`. Another year is added.
 */
export function formatDay(seconds: number, now: Date): string {
    const at = new Date(seconds * 1000)
    // The constructor also gets the first of a month and the clock changes right.
    const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1)
    if (at.toDateString() === now.toDateString()) {
        return "Today"
    }
    if (at.toDateString() === yesterday.toDateString()) {
        return "Yesterday"
    }
    const year = at.getFullYear() === now.getFullYear() ? undefined : "numeric"
    return at.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric", year })
}

/**
 * Count something.
 *
 * @param count How many.
 * @param unit What, in the singular.
 * @returns Such as `1 hour` or `3 hours`.
 */
export function countOf(count: number, unit: string): string {
    return `${count} ${unit}${count === 1 ? "" : "s"}`
}

/**
 * Check whether a screen's pick is only assumed, because nobody saw it.
 *
 * @param screen The reward screen.
 * @returns Whether it is.
 */
export function isAssumed(screen: RewardScreen): boolean {
    return screen.pick_source === "assumed_best" || screen.pick_source === "assumed_left"
}

/**
 * Write a day out.
 *
 * @param date The day, such as `2027-01-12`.
 * @returns Such as `January 12, 2027`, in the PC's own language.
 */
export function formatDate(date: string): string {
    return new Date(`${date}T00:00`).toLocaleDateString([], { dateStyle: "long" })
}
