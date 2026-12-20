"""Synthetic Word image supplement. Run separately on the active release build."""
from collections import Counter
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
from math import ceil
import os
from pathlib import Path
from threading import Event, Thread
from time import perf_counter_ns

from playwright.sync_api import sync_playwright
import psutil

from headers import COLORS, fixture
from isolation import MONITOR, hashes
from preview import Handler, SITE
from word_gate import WIDTHS, MEASURE, choose, open_page

OUT = SITE.parents[1] / "prepub/word-images"
COUNT = 30
# Count distinct transferred bitmaps and verify release without retaining them.
WATCH = MONITOR + MEASURE + """
const images = new WeakSet();
audit.received = audit.closed = 0;
window.Worker = class extends Worker {
  constructor(...args) {
    super(...args);
    this.addEventListener('message', ({data}) => {
      for (const image of data.media || []) {
        if (image instanceof ImageBitmap && !images.has(image) && image.width && image.height) {
          images.add(image);
          audit.received++;
        }
      }
    });
  }
};
const release = ImageBitmap.prototype.close;
ImageBitmap.prototype.close = function() {
  release.call(this);
  if (images.delete(this) && !this.width && !this.height) audit.closed++;
};
"""


def timed(page, count, pages):
    row = page.evaluate("window.sampleTime")
    assert row.get("ready") and row["blocks"] == pages, row
    assert 0 <= row["dom"] <= row["frame"] < 10000
    assert page.locator("#preview canvas").count() == pages * 2
    a = page.evaluate("audit")
    assert a["received"] == a["closed"] == count * 2
    assert a["starts"] == a["stops"] == count and a["peak"] == 1
    assert not a["live"] and not a["violations"] and a["replies"] == [1] * count
    assert a["watchdogs"] == dict(registered=count, cleared=count, pending=0)
    return row


def sample(root, done, rows):
    while not done.is_set():
        start = perf_counter_ns()
        try:
            processes = [root, *root.children(recursive=True)]
            total = sum(p.memory_full_info().pss for p in processes)
            rows.append((start, perf_counter_ns(), total, len(processes)))
        except psutil.NoSuchProcess:
            pass
        if done.wait(.025):
            break


def memory(browser, page, blob, pages):
    session = browser.new_browser_cdp_session()
    info = session.send("SystemInfo.getProcessInfo")["processInfo"]
    session.detach()
    pid, = [p["id"] for p in info if p["type"] == "browser"]
    root = psutil.Process(pid)
    assert "chrom" in root.name().lower()
    rows, done = [], Event()
    thread = Thread(target=sample, args=(root, done, rows), daemon=True)
    thread.start()
    try:
        page.wait_for_timeout(300)
        start = perf_counter_ns()
        for n in (1, 2):
            choose(page, blob)
            timed(page, n, pages)
            page.wait_for_timeout(250)
        end = perf_counter_ns()
        page.locator("#clear").click()
        cleared(page)
        clear = perf_counter_ns()
        page.wait_for_timeout(450)
    finally:
        done.set()
        thread.join()
    before = [v for _, b, v, _ in rows if b < start]
    active = [v for a, b, v, _ in rows if start <= a <= b <= end]
    after = [v for a, _, v, _ in rows if a >= clear]
    counts = list(map(len, [before, active, after]))
    assert min(counts) >= 2, counts
    return dict(baseline=before[-1], sampled_peak=max(active), after_clear=after[-1],
                all_peak=max(v for _, _, v, _ in rows), samples=counts,
                max_processes=max(n for _, _, _, n in rows))


def cleared(page):
    assert page.evaluate("""() => document.activeElement.id === 'file' &&
        !document.querySelector('#file').files.length && document.querySelector('#clear').disabled &&
        document.querySelector('#status').dataset.state === 'idle' &&
        document.querySelector('#preview').hidden && !document.querySelector('#preview').childNodes.length &&
        !document.querySelector('canvas,#omissions') && !audit.live && !audit.watchdogs.pending &&
        audit.received === audit.closed && !audit.violations""")


ZONES = ("ヘッダー", "本文", "フッター")


def ax(page, pages=0):
    session = page.context.new_cdp_session(page)
    nodes = session.send("Accessibility.getFullAXTree")["nodes"]
    session.detach()
    names = Counter((n["role"]["value"], n.get("name", {}).get("value", ""))
                    for n in nodes if not n["ignored"])
    assert not any("SENTINEL" in name for _, name in names)
    by_id = {n["nodeId"]: n for n in nodes}

    def descendants(node):
        for child in node.get("childIds", []):
            yield by_id[child]
            yield from descendants(by_id[child])

    for title in ZONES:
        assert names["group", title] == pages
    for i in range(1, pages + 1):
        section, = [n for n in nodes if not n["ignored"] and n["role"]["value"] == "region"
                    and n.get("name", {}).get("value") == f"表示区画 {i}"]
        zones = [n for n in descendants(section) if not n["ignored"] and n["role"]["value"] == "group"]
        assert tuple(n["name"]["value"] for n in zones) == ZONES
        assert any(not n["ignored"] and n["role"]["value"] == "StaticText" and
                   n["name"]["value"] == f"本文その{i}" for n in descendants(zones[1]))
    return names


def released(old):
    try:
        assert old.evaluate("list => list.every(c => !c.isConnected && c.width === 0 && c.height === 0)")
    finally:
        old.dispose()


def keyboard(page, blob, pages, key):
    # Keep interception enabled across both opens, as in interaction.py.
    page.on("filechooser", lambda _: None)
    # Keep handles only in these dedicated interaction trials, never in timing or PSS runs.
    page.locator("#file:enabled").wait_for(state="attached")
    page.keyboard.press("Tab")
    for i in (1, 2):
        assert page.evaluate("document.activeElement.id") == "file", (key, i)
        with page.expect_file_chooser(timeout=5000) as chooser:
            page.keyboard.press("Space")
        chooser.value.set_files(dict(name="trial.docx", mimeType="application/octet-stream", buffer=blob))
        timed(page, i, pages)
        if i == 2:
            released(old)
        old = page.evaluate_handle("Array.from(document.querySelectorAll('#preview canvas'))")
        assert old.evaluate("(list, n) => list.length === n && list.every(c => c.isConnected && c.width > 0 && c.height > 0)", pages*2)
    names = ax(page, pages)
    assert names["image", "文書内の画像"] == pages * 2
    assert names["region", "表示結果"] == 1
    for i in range(1, pages + 1):
        assert names["StaticText", f"本文その{i}"] == 1
    pixels = {}
    for part, ext in [("header", "png"), ("footer", "jpeg")]:
        colors = page.locator(f".word-{part} canvas").evaluate_all("""list => list.map(c =>
            [...c.getContext('2d').getImageData(c.width/2,c.height/2,1,1).data])""")
        assert len(colors) == pages
        assert all(p[3] == 255 and all(abs(x-y) <= 4 for x, y in zip(p, COLORS[ext])) for p in colors)
        pixels[ext] = colors[0]
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.id") == "clear"
    shot = key + ".png"
    page.screenshot(path=OUT / shot)
    page.keyboard.press("Enter")
    cleared(page)
    released(old)
    remaining = ax(page)
    assert not remaining["image", "文書内の画像"] and not remaining["region", "表示結果"]
    assert not any(name.startswith("本文その") for _, name in remaining)
    return dict(shot=shot, pixels=pixels, ax_images=pages*2, ax_groups=pages*3, zone_order=ZONES,
                zeroed_detached=dict(reselect=pages*2, clear=pages*2),
                tab_space_select_twice_tab_enter_clear=True, focus_restored=True, audit=page.evaluate("audit"))


def run(pw, origin, report):
    for case, pages in [("media", 1), ("at-budget", 8)]:
        blob = fixture(False, case)
        report["fixtures"][case] = dict(sha256=sha256(blob).hexdigest(), bytes=len(blob),
                                        pages=pages, bitmaps=2, canvases=2*pages)
        for width in WIDTHS:
            key = f"{width}-{case}"
            browser = pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
            report["browser"] = browser.version

            def fresh():
                return open_page(browser, origin, width, WATCH, report["errors"])

            # Separate sampling and AX instrumentation from timing. Use a fresh
            # Chromium process tree for each width and input.
            page = fresh()
            report["pss_bytes"][key] = memory(browser, page, blob, pages)
            page.close()
            page = fresh()
            report["interaction"][key] = keyboard(page, blob, pages, key)
            page.close()
            for _ in range(COUNT):
                page = fresh()
                for i, state in enumerate(("first", "repeat"), 1):
                    choose(page, blob)
                    row = timed(page, i, pages)
                    report["groups"].setdefault(key + "-" + state, []).append(row)
                page.close()
                assert not report["errors"], report["errors"]
            browser.close()
    assert len(report["groups"]) == 8
    for key, rows in report["groups"].items():
        assert len(rows) == COUNT
        report["summary"][key] = dict(n=len(rows), **{
            field + "_p95_ms": sorted(row[field] for row in rows)[ceil(.95*len(rows))-1]
            for field in ("dom", "frame")})


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    OUT.mkdir(parents=True, exist_ok=True)
    result = dict(passed=False, assets=hashes(), script=sha256(Path(__file__).read_bytes()).hexdigest(),
                  fixtures={}, interaction={}, pss_bytes={}, groups={}, summary={}, errors=[],
                  scope="Synthetic Transitional, 880px height. Fresh context and immediate reselection. "
                        "Change to ready DOM and double RAF. Linux Chrome tree PSS sampled every "
                        "25ms plus scan time, 450ms post-clear. No device, GC or W5 verdict.")
    try:
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(SITE))) as server, sync_playwright() as pw:
            Thread(target=server.serve_forever, daemon=True).start()
            run(pw, f"http://127.0.0.1:{server.server_port}/", result)
        assert result["assets"] == hashes() and not result["errors"]
        result["passed"] = True
    finally:
        result["trials"] = sum(map(len, result["groups"].values()))
        (OUT / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(f'PASS Word images trials={result["trials"]} PSS=4 AX=4 PNG=4')
