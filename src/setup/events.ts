// What the setup and the other windows tell each other.

import { invoke } from "@tauri-apps/api/core"
import { emitTo } from "@tauri-apps/api/event"

/** The parts of the setup that can be opened: all steps, or only the hotkey. */
export type SetupPart = "all" | "hotkey"

/** Tells the setup which part to show. It carries a `SetupPart`. */
export const SETUP_PART = "setup-part"
/** Tells the editor's window that the player picked a layout in the setup. It carries a `LayoutName`. */
export const PICK_LAYOUT = "pick-layout"

/**
 * Open the setup, or bring it to the front.
 *
 * @param part What it should show.
 */
export async function openSetup(part: SetupPart): Promise<void> {
    await emitTo("setup", SETUP_PART, part)
    await invoke("open_window", { label: "setup" })
}
