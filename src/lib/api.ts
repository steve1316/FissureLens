// The connection to the Python sidecar.

import { invoke } from "@tauri-apps/api/core"
import { useEffect, useEffectEvent, useState } from "react"
import type { ApiEvent } from "./types"

/** How long to wait before connecting again. The sidecar needs a few seconds to start. */
const RETRY_MS = 1000

/** Where the sidecar listens. */
interface Api {
    /** Its port on this PC. */
    port: number
    /** The secret that it expects from us. */
    token: string
}

/** Asked once, because both stay the same for the whole run. */
let api: Promise<Api> | undefined

/**
 * Get the sidecar's address.
 *
 * @returns The port and token.
 */
function getApi(): Promise<Api> {
    return (api ??= invoke<Api>("get_api"))
}

/**
 * Send a request to the sidecar. A failure is ignored, because a lost connection already shows everywhere it matters.
 *
 * @param path The endpoint.
 * @param body What to send along, if anything.
 */
async function post(path: string, body?: object): Promise<void> {
    const { port, token } = await getApi()
    const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }
    await fetch(`http://127.0.0.1:${port}${path}`, { method: "POST", headers, body: body && JSON.stringify(body) }).catch(() => undefined)
}

/**
 * Ask for the reward screen to be read now.
 *
 * @returns When the sidecar has the request.
 */
export const postRead = (): Promise<void> => post("/read")

/**
 * Report that prices are visible, so the log can tell how long the player waited.
 *
 * @param screen The screen's number.
 * @returns When the sidecar has the report.
 */
export const postShown = (screen: number): Promise<void> => post("/shown", { screen })

/**
 * Listen to the sidecar for as long as the component lives, and connect again after every drop.
 *
 * @param onEvent Called for every event.
 * @returns Whether there is a connection right now.
 */
export function useEvents(onEvent: (event: ApiEvent) => void): boolean {
    const [connected, setConnected] = useState(false)
    const handle = useEffectEvent(onEvent)

    useEffect(() => {
        let socket: WebSocket | undefined
        let timer: number | undefined
        let stopped = false

        /** Open the WebSocket, and plan the next try for when it closes. */
        async function connect(): Promise<void> {
            const { port, token } = await getApi()
            if (stopped) {
                return
            }
            socket = new WebSocket(`ws://127.0.0.1:${port}/ws?token=${token}`)
            socket.onopen = () => setConnected(true)
            socket.onmessage = (message: MessageEvent<string>) => handle(JSON.parse(message.data) as ApiEvent)
            socket.onclose = () => {
                setConnected(false)
                if (!stopped) {
                    timer = window.setTimeout(connect, RETRY_MS)
                }
            }
        }

        void connect()
        return () => {
            stopped = true
            window.clearTimeout(timer)
            socket?.close()
        }
    }, [])

    return connected
}
