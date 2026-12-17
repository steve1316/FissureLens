import { Editor } from "../editor/Editor"
import { useSettings } from "../editor/useSettings"
import { useHealth } from "../lib/api"
import { Frame } from "./Frame"

/**
 * The editor's window. It is made hidden when the app starts, so that it opens at once with everything in it. After that it only hides, so closing it
 * loses no change and no undo step.
 */
export function EditorWindow() {
    const { link, status } = useHealth((event) => {
        if (event.type === "settings") {
            store.receive(event)
        }
    })
    const connected = link === "up"
    const store = useSettings(connected)

    return (
        <Frame title="Overlay">
            <Editor store={store} status={connected ? status : null} />
        </Frame>
    )
}
