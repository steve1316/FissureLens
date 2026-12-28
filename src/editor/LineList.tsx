import { type KeyboardEvent, type PointerEvent, useRef, useState } from "react"

/** How far each key moves a line. */
const KEYS: Record<string, number> = { ArrowUp: -1, ArrowDown: 1 }

/** One line and whether it shows. */
interface Entry<Name extends string> {
    /** Which line. */
    field: Name
    /** Whether it shows. */
    on: boolean
}

/** The lines and how they are split into columns. */
export interface Order<Name extends string> {
    /** Every line once, in the order they show. */
    lines: Entry<Name>[]
    /** How many of them stand in the first column. */
    split: number
}

/** A line on the move. */
interface Held<Name extends string> {
    /** Which line. */
    field: Name
    /** The order from before. */
    start: Order<Name>
}

/** Props for LineList. */
interface Props<Name extends string> extends Order<Name> {
    /** What each line is called. */
    names: Record<Name, string>
    /** A line that always shows, so it has no switch. */
    fixed?: Name
    /** Whether the layout has columns. Without them there is no divider, and the split stays as it is. */
    divided: boolean
    /** Called while the player drags, and with null when they give up. */
    onSort: (order: Order<Name> | null) => void
    /** Called when something has changed for good. */
    onChange: (order: Order<Name>) => void
}

/**
 * The lines with a switch and a grip each. The player drags a grip, or moves it with the up and down keys.
 *
 * @param props The lines, the split and whether there are columns.
 */
export function LineList<Name extends string>({ names, fixed, lines, split, divided, onSort, onChange }: Props<Name>) {
    const list = useRef<HTMLDivElement>(null)
    const [held, setHeld] = useState<Held<Name> | null>(null)
    // A row is a line, or null for the divider above the second column.
    const rows: (Entry<Name> | null)[] = divided ? [...lines.slice(0, split), null, ...lines.slice(split)] : lines

    /**
     * Move a line to another row.
     *
     * @param field The line.
     * @param to The new row, starting at 0.
     * @returns The new order, or null when that changes nothing.
     */
    function move(field: Name, to: number): Order<Name> | null {
        const from = rows.findIndex((row) => row?.field === field)
        if (to === from || to < 0 || to >= rows.length) {
            return null
        }
        const next = rows.toSpliced(from, 1).toSpliced(to, 0, rows[from])
        return { lines: next.filter((row) => row !== null), split: divided ? next.indexOf(null) : split }
    }

    /**
     * Take hold of a line. The list gets the pointer, because the line itself changes its place in the page.
     *
     * @param event The press.
     * @param field The line.
     */
    function onPointerDown(event: PointerEvent, field: Name): void {
        if (event.button === 0) {
            list.current!.setPointerCapture(event.pointerId)
            setHeld({ field, start: { lines, split } })
        }
    }

    /**
     * Put the held line where the pointer is.
     *
     * @param event The move.
     */
    function onPointerMove(event: PointerEvent): void {
        if (held) {
            const others = [...list.current!.children].filter((_, index) => index < rows.length && rows[index]?.field !== held.field)
            const above = others.filter((row) => {
                const { top, height } = row.getBoundingClientRect()
                return event.clientY > top + height / 2
            })
            const order = move(held.field, above.length)
            if (order) {
                onSort(order)
            }
        }
    }

    /** Let go and go back to the order from before. */
    function onCancel(): void {
        setHeld(null)
        onSort(null)
    }

    /** Let go and keep the order. */
    function onPointerUp(): void {
        if (held && (split !== held.start.split || lines.some((line, index) => line !== held.start.lines[index]))) {
            setHeld(null)
            onChange({ lines, split })
        } else {
            onCancel()
        }
    }

    /**
     * Move a line with the keys, or stop dragging with Escape.
     *
     * @param event The key.
     * @param field The line.
     */
    function onKeyDown(event: KeyboardEvent, field: Name): void {
        const step = KEYS[event.key]
        if (event.key === "Escape") {
            onCancel()
        } else if (step && !held) {
            event.preventDefault()
            const order = move(field, rows.findIndex((row) => row?.field === field) + step)
            if (order) {
                onChange(order)
            }
        }
    }

    return (
        <div ref={list} className="sorted" onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onCancel}>
            {rows.map((row) =>
                row ? (
                    <div key={row.field} className={row.field === held?.field ? "line held" : "line"}>
                        <button
                            className="grip"
                            aria-label={`Move ${names[row.field]}. Drag it, or use the up and down keys.`}
                            onPointerDown={(event) => onPointerDown(event, row.field)}
                            onKeyDown={(event) => onKeyDown(event, row.field)}
                        >
                            ⠿
                        </button>
                        <label>
                            {row.field === fixed ? (
                                <span className="always">always</span>
                            ) : (
                                <input
                                    type="checkbox"
                                    className="switch"
                                    checked={row.on}
                                    onChange={() => onChange({ lines: lines.map((line) => (line === row ? { ...line, on: !line.on } : line)), split })}
                                />
                            )}
                            {names[row.field]}
                        </label>
                    </div>
                ) : (
                    <div key="divider" className="divider">
                        Second column
                    </div>
                ),
            )}
            {divided && split === lines.length ? <div className="empty">Drag a line here for two columns.</div> : null}
        </div>
    )
}
