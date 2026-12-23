import { listen } from "@tauri-apps/api/event"
import { useEffect, useEffectEvent } from "react"

/**
 * Do something right before the app ends. The windows are gone by then, and the shell waits half a second, see `quit` in `src-tauri/src/main.rs`.
 *
 * @param onQuit What still has to be done.
 */
export function useQuitting(onQuit: () => void): void {
    const onEvent = useEffectEvent(onQuit)

    useEffect(() => {
        const listening = listen("quitting", () => onEvent())
        return () => void listening.then((stop) => stop())
    }, [])
}
