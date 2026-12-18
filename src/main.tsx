import { createRoot } from "react-dom/client"
import { OverlayWindow } from "./overlay/OverlayWindow"
import { MainWindow } from "./windows/MainWindow"
import "./styles.css"

// Both windows load the same app, and `tauri.conf.json` gives each its own path.
createRoot(document.getElementById("root")!).render(window.location.pathname === "/overlay" ? <OverlayWindow /> : <MainWindow />)
