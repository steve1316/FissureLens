/** Props for Choice. */
interface Props<Value> {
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

/**
 * A row of buttons of which one is on.
 *
 * @param props The options and the chosen one.
 */
export function Choice<Value extends string | number>({ label, options, value, disabled, onChange }: Props<Value>) {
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
