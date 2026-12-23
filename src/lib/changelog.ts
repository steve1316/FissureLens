/** One version in `CHANGELOG.md`. */
export interface Version {
    /** Such as `1.1.0`. */
    version: string
    /** The day it came out, such as `2027-01-12`. */
    date: string
    /** What it can do now. */
    added: string[]
    /** What works again. */
    fixed: string[]
}

/** A version's line, such as `## 1.1.0 - 2027-01-12`. */
const VERSION = /^## (\d+\.\d+\.\d+) - (\d{4}-\d{2}-\d{2})$/

/**
 * Read a changelog. Lines that it does not know are skipped, so a mistake in one never hides the rest.
 *
 * @param text What the file says.
 * @returns Its versions, in the file's order.
 */
export function parseChangelog(text: string): Version[] {
    const versions: Version[] = []
    // Null in a part that we cannot read, so its lines never end up in the version above it.
    let current: Version | null = null
    let lines: string[] | undefined
    for (const line of text.split("\n").map((raw) => raw.trimEnd())) {
        const [, version, date] = VERSION.exec(line) ?? []
        if (version) {
            current = { version, date, added: [], fixed: [] }
            versions.push(current)
        } else if (line.startsWith("## ")) {
            current = null
        }
        if (line.startsWith("#")) {
            lines = line === "### New" ? current?.added : line === "### Fixed" ? current?.fixed : undefined
        } else if (line.startsWith("- ")) {
            lines?.push(line.slice(2))
        }
    }
    return versions
}

/**
 * Compare two versions by their numbers, so `1.10.0` is newer than `1.9.0`.
 *
 * @param a A version.
 * @param b Another one.
 * @returns More than 0 when `a` is newer, less than 0 when `b` is.
 */
export function compareVersions(a: string, b: string): number {
    return a.localeCompare(b, "en", { numeric: true })
}

/**
 * Pick what is new since a version.
 *
 * @param versions The versions of a changelog.
 * @param version The version that the player knows.
 * @returns The newer ones, newest first.
 */
export function versionsAfter(versions: Version[], version: string): Version[] {
    return versions.filter((entry) => compareVersions(entry.version, version) > 0).sort((a, b) => compareVersions(b.version, a.version))
}
