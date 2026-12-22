// What the setup and the other windows tell each other.

/** The parts of the setup that can be opened: all steps, or only the hotkey. */
export type SetupPart = "all" | "hotkey"

/** Tells the setup which part to show. It carries a `SetupPart`. */
export const SETUP_PART = "setup-part"
/** Tells the editor's window that the player picked a layout in the setup. It carries a `LayoutName`. */
export const PICK_LAYOUT = "pick-layout"
