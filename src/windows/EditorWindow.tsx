import { getCurrentWindow } from "@tauri-apps/api/window"
import { useEffect, useEffectEvent } from "react"
import { Editor } from "../editor/Editor"
import { useSample } from "../editor/useSample"
import { useSettings } from "../editor/useSettings"
import { useHealth } from "../lib/api"
import type { ApiEvent } from "../lib/types"
import type { LayoutName } from "../overlay/look"
import { PICK_LAYOUT } from "../setup/events"
import { Frame } from "./Frame"

/**
 * The editor's window. It is made hidden when the app starts, so that it opens at once with everything in it. After that it only hides, so closing it
 * loses no change and no undo step. It also makes the changes of the setup, because only one window may write the look.
 */
export function EditorWindow() {
    const { link, status } = useHealth(onEvent)
    const connected = link === "up"
    const store = useSettings(connected)
    const sample = useSample()

    /**
     * Handle an event from the sidecar.
     *
     * @param event The event.
     */
    function onEvent(event: ApiEvent): void {
        sample.receive(event)
        if (event.type === "settings") {
            store.receive(event)
        }
    }

    /**
     * Change to the layout that the player picked in the setup.
     *
     * @param layout The layout.
     */
    const onPick = useEffectEvent((layout: LayoutName) => {
        if (store.settings) {
            store.change({ ...store.settings, look: { ...store.settings.look, layout } })
        }
    })

    useEffect(() => {
        const listening = getCurrentWindow().listen<LayoutName>(PICK_LAYOUT, (event) => onPick(event.payload))
        return () => void listening.then((stop) => stop())
    }, [])

    return (
        <Frame title="Overlay">
            <Editor store={store} sample={sample} status={connected ? status : null} />
        </Frame>
    )
}
