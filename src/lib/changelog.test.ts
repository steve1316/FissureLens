import { expect, test } from "vitest"
import file from "../../CHANGELOG.md?raw"
import { compareVersions, parseChangelog, versionsAfter } from "./changelog"

const TEXT = `# Changelog

Some words.

## 1.10.0 - 2027-02-01

### New

- One thing.
- Another thing.

### Thanks

- Not a change.

## Soon

### New

- Not out yet.

## 1.9.0 - 2027-01-12

### Fixed

- A bug.
`

test("a changelog keeps its versions and skips everything else", () => {
    const versions = [
        { version: "1.10.0", date: "2027-02-01", added: ["One thing.", "Another thing."], fixed: [] },
        { version: "1.9.0", date: "2027-01-12", added: [], fixed: ["A bug."] },
    ]
    expect(parseChangelog(TEXT)).toEqual(versions)
    expect(parseChangelog(TEXT.replaceAll("\n", "\r\n"))).toEqual(versions)
    expect(parseChangelog("nothing here")).toEqual([])
})

test("only newer versions are new, and the numbers count", () => {
    const names = (version: string) => versionsAfter(parseChangelog(TEXT).reverse(), version).map((entry) => entry.version)
    expect(names("1.8.0")).toEqual(["1.10.0", "1.9.0"])
    expect(names("1.9.0")).toEqual(["1.10.0"])
    expect(names("1.10.0")).toEqual([])
    expect(compareVersions("1.9.0", "1.10.0")).toBeLessThan(0)
})

test("our own changelog can be read, newest first", () => {
    const versions = parseChangelog(file)
    expect(versions).toHaveLength(file.match(/^## /gm)!.length)
    expect(versions).toEqual(versionsAfter(versions, "0.0.0"))
    expect(versions.every(({ added, fixed }) => added.length + fixed.length > 0)).toBe(true)
})
