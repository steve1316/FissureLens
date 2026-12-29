import { spellKeys } from "../lib/hotkey"

/** Props for Keys. */
interface KeysProps {
    /** The hotkey's name, such as `Ctrl+F8`. */
    name: string
}

/**
 * The hotkey as it stands in its box. A ` alone is moved down, because it is drawn at the top of its line and looks misplaced there.
 *
 * @param props The hotkey's name.
 */
export function Keys({ name }: KeysProps) {
    return <span className={name === "`" ? "tick" : undefined}>{spellKeys(name)}</span>
}
