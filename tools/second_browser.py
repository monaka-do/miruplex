"""Compare actual Rust test outputs in Chromium. Synthetic files only."""
import json
import os
from pathlib import Path
import sys
from time import monotonic

from PIL import Image, ImageChops
from playwright.sync_api import TimeoutError as CaptureTimeout, sync_playwright

VISIBLE = "公開・保存結果"
MARKERS = ("HIDDEN_SENTINEL", "INSTR_SENTINEL")


def word(browser, probe, output, stem, expected=VISIBLE):
    # Chromium 156 can stall on capture for the lifetime of a static page.
    # Retry only a screenshot timeout. Re-run all checks on each fresh page.
    deadline = monotonic() + 30
    while True:
        page = browser.new_page(viewport={"width": 360 if expected == VISIBLE else 600, "height": 80})
        try:
            check_word(page, probe, stem, expected)
            remaining = int((deadline - monotonic()) * 1000)
            if remaining <= 0:
                raise CaptureTimeout("Word capture exceeded 30 seconds")
            try:
                png = page.screenshot(timeout=min(3000, remaining))
            except CaptureTimeout:
                if remaining <= 3000:
                    raise
                print(f"Retrying Word capture on a fresh page: {stem}", file=sys.stderr)
                continue
            (output / (stem + ".png")).write_bytes(png)
            return
        finally:
            page.close()


def check_word(page, probe, stem, expected):
    messages = []
    page.on("console", lambda msg: messages.append(msg.text))
    page.on("pageerror", lambda error: messages.append(str(error)))
    page.set_content('<main lang="ja" style="font:22px sans-serif;padding:12px"></main>')
    response = json.loads((probe / (stem + ".json")).read_text())
    assert response == {"text": expected, "diagnostics": []}
    # The test surface consumes only the projected response, never the source XML.
    page.evaluate("""data => {
        document.querySelector("main").textContent = data.text;
        for (const d of data.diagnostics) console.log(d);
    }""", response)
    tree = page.context.new_cdp_session(page).send("Accessibility.getFullAXTree")
    names = [n.get("name", {}).get("value") for n in tree["nodes"] if not n["ignored"]]
    assert expected in names and page.locator("main").inner_text() == expected
    assert not messages
    for surface in (response, page.content(), tree, messages):
        assert not any(marker in json.dumps(surface) for marker in MARKERS)


def slides(browser, probe, output):
    scene = json.loads((probe / "scene.json").read_text())
    page = browser.new_page(viewport={"width": 800, "height": 600})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(probe / "deck.pptx")
    svg = page.locator("#slide svg")
    svg.wait_for(timeout=10000)
    # Keep the existing renderer's output, remove only UI scaling and margins.
    old = svg.evaluate("""root => {
        const clone = root.cloneNode(true);
        document.body.replaceChildren(clone);
        document.body.style.cssText="margin:0;display:block;background:white";
        clone.style.cssText="display:block;width:400px;height:300px";
        const inv = clone.getScreenCTM().inverse();
        return Array.from(clone.querySelectorAll('rect')).slice(1).map(r => {
            const m = inv.multiply(r.getScreenCTM()), b = r.getBBox();
            return {color:r.getAttribute("fill").toLowerCase(),
                points:[[0,0],[1,0],[1,1],[0,1]].map(([x,y])=>{
                    const p=new DOMPoint(b.x+x*b.width,b.y+y*b.height).matrixTransform(m);
                    return [Math.round(p.x*9525), Math.round(p.y*9525)];
                })};
        });
    }""")
    page.locator("body > svg").screenshot(path=output/"legacy.png")
    page.close()
    assert len(scene) == 3
    page = browser.new_page(viewport={"width": 400, "height": 300})
    page.set_content('<body style="margin:0"><svg width="400" height="300"></svg></body>')
    page.evaluate("""scene => {
        const root=document.querySelector("svg");
        for(const item of scene){
            const node=document.createElementNS(root.namespaceURI,"polygon");
            node.setAttribute("points",item.points.map(p=>p.map(n=>n/9525).join(",")).join(" "));
            node.setAttribute("fill",item.color);
            root.appendChild(node);
        }
    }""", scene)
    page.screenshot(path=output/"projection.png")
    page.close()
    before, after = [Image.open(output/file).convert("RGB") for file in ("legacy.png", "projection.png")]
    assert before.size == after.size == (400, 300)
    diff = ImageChops.difference(before, after)
    diff.save(output/"diff.png")
    count = sum(pixel != (0, 0, 0) for pixel in diff.getdata())
    (probe/"comparison.json").write_text(json.dumps(dict(legacy=old, projected=scene,
        changed_pixels=count, width=400, height=300), indent=2)+"\n")
    assert old == scene, (old, scene)
    assert count == 0, count
    return count


def joint(browser, probe, output, suffix):
    """Synthetic DOM and SVG probes for the integrated responses, independent of the app."""
    def read(kind):
        return json.loads((probe / f"joint-{kind}{suffix}.json").read_text())

    page = browser.new_page(viewport={"width": 480, "height": 220})
    messages = []
    page.on("console", lambda msg: messages.append(msg.text))
    page.on("pageerror", lambda err: messages.append(str(err)))
    style = """<style>body{font:18px sans-serif;margin:16px;color:#1e3651}
        table{border-collapse:collapse;width:100%}td{border:1px solid #8a9aac;padding:8px}
        tr:first-child{background:#e9f5ff}</style><main lang="ja"></main>"""
    data = read("word")
    assert data == {"blocks": [{"paragraph": VISIBLE}, {"rows": [
        [{"column": 0, "span": 2, "merge_start": 0, "paragraphs": ["結合・保存結果"]},
         {"column": 2, "span": 1, "merge_start": None, "paragraphs": ["東"]}],
        [{"column": 0, "span": 2, "merge_start": 0, "paragraphs": [""]},
         {"column": 2, "span": 1, "merge_start": None, "paragraphs": ["西"]}]]},
        {"paragraph": "末尾"}], "diagnostics": []}
    page.set_content(style)
    page.evaluate("""({blocks}) => {
        const root=document.querySelector('main');
        for(const block of blocks){
            if ('paragraph' in block) {
                const p=document.createElement('p');
                p.textContent=block.paragraph; root.append(p); continue;
            }
            const table=document.createElement('table'); root.append(table);
            const starts=new Map();
            block.rows.forEach((row,i)=>{
                const tr=table.insertRow();
                for (const cell of row) {
                    if(cell.merge_start!==null && cell.merge_start<i){
                        starts.get(cell.column).rowSpan++; continue;
                    }
                    const td=tr.insertCell(); starts.set(cell.column,td);
                    td.colSpan=cell.span; td.textContent=cell.paragraphs.join(' ');
                }
            });
        }
    }""", data)
    tree = page.context.new_cdp_session(page).send("Accessibility.getFullAXTree")
    # CDP returns a flat list. Follow childIds for document order.
    nodes = {n["nodeId"]: n for n in tree["nodes"]}

    def static_text(node):
        if not node["ignored"] and node["role"]["value"] == "StaticText":
            yield node["name"]["value"]
        for child in node.get("childIds", []):
            yield from static_text(nodes[child])

    root = next(n for n in nodes.values() if n["role"]["value"] == "RootWebArea")
    expected = [VISIBLE, "結合・保存結果", "東", "西", "末尾"]
    assert list(static_text(root)) == page.locator("main p,main td").all_text_contents() == expected
    assert page.locator('td[rowspan="2"][colspan="2"]').count() == 1
    for surface in (data, page.content(), tree, messages):
        assert not any(marker in json.dumps(surface) for marker in MARKERS)
    page.screenshot(path=output / f"joint-word{suffix}.png")

    grid = read("excel")
    assert grid["range"] == [1, 3, 5, 6]
    cells = grid["cells"]
    assert [c["address"] for c in cells] == "A3 B5 C5 D5 E5 B6 C6 D6 E6".split()
    assert [c["range"] for c in cells] == [[1, 3, 3, 4]] + [
        [x, y, x+1, y+1] for y in (4, 5) for x in range(1, 5)]
    assert [c["state"] for c in cells] == "shared inline number uncalculated error number number blank number".split()
    assert [c["saved"] for c in cells] == [1, "", 1, None, "#N/A", .125, 1462, None, .125]
    page.set_content(style)
    page.evaluate("""({range:[left,top,right,bottom],cells}) => {
        const table=document.createElement('table'); document.querySelector('main').append(table);
        for(let y=top;y<bottom;y++){
            const row=table.insertRow();
            for(let x=left;x<right;){
                const c=cells.find(c=>c.range[0]===x && c.range[1]===y);
                const td=row.insertCell();
                if (!c) { x++; continue; }
                td.textContent=c.display; td.colSpan=c.range[2]-x; x=c.range[2];
            }
        }
    }""", grid)
    assert page.locator("td").all_text_contents() == [
        "売上", "", "", "", "1", "未計算", "#N/A", "03:00", "1904-01-01", "", "12.5%"]
    assert page.locator('td[colspan="2"]').inner_text() == "売上"
    page.screenshot(path=output / f"joint-excel{suffix}.png")

    scene = read("slides")
    assert [s["kind"] for s in scene] == ["rect", "chart", "rect"]
    assert [s.get("color") for s in scene] == ["#3366cc", None, "#22aa66"]
    assert scene[1]["part"] == "ppt/chart.xml" and scene[1]["series"] == [[12], [-2.5]]
    assert [[[x/9525, y/9525] for x, y in s["points"]] for s in scene] == [
        [[100,100], [180,100], [180,160], [100,160]],
        [[180,190], [180,130], [140,130], [140,190]],
        [[160,160], [220,160], [220,200], [160,200]]]
    # Orange marks the transformed chart frame, not an Office chart rendering.
    page.set_viewport_size({"width": 400, "height": 300})
    page.set_content('<body style="margin:0"><svg width="400" height="300"></svg></body>')
    page.evaluate("""scene => {
        const svg=document.querySelector('svg');
        for(const s of scene){
            const p=document.createElementNS(svg.namespaceURI,'polygon');
            p.setAttribute('points',s.points.map(([x,y])=>[x/9525,y/9525].join(',')).join(' '));
            p.setAttribute('fill',s.kind==='chart'?'#ff9933':s.color); svg.append(p);
        }
    }""", scene)
    path = output / f"joint-slides{suffix}.png"
    page.screenshot(path=path)
    pixels = Image.open(path).convert("RGB")
    assert [pixels.getpixel(p) for p in [(110,110), (150,145), (170,170)]] == [
        (51,102,204), (255,153,51), (34,170,102)]
    assert not messages, messages
    page.close()


def main(probe):
    output = probe.parent/"target/evidence/screenshots/second"
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        for stem in ("word", "word-strict"):
            word(browser, probe, output, stem)
        count = slides(browser, probe, output)
        print("Projection PASS Chromium", browser.version,
              "W02 response DOM AX diagnostics console x2; P02 scene x3; changed pixels", count)
        for suffix in ("", "-strict"):
            joint(browser, probe, output, suffix)
        print("Joint PASS Word DOM AX merges; Excel grid values; PPTX frame overlap and series x2")
        for stem in ("next-word", "next-word-strict"):
            word(browser, probe, output, stem, "公開・保存結果結合・保存結果東西末尾")
        print("Optional styles PASS Word response DOM AX diagnostics console x2")
        browser.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
