import { Editor } from "../editor/Editor"
import { useSample } from "../editor/useSample"
import { useSettings } from "../editor/useSettings"
import { useHealth } from "../lib/api"
import type { ApiEvent } from "../lib/types"
import { Frame } from "./Frame"

/**
 * The editor's window. It is made hidden when the app starts, so that it opens at once with everything in it. After that it only hides, so closing it
 * loses no change and no undo step.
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

    return (
        <Frame title="Overlay">
            <Editor store={store} sample={sample} status={connected ? status : null} />
        </Frame>
    )
}
