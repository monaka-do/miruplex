"""W4: synthetic keyboard and Chromium accessibility-tree checks on the release site."""
from base64 import b64decode
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from preview import ASSETS, COOKIE, Handler, SITE
from readiness import cross_part, document, illustrated

OUT = SITE.parents[1] / "gates"
TITLE = "備品一覧"
BODY = "貸し出しの手順を確認してください。" * 5 + "A" * 100
COLS, ROWS = 20, 22


def sample():
    title = f'<w:p><w:pPr><w:outlineLvl w:val="1"/></w:pPr><w:r><w:t>{TITLE}</w:t></w:r></w:p>'
    body = f"<w:p><w:r><w:t>{BODY}</w:t></w:r></w:p>"
    rows = []
    for i in range(ROWS):
        prop = "<w:trPr><w:tblHeader/></w:trPr>" if not i else ""
        cells = []
        for j in range(COLS):
            value = f"列{j+1}" if not i else f"{i}-{j+1}"
            cells.append(f"<w:tc><w:p><w:r><w:t>{value}</w:t></w:r></w:p></w:tc>")
        rows.append(f"<w:tr>{prop}{''.join(cells)}</w:tr>")
    grid = '<w:gridCol w:w="1000"/>' * COLS
    return document(title + body + f"<w:tbl><w:tblGrid>{grid}</w:tblGrid>{''.join(rows)}</w:tbl>")


def assets():
    return {f.name: sha256(f.read_bytes()).hexdigest() for f in sorted(SITE.iterdir()) if f.is_file()}


def check_ax(session, status, full):
    nodes = session.send("Accessibility.getFullAXTree")["nodes"]
    by_id = {n["nodeId"]: n for n in nodes}

    def named(role):
        return [n for n in nodes if n["role"]["value"] == role]

    def props(node):
        return {p["name"]: p["value"]["value"] for p in node["properties"]}

    live, = named("status")
    assert props(live)["live"] == "polite" and props(live)["atomic"]
    assert any(by_id[k].get("name", {}).get("value") == status for k in live["childIds"])
    if full:
        h, = [n for n in named("heading") if n["name"]["value"] == TITLE]
        assert props(h)["level"] == 2
        assert len(named("table")) == 1 and len(named("row")) == ROWS
        def rows(node):
            if node["role"]["value"] == "row":
                yield node
            else:
                for k in node.get("childIds", []):
                    yield from rows(by_id[k])

        ordered = list(rows(named("table")[0]))
        assert len(ordered) == ROWS
        for i, row in enumerate(ordered):
            cells = [by_id[k] for k in row["childIds"]]
            assert len(cells) == COLS
            for j, cell in enumerate(cells, 1):
                assert cell["role"]["value"] == ("cell" if i else "columnheader"), (i,j,cell["role"],cell.get("name"))
                assert cell["name"]["value"] == (f"{i}-{j}" if i else f"列{j}")
    else:
        assert not named("columnheader")


# Check real text line rectangles as well as block order, including wrapping at 200%.
LAYOUT = """() => {
  const root=document.querySelector('#preview');
  const inside=(a,b)=>a.left>=b.left-1 && a.right<=b.right+1 &&
    a.top>=b.top-1 && a.bottom<=b.bottom+1;
  const blocks=[...document.querySelectorAll('main > :not([hidden]), #preview > *')];
  for (const el of blocks) {
    const box=el.getBoundingClientRect(), prev=el.previousElementSibling;
    if(prev && prev.getBoundingClientRect().bottom>box.top+1) return el.tagName;
  }
  for (const el of root.querySelectorAll('p,th,td')) {
    const range=document.createRange();
    range.selectNodeContents(el);
    const rect=el.getBoundingClientRect();
    if(el.matches('p') && rect.right>root.getBoundingClientRect().right+1) return 'overflow';
    let bottom=-1;
    for (const line of range.getClientRects()) {
      if (!inside(line,rect) || line.top<bottom-1) return 'clipped or overlapping lines';
      bottom=line.bottom;
    }
  }
  return document.documentElement.scrollWidth<=innerWidth ? 'ok' : 'page overflow';
}"""


def exercise(ctx, origin, width, zoom):
    ctx.add_cookies([dict(name=COOKIE[0], value=COOKIE[1], url=origin, httpOnly=True, sameSite="Strict")])
    page = ctx.new_page()
    page.bring_to_front()
    page.set_default_timeout(6000)
    allowed = {origin + name for name in ASSETS}
    page.route("**/*", lambda route: route.continue_() if route.request.url in allowed else route.abort())
    # Keep Chromium chooser interception active across repeated keyboard opens.
    page.on("filechooser", lambda _: None)
    page.goto(origin)
    dims = page.evaluate("[innerWidth,innerHeight,devicePixelRatio,visualViewport.scale]")
    assert dims == [width / zoom, 840 / zoom, zoom, 1], dims
    session = ctx.new_cdp_session(page)
    session.send("Accessibility.enable")
    root = page.locator("#preview")
    status = page.locator("#status")
    press = page.keyboard.press
    screens = []
    states = {}

    def capture(step):
        name = f"interaction-{width}-{zoom}x-{step}.png"
        if zoom == 1:
            page.screenshot(path=OUT / name, full_page=True)
        else:
            # Capture the actual zoomed screen without a CSS-pixel clip offset.
            png = session.send("Page.captureScreenshot", {"format": "png"})
            (OUT / name).write_bytes(b64decode(png["data"]))
        screens.append(name)

    def key(key_name, target):
        press(key_name)
        expect(page.locator(target)).to_be_focused()

    def choose(blob, outcome):
        expect(page.locator("#file")).to_be_focused()
        with page.expect_file_chooser() as event:
            press("Space")
        chooser = event.value
        assert chooser.element.get_attribute("id") == "file"
        chooser.set_files(dict(name="sample.docx", mimeType="application/octet-stream", buffer=blob))
        expect(status).to_have_attribute("data-state", "error" if outcome == "reject" else "ready")
        text = status.inner_text()
        states[outcome] = text
        if outcome == "success":
            assert text == "本文を表示しました。", text
        elif outcome == "partial":
            assert "部分表示" in text and "省略" in text and "書式" in text
            expect(root.locator(".word-body canvas")).to_have_count(1)
        else:
            assert "扱えない" in text and root.is_hidden() and not root.text_content()
            assert not page.locator("#omissions").count()
        check_ax(session, text, outcome == "success")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        capture("recovery" if outcome == "success" and screens else outcome)

    key("Tab", "#file")
    good = sample()
    choose(good, "success")
    expect(root.locator("p").nth(1)).to_have_text(BODY)
    assert root.locator('tr:first-child th[scope="col"]').count() == COLS
    assert root.locator("td").count() == (ROWS - 1) * COLS
    layout = page.evaluate(LAYOUT)
    assert layout == "ok", layout
    key("Tab", "#clear")
    key("Tab", "#preview")
    assert root.evaluate("r => r.scrollWidth>r.clientWidth && r.scrollHeight>r.clientHeight")
    press("End")
    for _ in range(45):
        press("ArrowRight")
    press("End")
    end = root.locator("td").last
    final = end.evaluate("""async cell => {
        const panel = cell.closest('#preview');
        let last = '', stable = 0;
        for (let n = 0; n < 150; n++) {
            await new Promise(requestAnimationFrame);
            const box = panel.getBoundingClientRect();
            const {left, right, top, bottom} = cell.getBoundingClientRect();
            const position = [scrollX, scrollY, panel.scrollLeft, panel.scrollTop,
                              left, right, top, bottom].join(',');
            const visible = left >= Math.max(box.left, 0) && right <= Math.min(box.right, innerWidth)
                         && top >= Math.max(box.top, 0) && bottom <= Math.min(box.bottom, innerHeight);
            const atEnd = panel.scrollTop + panel.clientHeight >= panel.scrollHeight - 1 &&
                          panel.scrollLeft + panel.clientWidth >= panel.scrollWidth - 1;
            stable = visible && atEnd && position === last ? stable + 1 : 0;
            if (stable >= 8) return {stable,left,right,top,bottom,scrollY};
            last = position;
        }
        throw new Error('Final cell not fully visible at rest: ' + last);
    }""")
    expect(end).to_be_in_viewport(ratio=0.99)
    assert end.inner_text() == f"{ROWS-1}-{COLS}"
    assert root.evaluate("r => r.scrollTop+r.clientHeight>=r.scrollHeight-1 && r.scrollLeft+r.clientWidth>=r.scrollWidth-1")
    scroll = root.evaluate("r => [r.scrollLeft,r.scrollTop]")
    capture("end")
    key("Shift+Tab", "#clear")
    key("Shift+Tab", "#file")
    choose(illustrated(), "partial")
    key("Tab", "#clear")
    key("Tab", "#omissions summary")
    press("Enter")
    expect(page.locator("#omissions li").last).to_be_visible()
    key("Shift+Tab", "#clear")
    key("Shift+Tab", "#file")
    choose(cross_part(), "reject")
    key("Tab", "#clear")
    key("Enter", "#file")
    expect(status).to_have_attribute("data-state", "idle")
    choose(good, "success")
    return dict(width=width, zoom=zoom, viewport=dims, status=states,
                heading_level=2, columnheaders=COLS, cells=(ROWS-1)*COLS,
                scroll_end=scroll, final_cell=final, layout=layout, screenshots=screens)


def main():
    if not __debug__:
        raise RuntimeError("W4 requires assertions")
    OUT.mkdir(parents=True, exist_ok=True)
    report = OUT / "interaction.json"
    report.unlink(missing_ok=True)
    hashes = assets()
    runs = []
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(SITE))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}/"
        try:
            for width, zoom in [(390, 1), (1100, 1), (1100, 2)]:
                with TemporaryDirectory() as profile:
                    # Chromium stores the browser's default page zoom in logarithmic units.
                    default = Path(profile) / "Default"
                    default.mkdir()
                    level = math.log(zoom, 1.2)
                    prefs = {"partition": {"default_zoom_level": {"x": level}}}
                    (default / "Preferences").write_text(json.dumps(prefs))
                    ctx = pw.chromium.launch_persistent_context(profile, executable_path=os.environ["CHROME_BIN"],
                        viewport={"width": width, "height": 840}, service_workers="block")
                    try:
                        version = ctx.browser.version
                        runs.append(exercise(ctx, origin, width, zoom))
                    finally:
                        ctx.close()
        finally:
            server.shutdown()
    assert hashes == assets()
    data = dict(browser=version, assets=hashes, runs=runs, zoom_method="Chromium partition.default_zoom_level",
                scope="Synthetic DOCX; keyboard opens chooser, Playwright supplies bytes. AX tree only; no OS picker or spoken output.")
    report.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print("PASS W4 synthetic interaction: 390, 1100, 1100 at 200% browser zoom")


if __name__ == "__main__":
    main()
