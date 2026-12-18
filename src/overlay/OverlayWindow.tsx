import { PhysicalPosition, PhysicalSize } from "@tauri-apps/api/dpi"
import { getCurrentWebviewWindow } from "@tauri-apps/api/webviewWindow"
import { type CSSProperties, useEffect, useEffectEvent, useRef, useState } from "react"
import { flushSync } from "react-dom"
import { postRead, postShown, useEvents, useHotkey } from "../lib/api"
import { describeFailureOnGame } from "../lib/health"
import type { ApiEvent, GameArea, ReadFailedEvent, RewardsReadEvent } from "../lib/types"
import { defaultLook, openDocument } from "./look"
import { BELOW_LABELS, CARD_PITCH, CARD_TOP, CARD_WIDTH, panelEdge } from "./place"
import { RewardOverlay } from "./RewardOverlay"

/** The widest row of cards. A failed read does not know how many there are. */
const MOST_CARDS = 4
/** A hidden window paints no frames, so waiting for one has to end by itself. */
const FRAME_LIMIT_MS = 100

/** Something to show over the game. */
type Content = RewardsReadEvent | ReadFailedEvent

/**
 * Wait until what was just drawn is on screen.
 *
 * @returns After the next painted frame, or after a moment if there is none.
 */
function nextFrame(): Promise<void> {
    return new Promise((resolve) => {
        // The first callback runs before the paint, the second after it.
        requestAnimationFrame(() => requestAnimationFrame(() => resolve()))
        window.setTimeout(resolve, FRAME_LIMIT_MS)
    })
}

/**
 * The window that lies over the game. It is hidden, moved and shown from here, and lets every click through.
 */
export function OverlayWindow() {
    const [content, setContent] = useState<Content | null>(null)
    const [look, setLook] = useState(defaultLook)
    const [pixelRatio, setPixelRatio] = useState(window.devicePixelRatio)
    const hotkey = useHotkey()
    // Goes up with every change, so that a slow step can tell that it is out of date.
    const turn = useRef(0)
    const visible = useRef(false)

    /**
     * Lie over the game and show something.
     *
     * @param next What to show.
     * @param area Where the game is.
     * @returns Whether it is on screen. It is not when something newer came first.
     */
    async function show(next: Content, area: GameArea): Promise<boolean> {
        const mine = ++turn.current
        const overlay = getCurrentWebviewWindow()
        // Position first. Another monitor can have another scaling, which would change the size again.
        await overlay.setPosition(new PhysicalPosition(area.left, area.top))
        await overlay.setSize(new PhysicalSize(area.width, area.height))
        if (mine !== turn.current) {
            return false
        }
        visible.current = true
        flushSync(() => setContent(next))
        await overlay.show()
        await nextFrame()
        return mine === turn.current
    }

    /** Take everything away. The window is emptied before it hides, or the next one would start with old prices. */
    async function hide(): Promise<void> {
        const mine = ++turn.current
        if (!visible.current) {
            return
        }
        flushSync(() => setContent(null))
        await nextFrame()
        if (mine === turn.current) {
            visible.current = false
            await getCurrentWebviewWindow().hide()
        }
    }

    /**
     * Handle an event from the sidecar.
     *
     * @param event The event.
     */
    async function onEvent(event: ApiEvent): Promise<void> {
        if (event.type === "settings") {
            setLook(openDocument(event.overlay) ?? defaultLook())
        } else if (event.type === "rewards_read") {
            if (await show(event, event.window)) {
                await postShown(event.screen)
            }
        } else if (event.type === "read_failed") {
            // It stays until the reward screen closes or a new try begins.
            if (event.window) {
                await show(event, event.window)
            }
        } else if (event.type === "screen_opened" || event.type === "screen_closed") {
            await hide()
        }
    }

    const connected = useEvents((event) => void onEvent(event)) === "up"

    const onLost = useEffectEvent(() => void hide())
    useEffect(() => {
        if (!connected) {
            onLost()
        }
    }, [connected])

    const onHotkey = useEffectEvent(async () => {
        await hide()
        await postRead()
    })
    useEffect(() => {
        const stop = getCurrentWebviewWindow().listen("read-now", () => void onHotkey())
        // A move to a monitor with another scaling also changes the size in CSS pixels.
        const onResize = () => setPixelRatio(window.devicePixelRatio)
        window.addEventListener("resize", onResize)
        return () => {
            void stop.then((unlisten) => unlisten())
            window.removeEventListener("resize", onResize)
        }
    }, [])

    if (content?.type === "rewards_read") {
        const { cards, scale, window: area, price_age_s: priceAgeS } = content
        return <RewardOverlay cards={cards} look={look} scale={scale} priceAgeS={priceAgeS} pixelRatio={pixelRatio} rightEdge={panelEdge(area.width / scale)} />
    }
    if (content?.scale) {
        const style = {
            "--unit": `${content.scale / pixelRatio}px`,
            "--above": CARD_TOP - BELOW_LABELS,
            "--wide": MOST_CARDS * CARD_PITCH - (CARD_PITCH - CARD_WIDTH),
        } as CSSProperties
        return (
            <div className="overlay" style={style}>
                <div className="failed">{describeFailureOnGame(content.reason, hotkey)}</div>
            </div>
        )
    }
    return null
}
