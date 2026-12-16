import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

export default defineConfig({
    plugins: [react()],
    // Keep Rust's messages on screen.
    clearScreen: false,
    // `tauri.conf.json` and `api/server.py` expect exactly this address.
    server: { port: 1420, strictPort: true, watch: { ignored: ["**/src-tauri/**", "**/.venv/**", "**/.superpowers/**", "**/api/**"] } },
})
