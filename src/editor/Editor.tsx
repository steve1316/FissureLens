import { useState } from "react"
import { PROBLEMS } from "../lib/health"
import type { StatusEvent } from "../lib/types"
import { type Align, type BestRule, type LayoutName, type Look, OPACITY, type PlatinumSide, SIZE, arrange, defaultLook } from "../overlay/look"
import { SMALL_TEXT, findCovered, panelEdge } from "../overlay/place"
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

/** The layouts and their names. */
const LAYOUTS: [LayoutName, string][] = [
    ["stacked", "Stacked"],
    ["one_line", "One line"],
    ["panel", "One panel"],
]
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
/** Props for Choice. */
interface ChoiceProps<Value> {
    /** What is being chosen, for screen readers. */
    label: string
    /** The values and their names. */
    options: [Value, string][]
    /** The chosen value. */
    value: Value
    /** The values that cannot be chosen now. */
    disabled?: Value[]
    /** Called with the new value. */
    onChange: (value: Value) => void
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
 * A row of buttons of which one is on.
 *
 * @param props The options and the chosen one.
 */
function Choice<Value extends string | number>({ label, options, value, disabled, onChange }: ChoiceProps<Value>) {
    return (
        <div className="choice" role="group" aria-label={label}>
            {options.map(([option, name]) => (
                <button key={option} aria-pressed={option === value} disabled={disabled?.includes(option)} onClick={() => option !== value && onChange(option)}>
                    {name}
                </button>
            ))}
        </div>
    )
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
    const [count, setCount] = useState(4)
    const [tooltip, setTooltip] = useState(false)
    const [text, setText] = useState(100)
    const [notice, setNotice] = useState("")
    // The order while the player drags a line. It is saved when they let go.
    const [sorting, setSorting] = useState<Order | null>(null)

    if (!settings) {
        return <p className="editor">Starting...</p>
    }

    const { bestRule } = settings
    const look = sorting ? { ...settings.look, ...sorting } : settings.look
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
                <span className="saved" role="status">
                    {store.saved ? "Saved" : "Not saved yet"}
                </span>
                <button disabled={!store.canUndo} onClick={store.undo}>
                    Undo
                </button>
                <button onClick={() => changeLook(defaultLook())}>Reset</button>
                <button className="main" disabled={!status} onClick={() => (sample.showing ? sample.hide() : void onShow())}>
                    {sample.showing ? "Hide in-game" : "Show in-game"}
                </button>
            </div>
            {notice ? (
                <p className="warning" role="alert">
                    {notice}
                </p>
            ) : null}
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
            <div className="controls">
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
                <section>
                    <h2>Look</h2>
                    <Slider label="Size" value={look.size} range={SIZE} step={5} onChange={(size) => changeLook({ size }, "size")} />
                    <Slider label="Background" value={look.opacity} range={OPACITY} step={1} onChange={(opacity) => changeLook({ opacity }, "opacity")} />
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
                        <span>
                            {SWATCHES.map((color) => (
                                <button
                                    key={color}
                                    style={{ background: color }}
                                    aria-label={`Color ${color}`}
                                    aria-pressed={color === look.bestColor}
                                    onClick={() => color !== look.bestColor && changeLook({ bestColor: color })}
                                />
                            ))}
                            <input type="color" aria-label="Any color for the best card" value={look.bestColor} onChange={(event) => changeLook({ bestColor: event.target.value }, "bestColor")} />
                        </span>
                    </div>
                    <label className="row colors wide">
                        Other cards
                        <input type="color" value={look.cardColor} onChange={(event) => changeLook({ cardColor: event.target.value }, "cardColor")} />
                    </label>
                </section>
            </div>
        </div>
    )
}
