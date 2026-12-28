import { PhysicalPosition, PhysicalSize } from "@tauri-apps/api/dpi"
import { getCurrentWebviewWindow } from "@tauri-apps/api/webviewWindow"
import { type CSSProperties, useEffect, useEffectEvent, useRef, useState } from "react"
import { flushSync } from "react-dom"
import { postRead, postShown, useEvents, useHotkey } from "../lib/api"
import { describeFailureOnGame } from "../lib/health"
import type { ApiEvent, GameArea, KioskReadEvent, ReadFailedEvent, RewardsReadEvent, SampleEvent } from "../lib/types"
import { KioskOverlay } from "./KioskOverlay"
import { type BestRule, defaultLook, openDocument } from "./look"
import { BELOW_LABELS, CARD_PITCH, CARD_TOP, CARD_WIDTH, coversPick, panelEdge } from "./place"
import { RewardOverlay } from "./RewardOverlay"
import { HIDE_SAMPLE, SAMPLE_MS, makeSample } from "./sample"

/** The widest row of cards. A failed read does not know how many there are. */
const MOST_CARDS = 4
/** A hidden window paints no frames, so waiting for one has to end by itself. */
const FRAME_LIMIT_MS = 100

/** Something to show over the game. */
type Content = RewardsReadEvent | ReadFailedEvent | SampleEvent | KioskReadEvent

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
    const [rule, setRule] = useState<BestRule>("platinum")
    const [pixelRatio, setPixelRatio] = useState(window.devicePixelRatio)
    const hotkey = useHotkey()
    // Goes up with every change, so that a slow step can tell that it is out of date.
    const turn = useRef(0)
    const visible = useRef(false)
    // Where the window was last put. The kiosk sends new labels many times while the game stays where it is.
    const shownArea = useRef<GameArea | null>(null)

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
        shownArea.current = area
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
        shownArea.current = null
        flushSync(() => setContent(null))
        await nextFrame()
        if (mine === turn.current) {
            visible.current = false
            await getCurrentWebviewWindow().hide()
        }
    }

    /**
     * Show something that goes away by itself, unless something newer comes first.
     *
     * @param next What to show.
     * @param area Where the game is.
     * @param stayMs How long it stays.
     */
    async function showBriefly(next: Content, area: GameArea, stayMs: number): Promise<void> {
        if (await show(next, area)) {
            const mine = turn.current
            window.setTimeout(() => mine === turn.current && void hide(), stayMs)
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
            setRule(event.best_rule)
        } else if (event.type === "rewards_read") {
            if (await show(event, event.window)) {
                await postShown(event.screen, coversPick(look, event.cards.length, panelEdge(event.window.width / event.scale)))
            }
        } else if (event.type === "read_failed") {
            // It stays until the reward screen closes or a new try begins.
            if (event.window) {
                await show(event, event.window)
            }
        } else if (event.type === "sample") {
            await showBriefly(event, event.window, SAMPLE_MS)
        } else if (event.type === "kiosk_read") {
            const at = shownArea.current
            const { left, top, width, height } = event.window
            if (visible.current && at && at.left === left && at.top === top && at.width === width && at.height === height) {
                // The window is already in place, so only its content changes. Moving it again would cost a frame or two.
                turn.current++
                flushSync(() => setContent(event))
            } else {
                await show(event, event.window)
            }
        } else if (event.type === "kiosk_hidden" && event.part !== "all") {
            const labels = event.part === "grid" ? { chips: [] } : { sell_list: [], total: null, warning: null }
            flushSync(() => setContent((current) => (current?.type === "kiosk_read" ? { ...current, ...labels } : current)))
        } else if (event.type === "screen_opened" || event.type === "screen_closed" || event.type === "kiosk_closed" || event.type === "kiosk_hidden") {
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
    const onHideSample = useEffectEvent(() => {
        // Real prices that came first have to stay.
        if (content?.type === "sample") {
            void hide()
        }
    })
    useEffect(() => {
        const stops = [getCurrentWebviewWindow().listen("read-now", () => void onHotkey()), getCurrentWebviewWindow().listen(HIDE_SAMPLE, () => onHideSample())]
        // A move to a monitor with another scaling also changes the size in CSS pixels.
        const onResize = () => setPixelRatio(window.devicePixelRatio)
        window.addEventListener("resize", onResize)
        return () => {
            stops.forEach((stop) => void stop.then((unlisten) => unlisten()))
            window.removeEventListener("resize", onResize)
        }
    }, [])

    if (content?.type === "rewards_read" || content?.type === "sample") {
        const { scale, window: area } = content
        const cards = content.type === "sample" ? makeSample(content.count, rule, area.width / 2, area.height / 2 - CARD_TOP * scale, scale) : content.cards
        const priceAgeS = content.type === "sample" ? null : content.price_age_s
        return <RewardOverlay cards={cards} look={look} scale={scale} priceAgeS={priceAgeS} pixelRatio={pixelRatio} rightEdge={panelEdge(area.width / scale)} />
    }
    if (content?.type === "kiosk_read") {
        return <KioskOverlay event={content} look={look} pixelRatio={pixelRatio} />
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
