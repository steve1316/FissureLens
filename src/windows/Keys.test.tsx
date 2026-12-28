import { renderToStaticMarkup } from "react-dom/server"
import { expect, test } from "vitest"
import { Keys } from "./Keys"

test("only a ` alone is moved down", () => {
    expect(["`", "Ctrl+`", "F8"].map((name) => renderToStaticMarkup(<Keys name={name} />).includes("tick"))).toEqual([true, false, false])
})
