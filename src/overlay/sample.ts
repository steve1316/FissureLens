// Made-up rewards for the preview and for trying a look on the game: a normal price, a good one, a weak one and a card that was not read.

import type { Card } from "../lib/types"
import type { BestRule } from "./look"
import { CARD_HEIGHT, CARD_WIDTH, cardLeft } from "./place"

/** How long samples stay on the game. The editor's button changes back after the same time. */
export const SAMPLE_MS = 15_000
/** The event that takes the samples away early. The editor sends it to the overlay's window. */
export const HIDE_SAMPLE = "hide-sample"
/** What is on each card. */
const REWARDS: Pick<Card, "name" | "platinum" | "ducats" | "volume" | "note" | "vaulted">[] = [
    { name: "Dual Zoren Prime Handle", platinum: 2.5, ducats: 15, volume: 33, note: null, vaulted: true },
    { name: "Burston Prime Barrel", platinum: 14, ducats: 45, volume: 64, note: null, vaulted: false },
    { name: "Fang Prime Blade", platinum: 9, ducats: 65, volume: 2, note: "few_sales", vaulted: true },
    { name: null, platinum: null, ducats: null, volume: null, note: "unsure", vaulted: false },
]
/** What the game writes on each card. We cannot read the last one. */
export const SAMPLE_TITLES = REWARDS.map(({ name }) => name ?? "Yareli Prime Chassis Blueprint")

/**
 * Make sample cards.
 *
 * @param count How many, 1 to 4.
 * @param rule What makes a reward the best one.
 * @param middle The middle of the row of cards, in pixels.
 * @param top The cards' top edge in pixels.
 * @param scale Pixels per unit.
 * @returns The cards, left to right.
 */
export function makeSample(count: number, rule: BestRule, middle: number, top: number, scale: number): Card[] {
    const rewards = REWARDS.slice(0, count)
    // Real rewards are compared in `api/events.py`, which also settles a tie. No two samples are worth the same.
    const most = Math.max(...rewards.map((reward) => reward[rule] ?? 0))
    return rewards.map((reward, index) => ({
        ...reward,
        left: middle + cardLeft(index, count) * scale,
        top,
        width: CARD_WIDTH * scale,
        height: CARD_HEIGHT * scale,
        best: reward[rule] === most,
    }))
}
