// The connection to the Python sidecar.

import { getVersion } from "@tauri-apps/api/app"
import { invoke } from "@tauri-apps/api/core"
import { useEffect, useEffectEvent, useState } from "react"
import { type BestRule, type Look, makeDocument } from "../overlay/look"
import type { Health } from "./health"
import type { ApiEvent, StatusEvent } from "./types"

/** How long to wait before connecting again. The sidecar needs a few seconds to start. */
const RETRY_MS = 1000
/** After this many tries in a row, the sidecar is not just starting. */
const PATIENT_TRIES = 40

/** The connection to the sidecar: up, not there yet, not answering, or gone because it stopped too often. */
export type Link = "up" | "starting" | "silent" | "gone"

/** Where the sidecar listens. */
interface Api {
    /** Its port on this PC. */
    port: number
    /** The secret that it expects from us. */
    token: string
}

/** The key that reads the screen. */
export interface Hotkey {
    /** Its name, such as `Ctrl+F8`. */
    key: string
    /** Whether it is ours. It is not when another program uses it. */
    works: boolean
}

/** Everything that the player can change. */
export interface AppSettings {
    /** What makes a reward the best one. */
    bestRule: BestRule
    /** How the prices look. */
    look: Look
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
 * Send a request to the sidecar.
 *
 * @param path The endpoint.
 * @param body What to send along, if anything.
 * @returns The answer, or null when it failed. A lost connection already shows everywhere it matters.
 */
async function post(path: string, body?: object): Promise<Response | null> {
    const { port, token } = await getApi()
    const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }
    const answer = await fetch(`http://127.0.0.1:${port}${path}`, { method: "POST", headers, body: body && JSON.stringify(body) }).catch(() => null)
    return answer?.ok ? answer : null
}

/** Ask for the reward screen to be read now. */
export async function postRead(): Promise<void> {
    await post("/read")
}

/** Ask for every price to be downloaded again. The status says how far that is. */
export async function postRefresh(): Promise<void> {
    await post("/refresh")
}

/**
 * Report that prices are visible, so the log can tell how long the player waited.
 *
 * @param screen The screen's number.
 * @param coversPick Whether they lie over the corners that mark the pick, which the history then cannot see.
 */
export async function postShown(screen: number, coversPick: boolean): Promise<void> {
    await post("/shown", { screen, covers_pick: coversPick })
}

/**
 * Save what the player chose. The sidecar then tells every window.
 *
 * @param settings All settings.
 * @returns Whether they are saved.
 */
export async function postSettings({ bestRule, look }: AppSettings): Promise<boolean> {
    return (await post("/settings", { best_rule: bestRule, overlay: makeDocument(look) })) !== null
}

/**
 * Put sample prices on the game.
 *
 * @param count How many rewards to show.
 * @returns Whether they are on the game.
 */
export async function postSample(count: number): Promise<boolean> {
    const answer = await post("/sample", { count })
    return answer !== null && Boolean(await answer.json())
}

/**
 * Get the address of one of the preview's pictures.
 *
 * @param name Its name in `api/pictures.py`.
 * @returns The address for an `<img>`.
 */
export async function getPictureUrl(name: string): Promise<string> {
    const { port, token } = await getApi()
    return `http://127.0.0.1:${port}/pictures/${name}?token=${token}`
}

/**
 * Listen to the sidecar for as long as the component lives, and connect again after every drop.
 *
 * @param onEvent Called for every event.
 * @returns How the connection is right now.
 */
export function useEvents(onEvent: (event: ApiEvent) => void): Link {
    const [link, setLink] = useState<Link>("starting")
    const handle = useEffectEvent(onEvent)

    useEffect(() => {
        let socket: WebSocket | undefined
        let timer: number | undefined
        let stopped = false
        let tries = 0

        /** Plan the next try. The shell never starts a sidecar again that it has given up, so there is none then. */
        async function planRetry(): Promise<void> {
            const gone = await invoke<boolean>("has_given_up").catch(() => false)
            if (stopped) {
                return
            }
            if (gone) {
                setLink("gone")
            } else {
                timer = window.setTimeout(connect, RETRY_MS)
            }
        }

        /** Open the WebSocket, and plan the next try for when it closes. */
        async function connect(): Promise<void> {
            const { port, token } = await getApi()
            if (stopped) {
                return
            }
            socket = new WebSocket(`ws://127.0.0.1:${port}/ws?token=${token}`)
            socket.onopen = () => {
                tries = 0
                setLink("up")
            }
            socket.onmessage = (message: MessageEvent<string>) => handle(JSON.parse(message.data) as ApiEvent)
            socket.onclose = () => {
                if (!stopped) {
                    tries += 1
                    setLink(tries > PATIENT_TRIES ? "silent" : "starting")
                    void planRetry()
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

    return link
}

/**
 * Ask the shell for the key that reads the screen.
 *
 * @returns The key, or null before the answer is there.
 */
export function useHotkey(): Hotkey | null {
    const [hotkey, setHotkey] = useState<Hotkey | null>(null)

    useEffect(() => {
        void invoke<Hotkey>("get_hotkey").then(setHotkey)
    }, [])

    return hotkey
}

/**
 * Ask for the app's version once.
 *
 * @returns The version, or an empty text before the answer is there.
 */
export function useVersion(): string {
    const [version, setVersion] = useState("")

    useEffect(() => {
        void getVersion().then(setVersion)
    }, [])

    return version
}

/**
 * Keep up with how things are.
 *
 * @param onEvent Also gets every event.
 * @returns What the messages are made from.
 */
export function useHealth(onEvent?: (event: ApiEvent) => void): Health {
    const [status, setStatus] = useState<StatusEvent | null>(null)
    const hotkey = useHotkey()
    const link = useEvents((event) => {
        if (event.type === "status") {
            setStatus(event)
        }
        onEvent?.(event)
    })

    return { link, status, hotkey }
}
