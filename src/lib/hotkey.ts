// Turns a key press into a hotkey's name, such as `Ctrl+F8`. The shell understands these names.

import type { Hotkey } from "./api"

/** What a key press means for the hotkey: a key to use, or a sentence that says why not. */
export type Pressed = { key: string } | { problem: string }

/** The parts of a key press that decide the hotkey. */
export type KeyPress = Pick<KeyboardEvent, "code" | "keyCode" | "key" | "ctrlKey" | "altKey" | "shiftKey" | "metaKey">

/** The other keys that the player can use, by Windows' number for them. */
const OTHER_KEYS: Record<number, string> = { 33: "PageUp", 34: "PageDown", 35: "End", 36: "Home", 45: "Insert" }

/**
 * Name a key the way the shell does. It goes by Windows' number for the key, because Windows also registers the hotkey by that number. `code` would
 * name the key at the same place of an American keyboard, which is another letter on a French one.
 *
 * @param press The key press.
 * @returns Such as `F8`, or undefined for a key that cannot be used.
 */
function nameKey({ keyCode, key }: KeyPress): string | undefined {
    // The numbers of letters and digits are their characters.
    if ((keyCode >= 65 && keyCode <= 90) || (keyCode >= 48 && keyCode <= 57)) {
        return String.fromCharCode(keyCode)
    }
    // F1 to F24. Windows keeps F12 for debuggers.
    if (keyCode >= 112 && keyCode <= 135 && keyCode !== 123) {
        return `F${keyCode - 111}`
    }
    // On many keyboards this number belongs to a letter or a quote. `Dead` is a ` that waits for the next letter.
    if (keyCode === 192 && ["`", "~", "Dead"].includes(key)) {
        return "`"
    }
    return OTHER_KEYS[keyCode]
}

/**
 * Work out which hotkey the player pressed.
 *
 * @param press The key press.
 * @returns The hotkey or what is wrong with it. Null while only keys like Ctrl are down, which means that more is coming.
 */
export function readKeys(press: KeyPress): Pressed | null {
    const { code, ctrlKey, altKey, shiftKey, metaKey } = press
    if (metaKey || /^(Control|Alt|Shift|Meta)/.test(code)) {
        return null
    }
    const name = nameKey(press)
    if (!name) {
        return { problem: "That key does not work here. Use a letter, a digit, the ` key or an F key other than F12." }
    }
    if (/^[A-Z0-9]$/.test(name) && !ctrlKey && !altKey) {
        return { problem: "Add Ctrl or Alt, or use an F key. Otherwise typing in the game would set it off." }
    }
    if (name === "F4" && altKey) {
        return { problem: "Windows closes programs with Alt + F4. Try other keys." }
    }
    return { key: [ctrlKey && "Ctrl", altKey && "Alt", shiftKey && "Shift", name].filter(Boolean).join("+") }
}

/**
 * Name a hotkey inside a sentence. The ` alone would look like a stray mark there.
 *
 * @param key Such as `Ctrl+F8`.
 * @returns The same, or `the ` key`.
 */
export function sayKey(key: string): string {
    return key === "`" ? "the ` key" : key
}

/**
 * Say what the hotkey does, or why it does nothing.
 *
 * @param hotkey The hotkey.
 * @returns One sentence.
 */
export function describeHotkey({ key, works }: Hotkey): string {
    return works ? `Press ${sayKey(key)} to read the screen at once.` : `Another program uses ${sayKey(key)}, so it does not work here.`
}

/**
 * Write a hotkey with room between its keys.
 *
 * @param key Such as `Ctrl+F8`.
 * @returns Such as `Ctrl + F8`.
 */
export function spellKeys(key: string): string {
    return key.replaceAll("+", " + ")
}
