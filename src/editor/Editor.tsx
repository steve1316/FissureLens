import { useState } from "react"
import { PROBLEMS } from "../lib/health"
import type { StatusEvent } from "../lib/types"
import { type Align, type BestRule, type Field, KIOSK_LARGEST, type KioskField, type KioskLook, LAYOUTS, type Look, OPACITY, type PlatinumSide, SIZE, arrange, defaultLook } from "../overlay/look"
import { SMALL_TEXT, findCovered, panelEdge } from "../overlay/place"
import { Choice } from "../windows/Choice"
import { KioskPreview } from "./KioskPreview"
import { LineList, type Order } from "./LineList"
import { Preview } from "./Preview"
import type { SampleControl } from "./useSample"
import type { SettingsStore } from "./useSettings"
import "./editor.css"

/** The game's width in units while it is not running. */
const USUAL_WIDTH = 1920
/** Text with fewer pixels than this is hard to read. */
const READABLE = 11
/** Good colors for the best card. The first one is ours. */
const SWATCHES = ["#45c4f5", "#ffc861", "#7ee08a", "#ff8fa3", "#c9a7ff", "#f2f6fa"]

/** Good colors for the marked parts at the Ducat Kiosk. The first one is ours. */
const MARKS = ["#f0b232", "#45c4f5", "#7ee08a", "#ff8fa3", "#c9a7ff", "#f2f6fa"]

/** What the window can show. */
type View = "rewards" | "kiosk"

/** The views and their names. */
const VIEWS: [View, string][] = [
    ["rewards", "Rewards"],
    ["kiosk", "Ducat Kiosk"],
]
/** What each line on a reward is called. */
const FIELDS: Record<Field, string> = { ducats: "Ducats", sold: "Copies sold", ratio: "Ducats per platinum", vaulted: "Vaulted" }
/** What each value at the Ducat Kiosk is called. */
const KIOSK_FIELDS: Record<KioskField, string> = { platinum: "Platinum", ducats: "Ducats", sold: "Copies sold" }
/** The sides for the text and their names. */
const ALIGNS: [Align, string][] = [
    ["left", "Left"],
    ["center", "Center"],
    ["right", "Right"],
]
/** The places for the platinum and their names. */
const PLATINUM_SIDES: [PlatinumSide, string][] = [
    ["left", "Left"],
    ["right", "Right"],
    ["above", "On top"],
]
/** The rules for the best pick and their names. */
const RULES: [BestRule, string][] = [
    ["platinum", "Most platinum"],
    ["ducats", "Most ducats"],
]
/** How many rewards the preview can show. */
const COUNTS = [1, 2, 3, 4].map((count): [number, string] => [count, String(count)])

/** Props for Swatches. */
interface SwatchesProps {
    /** What the color is for, for screen readers. */
    label: string
    /** The colors to choose from. */
    colors: string[]
    /** The color now. */
    value: string
    /** Called with a new color. The key says that the change belongs to the one before it. */
    onChange: (color: string, key?: string) => void
}

/**
 * Some good colors, and a button for any other one.
 *
 * @param props See `SwatchesProps`.
 */
function Swatches({ label, colors, value, onChange }: SwatchesProps) {
    return (
        <span>
            {colors.map((color) => (
                <button key={color} style={{ background: color }} aria-label={`Color ${color}`} aria-pressed={color === value} onClick={() => color !== value && onChange(color)} />
            ))}
            <input type="color" aria-label={`Any color for ${label}`} value={value} onChange={(event) => onChange(event.target.value, label)} />
        </span>
    )
}

/** Props for Slider. */
interface SliderProps {
    /** Its name. */
    label: string
    /** The current value in percent. */
    value: number
    /** The limits. */
    range: { min: number; max: number }
    /** How far one step goes. */
    step: number
    /** Called with the new value. */
    onChange: (value: number) => void
}

/** Props for Editor. */
interface Props {
    /** The settings and how to change them. */
    store: SettingsStore
    /** The sample prices on the game. */
    sample: SampleControl
    /** How things are, or null without a connection. */
    status: StatusEvent | null
}

/**
 * A slider for a percentage.
 *
 * @param props The name, the value and its limits.
 */
function Slider({ label, value, range, step, onChange }: SliderProps) {
    return (
        <label className="row">
            {label}
            <input type="range" min={range.min} max={range.max} step={step} value={value} onChange={(event) => onChange(Number(event.target.value))} />
            <output>{value}%</output>
        </label>
    )
}

/**
 * The editor: where the prices sit, what they show and how they look. Changes are saved at once and show on the overlay right away.
 *
 * @param props The settings and the state of the game.
 */
export function Editor({ store, sample, status }: Props) {
    const { settings, change } = store
    const [view, setView] = useState<View>("rewards")
    const [count, setCount] = useState(4)
    const [tooltip, setTooltip] = useState(false)
    const [text, setText] = useState(100)
    const [notice, setNotice] = useState("")
    // The order while the player drags a line. It is saved when they let go.
    const [sorting, setSorting] = useState<Order<Field> | null>(null)
    const [kioskSorting, setKioskSorting] = useState<Order<KioskField> | null>(null)

    if (!settings) {
        return <p className="editor">Starting...</p>
    }

    const { bestRule } = settings
    const saved = settings.look
    const look = { ...saved, ...sorting, kiosk: { ...saved.kiosk, lines: kioskSorting?.lines ?? saved.kiosk.lines } }
    const atKiosk = view === "kiosk"
    const size = atKiosk ? Math.min(look.size, KIOSK_LARGEST) : look.size
    const { align, platinum } = arrange(look)
    const panel = look.layout === "panel"
    const { right, down } = look.places[look.layout]
    const gameWidth = status?.area && status.scale ? status.area.width / status.scale : USUAL_WIDTH
    const covered = findCovered(look, count, panelEdge(gameWidth), tooltip)
    const pixels = status?.scale ? (SMALL_TEXT[look.layout] * text * status.scale) / 100 : READABLE
    const warnings = [
        covered.length ? `This covers ${new Intl.ListFormat("en").format(new Set(covered.map(({ name }) => name)))}.` : "",
        pixels < READABLE ? `The small text is only ${Math.floor(pixels)} pixels tall in your game.` : "",
    ]

    /**
     * Change the look.
     *
     * @param part What is different.
     * @param key Says that the change belongs to the one before it.
     */
    function changeLook(part: Partial<Look>, key?: string): void {
        change({ bestRule, look: { ...look, ...part } }, key)
    }

    /**
     * Change what is different at the Ducat Kiosk.
     *
     * @param part What is different.
     * @param key Says that the change belongs to the one before it.
     */
    function changeKiosk(part: Partial<KioskLook>, key?: string): void {
        changeLook({ kiosk: { ...look.kiosk, ...part } }, key)
    }

    /** Go back to the start with everything that this view shows. What only the other view shows stays. */
    function onReset(): void {
        const usual = defaultLook()
        const { size, opacity, cardColor, kiosk } = usual
        changeLook(atKiosk ? { size, opacity, cardColor, kiosk } : { ...usual, kiosk: look.kiosk })
    }

    /** Put sample prices on the game, or say why that does not work. */
    async function onShow(): Promise<void> {
        if (status?.problems.includes("fullscreen")) {
            setNotice(PROBLEMS.fullscreen)
            return
        }
        setNotice("")
        if (!(await sample.show(count))) {
            setNotice("Open Warframe first. This also does not work while a reward screen is open.")
        }
    }

    return (
        <div className="editor">
            <div className="bar">
                <Choice label="Show" options={VIEWS} value={view} onChange={setView} />
                <span className="saved" role="status">
                    {store.saved ? "Saved" : "Not saved yet"}
                </span>
                <button disabled={!store.canUndo} onClick={store.undo}>
                    Undo
                </button>
                <button onClick={onReset}>Reset</button>
                {atKiosk ? (
                    <span className="live">Open the Ducat Kiosk in the game. Changes show there at once.</span>
                ) : (
                    <button className="main" disabled={!status} onClick={() => (sample.showing ? sample.hide() : void onShow())}>
                        {sample.showing ? "Hide in-game" : "Show in-game"}
                    </button>
                )}
            </div>
            {notice && !atKiosk ? (
                <p className="warning" role="alert">
                    {notice}
                </p>
            ) : null}
            {atKiosk ? (
                <KioskPreview look={look} connected={status !== null} />
            ) : (
                <Preview
                    look={look}
                    rule={bestRule}
                    connected={status !== null}
                    count={count}
                    tooltip={tooltip}
                    gameWidth={gameWidth}
                    covered={covered}
                    onMove={(place, key) => changeLook({ places: { ...look.places, [look.layout]: place } }, key)}
                    onFit={setText}
                />
            )}
            {atKiosk ? null : (
                <div className="below">
                    <span>Rewards</span>
                    <Choice label="Rewards" options={COUNTS} value={count} onChange={setCount} />
                    <label>
                        <input type="checkbox" checked={tooltip} onChange={(event) => setTooltip(event.target.checked)} />
                        Game's tooltip
                    </label>
                    <p className="warning" role="status">
                        {warnings.filter(Boolean).join(" ")}
                    </p>
                </div>
            )}
            <div className="controls">
                {atKiosk ? (
                    <section>
                        <h2>Lines</h2>
                        <LineList
                            names={KIOSK_FIELDS}
                            fixed="platinum"
                            lines={look.kiosk.lines}
                            split={look.kiosk.lines.length}
                            divided={false}
                            onSort={setKioskSorting}
                            onChange={({ lines }) => {
                                setKioskSorting(null)
                                changeKiosk({ lines })
                            }}
                        />
                        <p className="hint">The first one is large and bold. Drag a line to move it. Warnings like "few sales" always show.</p>
                        <h2 className="next">Sell list</h2>
                        <div className="line">
                            <label>
                                <input type="checkbox" className="switch" checked={look.kiosk.sellList} onChange={(event) => changeKiosk({ sellList: event.target.checked })} />
                                Prices and platinum total
                            </label>
                        </div>
                        <p className="hint">The warning always shows.</p>
                    </section>
                ) : (
                    <>
                        <section>
                            <h2>Place</h2>
                            <Choice label="Layout" options={LAYOUTS} value={look.layout} onChange={(layout) => changeLook({ layout })} />
                            <p className="hint">
                                Drag the prices, or click them and use the arrow keys.
                                {panel ? "" : ` Now ${down} down, ${right} right.`}
                            </p>
                            <h2>Best pick</h2>
                            <Choice label="Best pick" options={RULES} value={bestRule} onChange={(rule) => change({ ...settings, bestRule: rule })} />
                        </section>
                        <section>
                            <h2>Lines</h2>
                            <LineList
                                names={FIELDS}
                                lines={look.lines}
                                split={look.split}
                                divided={look.layout !== "one_line"}
                                onSort={setSorting}
                                onChange={(order) => {
                                    setSorting(null)
                                    changeLook(order)
                                }}
                            />
                            <p className="hint">Warnings like "few sales" always show.</p>
                        </section>
                    </>
                )}
                <section>
                    <h2>Look</h2>
                    <Slider label="Size" value={size} range={atKiosk ? { ...SIZE, max: KIOSK_LARGEST } : SIZE} step={5} onChange={(size) => changeLook({ size }, "size")} />
                    <Slider label="Background" value={look.opacity} range={OPACITY} step={1} onChange={(opacity) => changeLook({ opacity }, "opacity")} />
                    {atKiosk ? (
                        <div className="row colors wide">
                            Marked parts
                            <Swatches label="the marked parts" colors={MARKS} value={look.kiosk.markColor} onChange={(markColor, key) => changeKiosk({ markColor }, key)} />
                        </div>
                    ) : (
                        <>
                            <div className="row wide">
                                Text
                                <Choice label="Text" options={ALIGNS} value={align} disabled={panel ? ["left", "center", "right"] : []} onChange={(side) => changeLook({ align: side })} />
                            </div>
                            <div className="row wide">
                                Platinum
                                <Choice
                                    label="Platinum"
                                    options={PLATINUM_SIDES}
                                    value={platinum}
                                    disabled={panel ? ["left", "right", "above"] : look.layout === "one_line" ? ["above"] : []}
                                    onChange={(side) => changeLook({ platinum: side })}
                                />
                            </div>
                            <div className="row colors wide">
                                Best card
                                <Swatches label="the best card" colors={SWATCHES} value={look.bestColor} onChange={(bestColor, key) => changeLook({ bestColor }, key)} />
                            </div>
                        </>
                    )}
                    <label className="row colors wide">
                        {atKiosk ? "Labels" : "Other cards"}
                        <input type="color" value={look.cardColor} onChange={(event) => changeLook({ cardColor: event.target.value }, "cardColor")} />
                    </label>
                    <p className="hint">{atKiosk ? "Size, background and label color also change the rewards." : "Size, background and the color of the other cards also change the Ducat Kiosk."}</p>
                </section>
            </div>
        </div>
    )
}
