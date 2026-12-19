"""Optional T15 diagnostic. Compare normal scheduling to a short yield before
image-free publication. No browser flags, release gates or production edits.

python tests/wasm_overlap.py dist target/overlap
"""
import argparse
import json
import os
from pathlib import Path
from statistics import median

import phase41 as bench

ORDER = "abbabaab"
OPENS, CYCLES = 5, 5


def instrument(root, arm):
    # The same worker, validation and job reservation survive the wait. Include
    # its cost in request→DOM and recheck cancellation before publication.
    anchor = "source.expanded = reply.expanded;"
    wait = """
        if (current() && !reply.images.length) {
            const begin = performance.now();
            await new Promise(resolve => setTimeout(resolve, 4));
            reply.stats.wait = performance.now() - begin;
        }
    """ if arm == "b" else ""
    bench.inject(root, "engine.js", [
        (anchor, anchor + "reply.stats.wait=0;" + wait),
    ])
    bench.inject(root, "view.js", [
        ("const doc = new DOMParser()", 'performance.mark("mp-start");const doc = new DOMParser()'),
        ("sample.svg=", 'performance.mark("mp-end");sample.svg='),
    ])


def trace(cdp):
    events, done = [], []
    names = {"mp-start", "mp-end", "wasm.TopTierCompilation"}
    cdp.on("Tracing.dataCollected", lambda p: events.extend(e for e in p["value"] if e["name"] in names))
    cdp.on("Tracing.tracingComplete", lambda _: done.append(True))
    cdp.send("Tracing.start", {
        "categories": "blink.user_timing,v8.wasm,disabled-by-default-v8.wasm,disabled-by-default-v8.compile",
        "transferMode": "ReportEvents",
    })
    return events, done


def overlap(events, rows):
    marks = sorted((e for e in events if e["name"].startswith("mp-")), key=lambda e: e["ts"])
    tasks = [e for e in events if e["name"] == "wasm.TopTierCompilation" and e.get("dur", 0) > 0]
    if len(marks) != 2 * len(rows):
        raise ValueError("Missing or extra SVG marks")
    for row, a, b in zip(rows, marks[::2], marks[1::2]):
        if a["name"] != "mp-start" or b["name"] != "mp-end" or a["pid"] != b["pid"]:
            raise ValueError("Unmatched SVG marks")
        start, end = a["ts"], b["ts"]
        # Wall time with at least one overlapping compiler task. Merge spans
        # so multiple threads do not multiply elapsed time.
        spans = sorted((max(start, t["ts"]), min(end, t["ts"] + t["dur"]))
                       for t in tasks if t["pid"] == a["pid"])
        merged, cursor = 0, start
        for left, right in spans:
            if right > max(cursor, left):
                merged += right - max(cursor, left)
                cursor = right
        row["overlap"] = merged / 1000 if spans else None
    return len(tasks)


def measure(pw, dist, deck, arm):
    with bench.server(dist, lambda root: instrument(root, arm)) as url:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        page = browser.new_page(viewport={"width": 1280, "height": 880}, device_scale_factor=1)
        page.add_init_script(bench.INIT + "\nwindow.liveURLCount = () => live.size;")
        page.goto(url)
        bench.expect(page.locator("output")).to_contain_text("42")
        cdp = page.context.new_cdp_session(page)
        events, done = trace(cdp)
        rows, hashes = [], {}

        def record(index, scene, cycle):
            result = page.evaluate("n=>measure(n)", index)
            if result["urls"] != [0, 12, 0, 1][index-1]:
                raise ValueError("Unexpected image URL count")
            if bool(result["wait"]) != (arm == "b" and index in (1, 3)):
                raise ValueError("Unexpected timing of the trial wait")
            rows.append(dict(scene=scene, cycle=cycle, **{k: round(result[k], 3)
                        for k in ("wait", "wasm", "svg", "dom", "frame")}))

        for i in range(OPENS):
            page.evaluate("""()=>{const f=document.querySelector('#file');
                window.fresh=true;window.handler=f.onchange;f.onchange=null}""")
            page.locator("#file").set_input_files(dict(name="trial.pptx",
                                                      mimeType="application/octet-stream", buffer=deck))
            page.evaluate("()=>{document.querySelector('#file').onchange=window.handler}")
            record(1, "first", i+1)
        for cycle in range(1, CYCLES+1):
            for index in (2, 3, 4, 1):
                name = bench.scenes[index-1]
                record(index, name, cycle)
                if cycle == 1:
                    hashes[name] = bench.sha(page.locator("#slide").screenshot())
        cdp.send("Tracing.end")
        for _ in range(500):
            if done:
                break
            page.wait_for_timeout(20)
        if not done:
            raise TimeoutError("Incomplete Chromium trace")
        tasks = overlap(events, rows)
        final = page.evaluate("""async()=>{
            const {viewer}=await import('./main.js');
            const {ledger}=await import('./budget.js');
            await viewer.dispose();
            return [ledger.snapshot().owners,window.liveURLCount()];
        }""")
        if final != [0, 0]:
            raise ValueError("Outstanding resource owners or Blob URLs after disposal")
        browser.close()
        return dict(arm=arm, version=browser.version, hashes=hashes, compilerEvents=tasks, rows=rows)


def report(blocks):
    lines = ["| Scene | Arm | n | Wait | WASM | SVG | Overlap | DOM | 2 rAF |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for scene, cycles in (("first", [1]), ("first", [2, 3, 4, 5]), ("dense", [1]),
                          ("dense", [2]), ("dense", [3]), ("dense", [4, 5]), ("text", [4, 5])):
        for arm in "ab":
            rows = [r for b in blocks if b["arm"] == arm for r in b["rows"]
                    if r["scene"] == scene and r["cycle"] in cycles]
            cells = []
            for key in ("wait", "wasm", "svg", "overlap", "dom", "frame"):
                values = [r[key] for r in rows]
                cells.append("N/A" if None in values else f"{median(values):.2f}")
            label = str(cycles[0]) if len(cycles) == 1 else f"{cycles[0]}–{cycles[-1]}"
            lines.append(f"| {scene} {label} | {arm} | {len(rows)} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    deck = bench.fixture()
    blocks = []
    with bench.sync_playwright() as pw:
        for arm in ORDER:
            block = measure(pw, args.dist, deck, arm)
            if blocks and any(block[k] != blocks[0][k] for k in ("hashes", "version")):
                raise ValueError("Browser or rendered slides differed between runs")
            blocks.append(block)
    (args.out/"overlap.json").write_text(json.dumps(dict(deck=bench.sha(deck), blocks=blocks),
                                                   allow_nan=False), encoding="utf-8")
    (args.out/"summary.md").write_text(report(blocks), encoding="utf-8")
    print(f"{len(blocks)} blocks, identical screenshots, see {args.out}/summary.md")


if __name__ == "__main__":
    main()
