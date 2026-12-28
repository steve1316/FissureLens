// How the windows and the overlay write prices, days and times.

import type { KioskTotal, KioskWarning, Note, RewardScreen } from "./types"

/** Older prices than this get a line that says so. It is how long a price counts as fresh. */
const OLD_PRICE_S = 8 * 3600

/** What stands in place of the number, or beside it for a weak price. */
export const NOTES: Record<Note, string> = {
    unsure: "unsure",
    not_tradable: "not tradable",
    no_price: "no price",
    asking: "asking price",
    few_sales: "few sales",
}

/** The same notes where there is little room, under a tile of the Ducat Kiosk. */
export const KIOSK_NOTES: Record<Note, string> = { ...NOTES, asking: "asking" }

/**
 * Turn a price into whole platinum, as players trade it. Halves go up, and nothing that has a price is worth 0.
 *
 * @param platinum The price, or a sum of prices.
 * @returns The whole number. `Price.whole` in the sidecar follows the same rule.
 */
export function wholePlatinum(platinum: number): number {
    return platinum > 0 ? Math.max(1, Math.round(platinum)) : 0
}

/**
 * Write a price.
 *
 * @param platinum The price.
 * @returns Such as `12`.
 */
export function formatPlatinum(platinum: number): string {
    return String(wholePlatinum(platinum))
}

/**
 * Write how old the prices are, if they are old.
 *
 * @param ageS The age of the oldest one in seconds, or null when there is none.
 * @returns Such as `Prices are 9 hours old`, or null while they are fresh.
 */
export function formatOldPrices(ageS: number | null): string | null {
    return ageS !== null && ageS > OLD_PRICE_S ? `Prices are ${Math.floor(ageS / 3600)} hours old` : null
}

/**
 * Write what stands in place of the sell list's platinum while there is no sum.
 *
 * @param total The sell list's total. Its state is not `sum`.
 * @returns Such as `not all read`.
 */
export function formatNoTotal(total: KioskTotal): string {
    return total.state === "not_all_read" ? "not all read" : `${countOf(total.missing, "row")} without a price`
}

/**
 * Write the line above the sell list.
 *
 * @param warning What is known about the sell list.
 * @returns One or two short sentences.
 */
export function formatKioskWarning({ kind, count, missing }: KioskWarning): string {
    if (kind === "unread") {
        return "The sell list is not fully read. Scroll it to check the rest."
    }
    if (kind === "exact") {
        return count === 1 ? "1 part in the sell list is worth more in platinum" : `${count} parts in the sell list are worth more in platinum`
    }
    const rest = missing === 0 ? "Scroll the sell list for the rest." : `${countOf(missing, "row")} ${missing === 1 ? "has" : "have"} no price.`
    return `At least ${count} worth more in platinum. ${rest}`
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
