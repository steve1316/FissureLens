import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react"

/**
 * Measure how wide an element is, now and after every change.
 *
 * @returns What to put on the element as its `ref`, and its width in pixels. The width is 0 until the element is there.
 */
export function useWidth(): [RefObject<HTMLDivElement | null>, number] {
    const frame = useRef<HTMLDivElement>(null)
    const [width, setWidth] = useState(0)

    // The observer only reports after the first picture is drawn, and the prices would pop in.
    useLayoutEffect(() => setWidth(frame.current!.getBoundingClientRect().width), [])

    useEffect(() => {
        const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
        observer.observe(frame.current!)
        return () => observer.disconnect()
    }, [])

    return [frame, width]
}
