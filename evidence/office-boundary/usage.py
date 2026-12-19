"""Count extracted rules on T15 and optional local PPTX files. No document content is saved."""
import os
from pathlib import Path
from statistics import median
import shutil
import sys
from tempfile import TemporaryDirectory

from investigate import preview, sync_playwright, expect
from phase41 import fixture


def instrument(root):
    path = root / "linebreak.js"
    source = path.read_text()
    # Sum synchronous intervals, including width callbacks and line emission.
    # Never touch the distributed JS or expose the actual strings.
    for i, name in enumerate(["wrapWords", "tabFields", "verticalPosition"]):
        anchor = f"export function {name}("
        if source.count(anchor) != 1:
            raise ValueError(f"Missing or ambiguous rule {name}")
        source = source.replace(anchor, f"function original_{name}(")
        source += f"""
export function {name}(...args) {{
    window.ruleUsage[{i}]++;
    const start = performance.now();
    try {{ return original_{name}(...args); }}
    finally {{ window.ruleUsage[3] += performance.now()-start; }}
}}
"""
    path.write_text("window.ruleUsage=[0,0,0,0];\n" + source)


def count(browser, root, deck):
    with preview(browser, root, deck) as (page, n):
        rows = []
        for i in range(1, n+1):
            if i > 1:
                field = page.locator("#page")
                field.fill(str(i))
                field.dispatch_event("change")
            expect(page.locator("#slide")).to_have_attribute("data-page", str(i), timeout=30000)
            rows.append(page.evaluate("()=>ruleUsage.splice(0,4,0,0,0,0)"))
        return rows


def main():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = Path(tmp) / "www"
        shutil.copytree("dist", root)
        instrument(root)
        deck = Path(tmp) / "benchmark.pptx"
        deck.write_bytes(fixture())
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        print("wrapWords, tabFields, verticalPosition")
        print("T15 (including elapsed ms)", count(browser, root, deck))
        for path in sys.argv[1:]:
            rows = count(browser, root, Path(path))
            times = [r[3] for r in rows if any(r[:3])]
            print(len(rows), "slides", list(map(sum, zip(*rows)))[:3],
                  "active slides", len(times), "median/max ms",
                  round(median(times), 3) if times else None, round(max(times, default=0), 3))
        browser.close()


if __name__ == "__main__":
    main()
