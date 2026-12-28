import type { KioskChip, KioskReadEvent, KioskSellListChip, Note } from "../lib/types"
import { KioskOverlay } from "../overlay/KioskOverlay"
import type { Look } from "../overlay/look"
import { Picture } from "./Preview"
import { useWidth } from "./useWidth"

/** How many units fit across the preview. */
const WIDE = 1212
/** Where the first tile is. */
const LEFT = 30
/** The top edge of the first tile and of the sell list. */
const TOP = 46
/** A tile's side. */
const TILE = 177.75
/** From one tile to the next. */
const STEP = { x: 206.5, y: 210 }
/** Height of a price label. */
const CHIP = 26.25
/** The sell list's left edge. */
const LIST_LEFT = 680
/** The sell list's width. */
const LIST_WIDTH = 418
/** Height of a row in the sell list. */
const ROW = 38.4
/** The middle of the sell list's first row. */
const FIRST_ROW = TOP + 70
/** The middle of the line with the game's total. */
const TOTAL = TOP + 2 * STEP.y - 30
/** How far right of the sell list our labels begin, and how wide they are. */
const BESIDE = { left: LIST_LEFT + LIST_WIDTH + 9, width: 84 }

/** A made-up part on a tile. */
interface Part {
    /** Its name. */
    name: string
    /** Which of the downloaded pictures it gets. */
    picture: string
    /** Its price, or null when there is none. */
    platinum: number | null
    /** What the kiosk pays. */
    ducats: number
    /** Copies sold. */
    volume: number | null
    /** What to be careful about. */
    note: Note | null
    /** Whether it is marked as worth more in platinum. */
    amber: boolean
}

/** One part for every kind of label. */
const PARTS: Part[] = [
    { name: "Dual Zoren Prime Handle", picture: "handle", platinum: 14, ducats: 45, volume: 70, note: null, amber: false },
    { name: "Burston Prime Barrel", picture: "barrel", platinum: 25, ducats: 45, volume: 116, note: null, amber: true },
    { name: "Fang Prime Blade", picture: "blade", platinum: 9, ducats: 65, volume: 3, note: "few_sales", amber: false },
    { name: "Yareli Prime Chassis Blueprint", picture: "chassis", platinum: 3, ducats: 15, volume: 163, note: null, amber: false },
    { name: "Nikana Prime Blade", picture: "blade", platinum: 32, ducats: 100, volume: 58, note: null, amber: true },
    { name: "Akstiletto Prime Barrel", picture: "barrel", platinum: null, ducats: 45, volume: null, note: "no_price", amber: false },
]
/** The parts in the sell list. */
const SELLING = [PARTS[1], PARTS[0], PARTS[3]]
/** The sell list's ducats. */
const DUCATS = SELLING.reduce((sum, part) => sum + part.ducats, 0)

/** What the overlay draws in the preview. Its places are in units, so the preview's scale is its pixel ratio. */
const EVENT: KioskReadEvent = {
    type: "kiosk_read",
    session: 0,
    window: { left: 0, top: 0, width: WIDE, height: 0 },
    scale: 1,
    price_age_s: null,
    age_left: 0,
    age_top: 0,
    chips: PARTS.map(({ platinum, ducats, volume, note, amber }, index): KioskChip => {
        const [row, column] = [Math.floor(index / 3), index % 3]
        const top = TOP + row * STEP.y + TILE + (STEP.y - TILE - CHIP) / 2
        return { row, column, left: LEFT + column * STEP.x, top, width: TILE, height: CHIP, platinum, ducats, volume, note, amber }
    }),
    sell_list: SELLING.map(({ platinum, note, amber }, row): KioskSellListChip => ({ ...BESIDE, top: FIRST_ROW + row * ROW - CHIP / 2, height: CHIP, platinum, note, amber, weak: false })),
    total: { ...BESIDE, top: TOTAL - 17, height: 34, state: "sum", platinum: SELLING.reduce((sum, part) => sum + (part.platinum ?? 0), 0), weak: false, missing: 0 },
    warning: { left: LIST_LEFT, top: TOP, width: LIST_WIDTH, height: 30, kind: "exact", count: 1, missing: 0 },
}

/** Props for KioskPreview. */
interface Props {
    /** The look. */
    look: Look
    /** Whether the sidecar can be asked for pictures. */
    connected: boolean
}

/**
 * The Ducat Kiosk's labels over our own drawing of the kiosk. The real overlay draws them.
 *
 * @param props See `Props`.
 */
export function KioskPreview({ look, connected }: Props) {
    const [frame, width] = useWidth()
    const scale = width / WIDE
    return (
        <div className="room">
            <div ref={frame} className="preview">
                <div className="stage" style={{ transform: `scale(${scale})` }} aria-hidden>
                    {PARTS.map(({ name, picture }, index) => (
                        <div key={name} className="card tile" style={{ left: LEFT + (index % 3) * STEP.x, top: TOP + Math.floor(index / 3) * STEP.y, width: TILE, height: TILE }}>
                            {connected ? <Picture name={picture} /> : null}
                            <span className="title">{name}</span>
                        </div>
                    ))}
                    {SELLING.map(({ name, ducats }, row) => (
                        <div key={name} className="selling" style={{ left: LIST_LEFT, top: FIRST_ROW + (row - 0.5) * ROW, width: LIST_WIDTH, height: ROW }}>
                            {name}
                            <span>{ducats}</span>
                        </div>
                    ))}
                    <div className="selling sum" style={{ left: LIST_LEFT, top: TOTAL - ROW / 2, width: LIST_WIDTH, height: ROW }}>
                        TOTAL
                        <span>{DUCATS}</span>
                    </div>
                </div>
                {width ? <KioskOverlay event={EVENT} look={look} pixelRatio={1 / scale} /> : null}
            </div>
        </div>
    )
}
