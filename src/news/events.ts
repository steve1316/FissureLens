// What the main window and the What's new window tell each other.

import { invoke } from "@tauri-apps/api/core"
import { emitTo } from "@tauri-apps/api/event"
import type { Version } from "../lib/changelog"

/** What the What's new window shows. */
export interface News {
    /** The versions, newest first. */
    versions: Version[]
    /** Whether it has an Update button. */
    canUpdate: boolean
}

/** Tells the What's new window what to show. It carries a `News`. */
export const NEWS = "news"
/** Tells the main window that the player pressed Update in the What's new window. */
export const START_UPDATE = "start-update"

/**
 * Tell the What's new window what to show.
 *
 * @param news The versions and the button.
 */
export function sendNews(news: News): Promise<void> {
    return emitTo("news", NEWS, news)
}

/**
 * Open the What's new window, or bring it to the front.
 *
 * @param news What it shows. It gets that again, because its page may not have been there the last time.
 */
export async function openNews(news: News): Promise<void> {
    await sendNews(news)
    await invoke("open_window", { label: "news" })
}
