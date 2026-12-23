import type { ComponentType } from "react"
import { createRoot } from "react-dom/client"
import { HistoryWindow } from "./history/HistoryWindow"
import { OverlayWindow } from "./overlay/OverlayWindow"
import { SettingsWindow } from "./settings/SettingsWindow"
import { SetupWindow } from "./setup/SetupWindow"
import { EditorWindow } from "./windows/EditorWindow"
import { MainWindow } from "./windows/MainWindow"
import { NewsWindow } from "./windows/NewsWindow"
import "./styles.css"

/** Every window loads the same app, and `tauri.conf.json` gives each its own path. */
const WINDOWS: Record<string, ComponentType> = {
    "/overlay": OverlayWindow,
    "/editor": EditorWindow,
    "/history": HistoryWindow,
    "/setup": SetupWindow,
    "/settings": SettingsWindow,
    "/news": NewsWindow,
}

const Page = WINDOWS[window.location.pathname] ?? MainWindow
createRoot(document.getElementById("root")!).render(<Page />)
