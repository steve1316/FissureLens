import { expect, test } from "vitest"
import { readKeys, sayKey } from "./hotkey"

/**
 * Press keys.
 *
 * @param code The place of the key.
 * @param keyCode Windows' number for the key.
 * @param held Which of Ctrl, Alt and Shift are down, by their first letter.
 * @param key What the key types.
 * @returns What it means for the hotkey.
 */
function press(code: string, keyCode: number, held = "", key = "") {
    return readKeys({ code, keyCode, key, ctrlKey: held.includes("c"), altKey: held.includes("a"), shiftKey: held.includes("s"), metaKey: held.includes("m") })
}

test("a hotkey has the shell's name", () => {
    expect(press("F8", 119)).toEqual({ key: "F8" })
    expect(press("KeyG", 71, "c")).toEqual({ key: "Ctrl+G" })
    expect(press("Digit1", 49, "cas")).toEqual({ key: "Ctrl+Alt+Shift+1" })
    expect(press("Home", 36)).toEqual({ key: "Home" })
    expect(press("Backquote", 192, "", "`")).toEqual({ key: "`" })
    expect(press("Backquote", 192, "c", "`")).toEqual({ key: "Ctrl+`" })
})

test("the letter on the key counts, and not its place", () => {
    // A French keyboard has A where an American one has Q.
    expect(press("KeyQ", 65, "c")).toEqual({ key: "Ctrl+A" })
    // A German and a Russian one have a letter with the number of the ` key. The Russian one is even at the same place.
    expect(press("Semicolon", 192, "c", "\u00f6")).toHaveProperty("problem")
    expect(press("Backquote", 192, "", "\u0451")).toHaveProperty("problem")
})

test("keys that would get in the way are refused with a reason", () => {
    for (const [code, keyCode, held, reason] of [
        ["KeyG", 71, "", "Add Ctrl or Alt"],
        ["KeyG", 71, "s", "Add Ctrl or Alt"],
        ["Digit1", 49, "", "Add Ctrl or Alt"],
        ["F12", 123, "", "does not work here"],
        ["Enter", 13, "c", "does not work here"],
        ["F4", 115, "a", "closes programs"],
    ] as const) {
        expect(press(code, keyCode, held)).toEqual({ problem: expect.stringContaining(reason) })
    }
})

test("keys like Ctrl alone mean that more is coming", () => {
    expect(press("ControlLeft", 17, "c")).toBeNull()
    expect(press("KeyG", 71, "m")).toBeNull()
})

test("the ` key is easy to see in a sentence", () => {
    expect([sayKey("`"), sayKey("Ctrl+F8")]).toEqual(["the ` key", "Ctrl+F8"])
})
