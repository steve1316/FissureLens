// Sample prices on the real game.

import { emitTo } from "@tauri-apps/api/event"
import { useRef, useState } from "react"
import { postSample } from "../lib/api"
import type { ApiEvent } from "../lib/types"
import { HIDE_SAMPLE, SAMPLE_MS } from "../overlay/sample"

/** The sample prices and how to change them. */
export interface SampleControl {
    /** Whether they are on the game right now. */
    showing: boolean
    /** Put them on the game. It takes how many rewards to show, and returns whether that worked. */
    show: (count: number) => Promise<boolean>
    /** Take them away before their time is up. */
    hide: () => void
    /** Has to get every event from the sidecar, because real rewards replace the samples. */
    receive: (event: ApiEvent) => void
}

/**
 * Put sample prices on the game and take them away. The overlay also takes them away by itself after a while.
 *
 * @returns The state and the actions.
 */
export function useSample(): SampleControl {
    const [showing, setShowing] = useState(false)
    // Runs out together with the samples.
    const timer = useRef<number | undefined>(undefined)

    /** Remember that the samples are gone. */
    function end(): void {
        window.clearTimeout(timer.current)
        setShowing(false)
    }

    /**
     * Put the samples on the game.
     *
     * @param count How many rewards to show.
     * @returns Whether they are on the game.
     */
    async function show(count: number): Promise<boolean> {
        const shown = await postSample(count)
        if (shown) {
            window.clearTimeout(timer.current)
            timer.current = window.setTimeout(end, SAMPLE_MS)
            setShowing(true)
        }
        return shown
    }

    /** Take the samples away. */
    function hide(): void {
        end()
        void emitTo("overlay", HIDE_SAMPLE)
    }

    /**
     * Notice when the overlay shows something else.
     *
     * @param event The event.
     */
    function receive(event: ApiEvent): void {
        if (event.type === "screen_opened" || event.type === "rewards_read" || event.type === "read_failed") {
            end()
        }
    }

    return { showing, show, hide, receive }
}
