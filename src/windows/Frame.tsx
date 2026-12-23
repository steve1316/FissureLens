import { invoke } from "@tauri-apps/api/core"
import { LogicalSize, PhysicalPosition } from "@tauri-apps/api/dpi"
import { currentMonitor, getCurrentWindow } from "@tauri-apps/api/window"
import { type PointerEvent, type ReactNode, useEffect, useRef, useState } from "react"
import icon from "../../assets/icon/icon-small.svg?no-inline"
import "./windows.css"

/** How narrow the player can make a window that follows its content. */
const NARROWEST = 454
/** Where the page keeps the width between launches. It is needed before the sidecar is up, so it is not one of the sidecar's settings. */
const WIDTH_KEY = "window-width"
/** Where the main window goes when it is minimized, `taskbar` or `tray`. The page keeps a copy, because it needs it before the settings arrive. */
export const MINIMIZE_KEY = "minimize-to"

/** Sets the size of a window that follows its content. */
interface Sizer {
    /** Give the window the width of the last time, then show it. */
    open: () => Promise<void>
    /** Make the window as tall as its content. */
    fitHeight: (height: number) => Promise<void>
    /** Make the window as wide as the player wants it. */
    setWidth: (width: number) => Promise<void>
    /** Remember the width for the next launch. */
    keepWidth: () => void
}

/** Props for Frame. */
interface Props {
    /** What the title bar says. */
    title: string
    /** The app's version, where it should show. */
    version?: string
    /** Whether the window is always as tall as its content. */
    fit?: boolean
    /** Whether the player can change the width of a window that fits its content. The page then remembers it, and shows the window once it has it. */
    stretch?: boolean
    /** More buttons for the title bar, before Minimize. */
    tools?: ReactNode
    /** What is in the window. */
    children: ReactNode
}

/**
 * Make the sizer of a window that is as tall as its content. The window never grows past the taskbar: it moves up for
 * as long as it has to, and back down when it is small again, unless the player has moved it since.
 *
 * @param stretch Whether the player can change its width.
 * @returns The sizer.
 */
function makeSizer(stretch: boolean): Sizer {
    const own = getCurrentWindow()
    // The size that we want. The page only hears about its real size a moment later.
    const kept = stretch ? Number(localStorage.getItem(WIDTH_KEY)) : 0
    const wanted = { width: Math.max(NARROWEST, kept || window.innerWidth), height: window.innerHeight }
    /** Where the window stood before it had to move up, and where it went. */
    let moved: { from: number; to: number } | null = null

    /**
     * Change the width, the height or both.
     *
     * @param part What is different.
     */
    function resize(part: Partial<typeof wanted>): Promise<void> {
        Object.assign(wanted, part)
        return own.setSize(new LogicalSize(wanted.width, wanted.height))
    }

    /** Give the window the width of the last time, then show it. The monitor may be a smaller one now, so it has to fit that. */
    async function open(): Promise<void> {
        try {
            const monitor = await currentMonitor()
            if (monitor) {
                const { position, size } = monitor.workArea
                await resize({ width: Math.min(wanted.width, Math.floor(size.width / monitor.scaleFactor)) })
                const { x, y } = await own.outerPosition()
                const last = position.x + size.width - Math.ceil(wanted.width * monitor.scaleFactor)
                if (x > last) {
                    await own.setPosition(new PhysicalPosition(last, y))
                }
            }
        } finally {
            // Whatever went wrong, a window that never shows is worse than one with the wrong width.
            // The shell knows whether it should start minimized.
            await invoke("show_first", { tray: localStorage.getItem(MINIMIZE_KEY) === "tray" })
        }
    }

    /**
     * Make the window as tall as its content.
     *
     * @param height The height of the content.
     */
    async function fitHeight(height: number): Promise<void> {
        const monitor = await currentMonitor()
        if (!monitor) {
            return resize({ height })
        }
        const { position, size } = monitor.workArea
        const { x, y } = await own.outerPosition()
        const usual = moved && moved.to === y ? moved.from : y
        const last = position.y + size.height - Math.ceil(height * monitor.scaleFactor)
        const top = usual > last ? Math.max(position.y, last) : usual
        const most = Math.floor(size.height / monitor.scaleFactor)
        document.documentElement.classList.toggle("taller", height > most)
        await resize({ height: Math.min(height, most) })
        if (top !== y) {
            await own.setPosition(new PhysicalPosition(x, top))
        }
        moved = top === usual ? null : { from: usual, to: top }
    }

    return {
        open,
        fitHeight,
        setWidth: (width) => resize({ width }),
        keepWidth: () => localStorage.setItem(WIDTH_KEY, String(wanted.width)),
    }
}

/**
 * The right edge of a window that follows its content. Windows' own resizing cannot do this: it reads the height once when a drag starts, so it would
 * cut off text that wraps during the drag.
 *
 * @param props How to set and keep the width.
 */
function Edge({ setWidth, keepWidth }: Pick<Sizer, "setWidth" | "keepWidth">) {
    // How far the pointer is from the edge, for as long as it holds it.
    const [offset, setOffset] = useState<number | null>(null)

    /**
     * Move the edge to the pointer.
     *
     * @param event The pointer.
     */
    function onMove(event: PointerEvent): void {
        if (offset !== null) {
            void setWidth(Math.max(NARROWEST, Math.round(event.clientX + offset)))
        }
    }

    /**
     * Take hold of the edge.
     *
     * @param event The pointer.
     */
    function onDown(event: PointerEvent): void {
        if (event.button === 0) {
            event.currentTarget.setPointerCapture(event.pointerId)
            setOffset(window.innerWidth - event.clientX)
        }
    }

    /** Let go of the edge. */
    function onEnd(): void {
        setOffset(null)
        keepWidth()
    }

    return <div className="edge" onPointerDown={onDown} onPointerMove={onMove} onLostPointerCapture={onEnd} />
}

/**
 * A window with our own thin title bar. It moves by the bar. Closing the main window ends the app. The others only hide, so nothing in them is lost.
 *
 * @param props The title and the content.
 */
export function Frame({ title, version, fit = false, stretch = false, tools, children }: Props) {
    const all = useRef<HTMLDivElement>(null)
    const [sizer] = useState(() => makeSizer(stretch))

    useEffect(() => {
        if (!fit || !all.current) {
            return
        }
        const own = getCurrentWindow()
        const element = all.current
        let fitted = 0
        // One after another, or an older height could win.
        let fitting = stretch ? sizer.open().catch(console.error) : Promise.resolve()

        /** Fit the window to its content. Windows forgets a size that a minimized window gets, so that one has to wait until it is back. */
        async function fitContent(): Promise<void> {
            const height = Math.ceil(element.getBoundingClientRect().height)
            if (height !== fitted && !(await own.isMinimized())) {
                await sizer.fitHeight(height)
                fitted = height
            }
        }

        /** Fit the window after everything that is already on its way. */
        function plan(): void {
            fitting = fitting.then(fitContent).catch(console.error)
        }

        const observer = new ResizeObserver(plan)
        observer.observe(element)
        // This also tells when a minimized window comes back.
        const listening = own.onResized(plan)
        return () => {
            observer.disconnect()
            void listening.then((stop) => stop())
        }
    }, [fit, stretch, sizer])

    return (
        <div ref={all} className={fit ? "app" : "app full"}>
            <header data-tauri-drag-region="deep">
                <img src={icon} alt="" draggable={false} />
                <b>{title}</b>
                {version ? <span>{version}</span> : null}
                {tools}
                <button aria-label="Minimize" onClick={() => void getCurrentWindow().minimize()}>
                    <svg viewBox="0 0 10 10" width="10" height="10" aria-hidden="true">
                        <path d="M0 5.5h10" stroke="currentColor" />
                    </svg>
                </button>
                <button aria-label="Close" className="close" onClick={() => void getCurrentWindow().close()}>
                    <svg viewBox="0 0 10 10" width="10" height="10" aria-hidden="true">
                        <path d="M0.5 0.5l9 9M9.5 0.5l-9 9" stroke="currentColor" />
                    </svg>
                </button>
            </header>
            <main>{children}</main>
            {stretch ? <Edge {...sizer} /> : null}
        </div>
    )
}
