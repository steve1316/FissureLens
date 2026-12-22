import { useMemo } from "react"
import { RewardOverlay } from "../overlay/RewardOverlay"
import { LAYOUTS, type LayoutName, type Look, defaultLook } from "../overlay/look"
import { CARD_FRAME, CARD_WIDTH } from "../overlay/place"
import { makeSample } from "../overlay/sample"

/** How many rewards each picture has. */
const COUNT = 4
/** CSS pixels per unit in a picture. */
const SCALE = 0.3
/** The size of a picture in units. */
const PICTURE = { width: 496, height: 290 }
/** The cards' top edge in the picture, in units. */
const CARDS_TOP = 13
/** The picture's left edge in units from the middle of the row of cards, for prices on the cards and for prices next to them. */
const LEFT = { cards: -490, panel: 440 }

/** Props for Picture. */
interface PictureProps {
    /** The look to draw. */
    look: Look
}

/**
 * A small picture of the prices on plain cards. The overlay itself draws the prices, so the picture always looks like the real thing.
 *
 * @param props The look.
 */
function Picture({ look }: PictureProps) {
    const left = look.layout === "panel" ? LEFT.panel : LEFT.cards
    // The overlay fits its text again whenever it gets new cards.
    const cards = useMemo(() => makeSample(COUNT, "platinum", -left * SCALE, CARDS_TOP * SCALE, SCALE), [left])
    return (
        <span className="picture" style={{ width: PICTURE.width * SCALE, height: PICTURE.height * SCALE }} aria-hidden="true">
            {cards.map((card, index) => (
                <i key={index} style={{ left: card.left, top: card.top, width: CARD_WIDTH * SCALE, height: CARD_FRAME * SCALE }} />
            ))}
            <RewardOverlay cards={cards} look={look} scale={SCALE} priceAgeS={null} pixelRatio={1} rightEdge={left + PICTURE.width} />
        </span>
    )
}

/** Props for LookPicker. */
interface Props {
    /** The player's look, or null before it is known. */
    look: Look | null
    /** Called with the layout that the player picks. */
    onPick: (layout: LayoutName) => void
}

/**
 * The three layouts as pictures to pick from, in the player's own colors.
 *
 * @param props The look.
 */
export function LookPicker({ look, onPick }: Props) {
    const shown = look ?? defaultLook()
    // Prices that the player has moved could be outside of these small pictures.
    const { places } = defaultLook()

    return (
        <div className="looks">
            {LAYOUTS.map(([layout, name]) => (
                <button key={layout} aria-pressed={look?.layout === layout} disabled={!look} onClick={() => onPick(layout)}>
                    <Picture look={{ ...shown, layout, places }} />
                    {name}
                </button>
            ))}
        </div>
    )
}
