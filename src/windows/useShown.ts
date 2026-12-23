import { invoke } from "@tauri-apps/api/core"
import { Window, getCurrentWindow } from "@tauri-apps/api/window"
import { useEffect, useState } from "react"

/**
 * Keep up with whether one of the windows behind the main window's buttons is open. The shell says so every time it opens or closes one.
 *
 * @param label The window's name in `tauri.conf.json`.
 * @returns Whether it is open.
 */
export function useShown(label: string): boolean {
    const [shown, setShown] = useState(false)

    useEffect(() => {
        let told = false
        const listening = getCurrentWindow().listen<boolean>(`${label}-shown`, (event) => {
            told = true
            setShown(event.payload)
        })

        /** Ask once, because the window can be open before this page listens. What the shell said in the meantime is newer than the answer. */
        async function ask(): Promise<void> {
            await listening
            const visible = await (await Window.getByLabel(label))?.isVisible()
            if (!told && visible !== undefined) {
                setShown(visible)
            }
        }

        void ask()
        return () => void listening.then((stop) => stop())
    }, [label])

    return shown
}

/**
 * Make a button open one of the other windows and close it again. The player can also close that window with its own button, so the shell says when
 * it is open.
 *
 * @param label The window's name in `tauri.conf.json`.
 * @returns What the button needs.
 */
export function useToggle(label: string) {
    return { "aria-pressed": useShown(label), onClick: () => void invoke("toggle_window", { label }) }
}
