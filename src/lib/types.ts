// What the sidecar sends. `api/service.py` and `api/events.py` build these, so change both sides together.

import type { BestRule } from "../overlay/look"

/** What to be careful about on a card. */
export type Note = "unsure" | "not_tradable" | "no_price" | "asking" | "few_sales"

/** Something that keeps the app from working at its best. */
export type Problem = "reader_broken" | "stream_taken" | "stream_silent" | "fullscreen" | "language" | "kiosk_not_recognized" | "prices_offline" | "prices_limited" | "prices_failed"

/** Why a read found nothing: an empty picture, no names in it, something in front of the game, and so on. */
export type ReadReason = "no_rewards" | "black" | "hidden" | "no_game" | "no_reader" | "error"

/** Where the game draws, in physical screen pixels. */
export interface GameArea {
    /** Left edge. It is negative on a monitor left of the main one. */
    left: number
    /** Top edge. */
    top: number
    /** Width. */
    width: number
    /** Height. */
    height: number
}

/** One reward card. */
export interface Card {
    /** Left edge of the card's art, in physical pixels from the game's left edge. */
    left: number
    /** Top edge of the card's art, in physical pixels from the game's top edge. */
    top: number
    /** Width of the card's art in physical pixels. */
    width: number
    /** Height of the card's art in physical pixels. */
    height: number
    /** The item, or null when the title was not read well enough. */
    name: string | null
    /** The price, or null when there is none. */
    platinum: number | null
    /** What Baro's kiosk pays, or null when the item is unsure. */
    ducats: number | null
    /** Copies sold lately, or on offer when the note is `asking`. */
    volume: number | null
    /** What to be careful about, or null for a solid price. */
    note: Note | null
    /** Whether the item has stopped dropping. False when the item is unsure. */
    vaulted: boolean
    /** Whether this is the one to take. */
    best: boolean
}

/** How a read went. */
export interface Read {
    /** When it ended, in seconds since 1970. */
    at: number
    /** How many rewards were found. */
    count: number
    /** How many of them were not read well enough. */
    unsure: number
    /** How many times the screen was looked at. */
    tries: number
    /** How long it took in milliseconds. */
    total_ms: number
    /** Why nothing was found, or null. */
    reason: ReadReason | null
    /** Whether the game reported a reward screen. False when only the hotkey asked for the read. */
    reward_screen: boolean
    /** When the prices were on the game, in seconds since 1970, or null when they have not been. */
    shown_at: number | null
}

/** How far the prices are. */
export interface PriceState {
    /** Items with a price. */
    have: number
    /** Items that can be traded. */
    total: number
    /** Prices still to be downloaded. */
    left: number
    /** Whether the player can ask for new prices: `running` already, `limited` by the site, or `young` when all are only minutes old. */
    refresh: "ready" | "running" | "limited" | "young"
    /** Age of the oldest price in seconds, or null when there are none. */
    oldest_s: number | null
}

/** How things are. Sent every few seconds. */
export interface StatusEvent {
    /** Tells the events apart. */
    type: "status"
    /** Whether the game's window was found. */
    game: boolean
    /** Where the game is, or null when it was not found. */
    area: GameArea | null
    /** Physical pixels per unit, worked out from the window and the HUD scale. Null when the game was not found. */
    scale: number | null
    /** The game's window mode, or null when neither its window nor its config says for sure. */
    window_mode: string | null
    /** The game's HUD scale, where 1 is 100%. It comes from the game's config, or from the last reward screen when that knows better. */
    hud_scale: number
    /** Where reward screens are noticed. */
    trigger: "stream" | "log" | "none"
    /** How far the prices are. */
    prices: PriceState
    /** What is wrong, if anything. */
    problems: Problem[]
    /** The last reads, newest first. */
    reads: Read[]
    /** What the running game's rewards were worth so far, or null before its first one. */
    run: Pick<Totals, "platinum" | "assumed"> | null
    /** Such as `Windows 10 (build 19045)`. */
    windows: string
}

/** What the picked rewards were worth, at the prices of their time. */
export interface Totals {
    /** Platinum. */
    platinum: number
    /** How much of the platinum comes from picks that nobody saw. */
    assumed: number
    /** Ducats. */
    ducats: number
}

/** One start of the game, until it closed. */
export interface RunSummary extends Totals {
    /** Its id. Ids are never used again. */
    id: number
    /** When it started, in seconds since 1970. */
    started_at: number
    /** When it ended, in seconds since 1970, or null while the game still runs. */
    ended_at: number | null
    /** How many reward screens it has. */
    relics: number
}

/** The answer of `GET /history`. */
export interface HistoryOverview {
    /** Every run, newest first. */
    runs: RunSummary[]
    /** The totals since midnight. */
    today: Totals
    /** The totals since Monday. */
    week: Totals
    /** The totals of all runs. */
    all: Totals
}

/** One saved reward, with its price at that time. */
export interface Offer {
    /** Its place from the left, starting at 0. */
    position: number
    /** Its name, or null when the title was not read well enough. */
    item: string | null
    /** Its price, or null when it had none. */
    platinum: number | null
    /** What to be careful about. */
    note: Note | null
    /** What it was worth in ducats, or null when the item is unsure. */
    ducats: number | null
}

/** How a pick is known: seen on the screen, assumed in one of two ways, or set by the player. */
export type PickSource = "seen" | "assumed_best" | "assumed_left" | "player"

/** One saved reward screen. */
export interface RewardScreen {
    /** Its id. */
    id: number
    /** When it opened, in seconds since 1970. */
    opened_at: number
    /** The place of the picked reward. */
    pick: number
    /** How that is known. */
    pick_source: PickSource
    /** The rewards, left to right. */
    offers: Offer[]
}

/** A reward screen is coming, or the game's window changed. Either way, what is on the game has to go. */
export interface ScreenOpenedEvent {
    /** Tells the events apart. */
    type: "screen_opened"
    /** The screen's number. It goes up by one for each. */
    screen: number
}

/** The rewards were read. */
export interface RewardsReadEvent {
    /** Tells the events apart. */
    type: "rewards_read"
    /** The screen's number. */
    screen: number
    /** Where the game is. */
    window: GameArea
    /** Physical pixels per unit, where a unit is a pixel at 1920x1080 and 100% HUD. */
    scale: number
    /** Age of the oldest price shown in seconds, or null when none is shown. */
    price_age_s: number | null
    /** The cards, left to right. */
    cards: Card[]
}

/** The read found nothing. */
export interface ReadFailedEvent {
    /** Tells the events apart. */
    type: "read_failed"
    /** The screen's number. */
    screen: number
    /** Why. */
    reason: ReadReason
    /** Where the game is, or null when it was not found. */
    window: GameArea | null
    /** Physical pixels per unit, or null when the game was not found. */
    scale: number | null
}

/** The reward screen is gone. */
export interface ScreenClosedEvent {
    /** Tells the events apart. */
    type: "screen_closed"
    /** The screen's number. */
    screen: number
}

/** What the player chose outside the editor. */
export interface Choices {
    /** The key that reads the screen, such as `Ctrl+F8`. */
    hotkey: string
    /** Whether the player has been through the first setup, or skipped it. */
    setup_done: boolean
    /** The version whose news the player has seen, or empty when there was none yet. */
    seen_version: string
    /** Where the main window goes when the player minimizes it. */
    minimize_to: "taskbar" | "tray"
    /** Whether prices show at the Ducat Kiosk. */
    kiosk_on: boolean
    /** From how many platinum on a part is marked there, 1 to 999, by its ducats. A change can hold only some of them. */
    kiosk_limits: Record<string, number>
}

/** What the player chose. Sent on every new connection and after every save. */
export interface SettingsEvent extends Choices {
    /** Tells the events apart. */
    type: "settings"
    /** What makes a reward the best one. */
    best_rule: BestRule
    /** The saved document, which can be anything until `openDocument` has checked it. Null before the first change. */
    overlay: unknown
}

/** The player wants to see sample prices on the game. */
export interface SampleEvent {
    /** Tells the events apart. */
    type: "sample"
    /** How many rewards to show. */
    count: number
    /** Where the game is. */
    window: GameArea
    /** Physical pixels per unit. */
    scale: number
}

/** Something in the reward history was saved, changed or deleted. */
export interface HistoryEvent {
    /** Tells the events apart. */
    type: "history_changed"
}

/** One price label under a tile of the Ducat Kiosk. */
export interface KioskChip {
    /** The tile's row, where 0 is the first one that can be read. */
    row: number
    /** The tile's column, from the left. */
    column: number
    /** Left edge in physical pixels from the game window's top left corner. */
    left: number
    /** Top edge, measured the same way. */
    top: number
    /** Width in physical pixels. */
    width: number
    /** Height in physical pixels. */
    height: number
    /** The price, or null when there is none. */
    platinum: number | null
    /** What the kiosk pays for it, or null when the part is unsure. */
    ducats: number | null
    /** Copies sold, or on offer when the note is `asking`. Null without a price. */
    volume: number | null
    /** What to be careful about, or null for a solid price. */
    note: Note | null
    /** Whether the part is worth more in platinum, by the player's limit for its ducats. */
    amber: boolean
}

/** One price label beside a row of the kiosk's sell list. */
export interface KioskSellListChip {
    /** Left edge in physical pixels from the game window's top left corner. */
    left: number
    /** Top edge, measured the same way. */
    top: number
    /** Width in physical pixels. */
    width: number
    /** Height in physical pixels. */
    height: number
    /** The platinum for every copy in the row, or null when there is no price. */
    platinum: number | null
    /** What to be careful about, or null for a solid price. */
    note: Note | null
    /** Whether one copy is worth more in platinum, by the player's limit for its ducats. */
    amber: boolean
    /** Whether the price is an asking price or has few sales behind it. */
    weak: boolean
}

/** The platinum of the whole sell list, beside the game's own total. */
export interface KioskTotal {
    /** Left edge in physical pixels from the game window's top left corner. */
    left: number
    /** Top edge, measured the same way. */
    top: number
    /** Width in physical pixels. */
    width: number
    /** Height in physical pixels. */
    height: number
    /** `sum` for a number, `not_all_read` while rows are unknown, `no_price` when a row has no price. */
    state: "sum" | "not_all_read" | "no_price"
    /** The sum, or null in the other two states. */
    platinum: number | null
    /** Whether the sum holds an asking price or one with few sales. */
    weak: boolean
    /** How many rows have no price. */
    missing: number
}

/** The line above the sell list about parts that are worth more in platinum. */
export interface KioskWarning {
    /** Left edge in physical pixels from the game window's top left corner. */
    left: number
    /** Top edge, measured the same way. */
    top: number
    /** Width in physical pixels. */
    width: number
    /** Height in physical pixels. */
    height: number
    /** `exact` for a whole sell list, `at_least` while rows are unknown or unpriced, `unread` when nothing is marked yet but rows are unknown. */
    kind: "exact" | "at_least" | "unread"
    /** How many parts are marked among the rows that are known. */
    count: number
    /** How many rows have no price. */
    missing: number
}

/** Everything of ours that belongs on the Ducat Kiosk right now. It replaces what was there. */
export interface KioskReadEvent {
    /** Tells the events apart. */
    type: "kiosk_read"
    /** The kiosk session's number. */
    session: number
    /** Where the game is. */
    window: GameArea
    /** Physical pixels per unit. */
    scale: number
    /** Age of the oldest price shown in seconds, or null when none is shown. */
    price_age_s: number | null
    /** Left edge of the line about old prices. */
    age_left: number
    /** Its middle, from the window's top edge. */
    age_top: number
    /** The labels under the tiles. */
    chips: KioskChip[]
    /** The labels beside the sell list's rows. */
    sell_list: KioskSellListChip[]
    /** The sell list's platinum, or null when the sell list cannot be read. */
    total: KioskTotal | null
    /** The line above the sell list, or null when there is nothing to say. */
    warning: KioskWarning | null
}

/** A part of the kiosk moved or is covered, so its labels have to go at once. */
export interface KioskHiddenEvent {
    /** Tells the events apart. */
    type: "kiosk_hidden"
    /** The kiosk session's number. */
    session: number
    /** Which labels: under the tiles, beside the sell list, or everything. */
    part: "grid" | "sell_list" | "all"
}

/** The Ducat Kiosk is gone. */
export interface KioskClosedEvent {
    /** Tells the events apart. */
    type: "kiosk_closed"
    /** The kiosk session's number. */
    session: number
}

/** Everything that can arrive. */
export type ApiEvent =
    HistoryEvent | SettingsEvent | SampleEvent | StatusEvent | ScreenOpenedEvent | RewardsReadEvent | ReadFailedEvent | ScreenClosedEvent | KioskReadEvent | KioskHiddenEvent | KioskClosedEvent
