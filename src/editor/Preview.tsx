import { type CSSProperties, type KeyboardEvent, type PointerEvent, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import { getPictureUrl } from "../lib/api"
import { RewardOverlay } from "../overlay/RewardOverlay"
import { type BestRule, type Look, type Place, limitPlace } from "../overlay/look"
import { CARD_FRAME, CARD_WIDTH, type GamePart, TIMER, type UnitBox, cardLeft, panelEdge, snap, stripBoxes, tooltipBox } from "../overlay/place"
import { SAMPLE_TITLES, makeSample } from "../overlay/sample"

/** The preview's height for a width of 1. */
const ASPECT = 400 / 938
/** The row of cards starts this far below the preview's top edge, so that the timer is in view. */
const ABOVE = 111.5
/** The game's own labels on the cards. */
const LABELS = ["", "Crafted", "Owned", ""]
/** The picture on each card. The sidecar downloads them, because the app may not contain the game's art. */
const PICTURES = ["handle", "barrel", "blade", "chassis"]
/** What each arrow key does to the place. */
const ARROWS: Record<string, Place> = {
    ArrowLeft: { right: -1, down: 0 },
    ArrowRight: { right: 1, down: 0 },
    ArrowUp: { right: 0, down: -1 },
    ArrowDown: { right: 0, down: 1 },
}

/** Props for Picture. */
interface PictureProps {
    /** Its name in `api/pictures.py`. */
    name: string
}

/** Props for GameScreen. */
interface GameScreenProps {
    /** Whether the sidecar can send the pictures. */
    connected: boolean
    /** How many rewards there are. */
    count: number
    /** Whether the game's tooltip is open. */
    tooltip: boolean
}

/** Props for Preview. */
interface Props extends GameScreenProps {
    /** The look to draw. */
    look: Look
    /** What makes a reward the best one. */
    rule: BestRule
    /** Width of the player's game in units. */
    gameWidth: number
    /** What the prices hide. */
    covered: GamePart[]
    /** Called with a new place. A key says that the change belongs to the one before it. */
    onMove: (place: Place, key?: string) => void
    /** Called with the text size that fits, in percent. */
    onFit: (text: number) => void
}

/** The part of the game's screen that the preview shows. */
interface View {
    /** Its left edge in units, from the middle of the row of cards. */
    left: number
    /** Its width in units. */
    width: number
}

/** Prices on the move. */
interface Drag {
    /** Where the pointer was at the start. */
    from: { x: number; y: number }
    /** Where the prices were at the start. */
    start: Place
    /** Where they are now. */
    place: Place
    /** The lines that they snapped to. */
    guides: UnitBox[]
    /** The view, which stays the same until the button is released. */
    view: View
}

/**
 * Turn a box into CSS.
 *
 * @param box The box in units.
 * @returns The style for something on the stage.
 */
function boxStyle({ left, top, width, height }: UnitBox): CSSProperties {
    return { left, top, width, height }
}

/**
 * Find the box around all strips.
 *
 * @param boxes The strips, from left to right.
 * @returns The smallest box that holds them.
 */
function surround(boxes: UnitBox[]): UnitBox {
    const { left, top } = boxes[0]
    const last = boxes[boxes.length - 1]
    return { left, top, width: last.left + last.width - left, height: last.top + last.height - top }
}

/**
 * Choose what the preview shows. It comes as close as it can without losing the prices.
 *
 * @param look The look.
 * @param prices The box around the prices.
 * @param tooltip Whether the game's tooltip is open.
 * @returns The view.
 */
function chooseView(look: Look, prices: UnitBox, tooltip: boolean): View {
    const wide = 1500
    if (look.layout === "panel") {
        return { left: prices.left < -520 ? -960 : -520, width: wide }
    }
    const width = tooltip ? 1330 : 1160
    const fits = prices.left >= -width / 2 && prices.left + prices.width <= width / 2 && prices.top + prices.height <= width * ASPECT - ABOVE
    return fits ? { left: -width / 2, width } : { left: -wide / 2, width: wide }
}

/**
 * An item's picture. It stays invisible while the sidecar does not have it, and asks again the next time the player comes to this window. On a new
 * PC the window is made before the pictures are downloaded.
 *
 * @param props Which picture.
 */
function Picture({ name }: PictureProps) {
    const [url, setUrl] = useState<string>()
    const [loaded, setLoaded] = useState(false)
    const [tries, setTries] = useState(0)

    useEffect(() => {
        void getPictureUrl(name).then((address) => setUrl(`${address}&try=${tries}`))
    }, [name, tries])

    /** Plan the next try. */
    function onError(): void {
        window.addEventListener("focus", () => setTries(tries + 1), { once: true })
    }

    return <img decoding="sync" className={name === "chassis" ? "blueprint" : undefined} src={url} alt="" hidden={!loaded} onLoad={() => setLoaded(true)} onError={onError} />
}

/**
 * Our own drawing of the reward screen.
 *
 * @param props How many rewards there are, whether the tooltip is open and whether there can be pictures.
 */
function GameScreen({ connected, count, tooltip }: GameScreenProps) {
    return (
        <>
            <div className="countdown" style={boxStyle(TIMER)}>
                9
            </div>
            {SAMPLE_TITLES.slice(0, count).map((title, index) => {
                const left = cardLeft(index, count)
                return (
                    <div key={title}>
                        <div className="card" style={boxStyle({ left, top: 0, width: CARD_WIDTH, height: CARD_FRAME })}>
                            {connected ? <Picture name={PICTURES[index]} /> : null}
                            <span className="label">{LABELS[index]}</span>
                            <span className="title">{title}</span>
                        </div>
                        <div className="player" style={{ left, width: CARD_WIDTH }}>
                            {index ? `Squadmate ${index}` : "You"}
                        </div>
                    </div>
                )
            })}
            {tooltip ? (
                <div className="tooltip" style={boxStyle(tooltipBox(count))}>
                    The game's tooltip
                    <br />
                    <br />
                    It opens when you point at a card.
                </div>
            ) : null}
        </>
    )
}

/**
 * The reward screen with the prices on it. The player can drag them or move them with the arrow keys.
 *
 * @param props The look and what to show around it.
 */
export function Preview({ look, rule, connected, count, tooltip, gameWidth, covered, onMove, onFit }: Props) {
    const frame = useRef<HTMLDivElement>(null)
    const [width, setWidth] = useState(0)
    const [drag, setDrag] = useState<Drag | null>(null)

    // The observer only reports after the first picture is drawn, and the prices would pop in.
    useLayoutEffect(() => setWidth(frame.current!.getBoundingClientRect().width), [])

    useEffect(() => {
        const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
        observer.observe(frame.current!)
        return () => observer.disconnect()
    }, [])

    const { layout } = look
    const place = drag?.place ?? look.places[layout]
    const shown = useMemo(() => ({ ...look, places: { ...look.places, [layout]: place } }), [look, layout, place])
    const rightEdge = panelEdge(gameWidth)
    const prices = surround(stripBoxes(shown, count, rightEdge))
    const view = drag?.view ?? chooseView(shown, prices, tooltip)
    const scale = width / view.width
    const cards = useMemo(() => makeSample(count, rule, -view.left * scale, ABOVE * scale, scale), [count, rule, view.left, scale])
    // The game's edge can hold the panel back from its saved place. Moving it has to start where the player sees it.
    const seen = layout === "panel" ? { ...place, right: prices.left } : place
    const stage = { transform: `scale(${scale}) translate(${-view.left}px, ${ABOVE}px)` }

    /**
     * Start to drag.
     *
     * @param event The press.
     */
    function onPointerDown(event: PointerEvent<HTMLDivElement>): void {
        if (event.button === 0) {
            event.currentTarget.setPointerCapture(event.pointerId)
            setDrag({ from: { x: event.clientX, y: event.clientY }, start: seen, place, guides: [], view })
        }
    }

    /**
     * Follow the pointer.
     *
     * @param event The move.
     */
    function onPointerMove(event: PointerEvent<HTMLDivElement>): void {
        if (drag) {
            const moved = { right: drag.start.right + (event.clientX - drag.from.x) / scale, down: drag.start.down + (event.clientY - drag.from.y) / scale }
            const next = event.shiftKey ? { place: limitPlace(layout, moved), guides: [] } : snap(look, moved, count)
            setDrag({ ...drag, ...next })
        }
    }

    /** Keep the new place. */
    function onPointerUp(): void {
        const before = look.places[layout]
        if (drag && (drag.place.right !== before.right || drag.place.down !== before.down)) {
            onMove(drag.place)
        }
        setDrag(null)
    }

    /**
     * Move with the arrow keys, or stop dragging with Escape.
     *
     * @param event The key.
     */
    function onKeyDown(event: KeyboardEvent): void {
        const step = ARROWS[event.key]
        if (event.key === "Escape") {
            setDrag(null)
        } else if (step && !drag) {
            event.preventDefault()
            const far = event.shiftKey ? 10 : 1
            onMove(limitPlace(layout, { right: seen.right + step.right * far, down: seen.down + step.down * far }), "move")
        }
    }

    return (
        <div className="room">
            <div ref={frame} className="preview">
                <div className="stage" style={stage} aria-hidden>
                    <GameScreen connected={connected} count={count} tooltip={tooltip} />
                </div>
                {width ? <RewardOverlay cards={cards} look={shown} scale={scale} priceAgeS={null} pixelRatio={1} rightEdge={rightEdge} onFit={onFit} /> : null}
                <div className="stage" style={stage}>
                    {drag ? null : covered.map(({ box }, index) => <div key={index} className="covered" style={boxStyle(box)} />)}
                    {drag?.guides.map((guide, index) => (
                        <div key={index} className="guide" style={boxStyle(guide)} />
                    ))}
                    <div
                        className="handle"
                        style={boxStyle(prices)}
                        tabIndex={0}
                        role="application"
                        aria-label="Prices. Drag them, or use the arrow keys."
                        onPointerDown={onPointerDown}
                        onPointerMove={onPointerMove}
                        onPointerUp={onPointerUp}
                        onPointerCancel={() => setDrag(null)}
                        onKeyDown={onKeyDown}
                    />
                </div>
            </div>
        </div>
    )
}
