import type { Step } from "../lib/health"

/** What each state looks like, and its name for screen readers. */
const MARKS: Record<Step["state"], [string, string]> = {
    works: ["✓", "Works"],
    broken: ["!", "Broken"],
    waiting: ["–", "Waiting"],
}

/** Props for Steps. */
interface Props {
    /** The steps in order. */
    steps: Step[]
    /** Called when the player presses a step's button. */
    onPress?: (does: NonNullable<Step["button"]>["does"]) => void
}

/**
 * A list of things that have to work, each with a mark, the details and sometimes a button.
 *
 * @param props The steps.
 */
export function Steps({ steps, onPress }: Props) {
    return (
        <ol className="steps">
            {steps.map(({ name, state, text, button }) => (
                <li key={name} className={state}>
                    <span className="mark" role="img" aria-label={MARKS[state][1]}>
                        {MARKS[state][0]}
                    </span>
                    <b>{name}</b>
                    <p>{text}</p>
                    {button ? (
                        <button title={button.title} disabled={!button.ready} onClick={() => onPress?.(button.does)}>
                            {button.label}
                        </button>
                    ) : null}
                </li>
            ))}
        </ol>
    )
}
