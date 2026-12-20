"""Synthetic header/footer checks. Reuse the release server or run this file directly."""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
from threading import Thread
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from fixtures import links, package, word
from preview import ASSETS, COOKIE, Handler, OBSERVE, PROOF, SITE
from readiness import MAIN, NS, REL, STRICT, STRICT_NS

COLORS = {"png": (24, 102, 185), "jpeg": (200, 70, 32)}
LABELS = {"first": "先頭", "even": "偶数", "default": "通常"}
BAD = ("external", "missing", "duplicate", "wrong-kind", "external-image", "missing-image",
       "merged-image")


def picture(i):
    return f"""<w:r><w:drawing><wp:inline><wp:extent cx="1219200" cy="304800"/>
      <wp:docPr id="{i}" name="ALT_SENTINEL"/><a:graphic><a:graphicData uri="PIC_URI">
      <pic:pic><pic:nvPicPr><pic:cNvPr id="{i}" name="LOGO_SENTINEL"/><pic:cNvPicPr/></pic:nvPicPr>
      <pic:blipFill><a:blip r:embed="logo"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
      <pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1219200" cy="304800"/></a:xfrm>
      <a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>
      </a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"""


def anchored(drawing):
    anchor = ('<wp:anchor simplePos="0" relativeHeight="10" behindDoc="0" locked="0" '
              'layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
              '<wp:positionH relativeFrom="page"><wp:posOffset>95250</wp:posOffset></wp:positionH>'
              '<wp:positionV relativeFrom="page"><wp:posOffset>190500</wp:posOffset></wp:positionV>')
    return drawing.replace("<wp:inline>", anchor).replace("</wp:inline>", "</wp:anchor>").replace(
        "<wp:docPr", "<wp:wrapNone/><wp:docPr")


def image_table(drawing, merged):
    first = ('<w:tr><w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr><w:p/></w:tc></w:tr>'
             if merged else "")
    props = "<w:tcPr><w:vMerge/></w:tcPr>" if merged else ""
    return (f"<w:tbl><w:tblPr/><w:tblGrid><w:gridCol/></w:tblGrid>{first}"
            f"<w:tr><w:tc>{props}<w:p>{drawing}</w:p></w:tc></w:tr></w:tbl>")


def fixture(strict, case):
    ns, rel = (STRICT_NS, STRICT) if strict else (NS, REL)
    art = ("http://purl.oclc.org/ooxml/drawingml" if strict else
           "http://schemas.openxmlformats.org/drawingml/2006")
    attrs = (f'xmlns:w="{ns}" xmlns:r="{rel}" xmlns:wp="{art}/wordprocessingDrawing" '
             f'xmlns:a="{art}/main" xmlns:pic="{art}/picture"')
    parts, relationships, refs, files = {}, {}, [], {}
    section = ""
    boundary = case in ("at-budget", "over-budget")
    media = boundary or case in ("media", "hidden") or (case in BAD and case != "merged-image")
    for i, (kind, tag, title, ext) in enumerate([
            ("header", "hdr", "上", "png"), ("footer", "ftr", "下", "jpeg")], 1):
        for variant in (LABELS if case == "pages" else ["default"]):
            key = tag + variant
            name = key + ".xml"
            section += f'<w:{kind}Reference w:type="{variant}" r:id="{key}"/>'
            target = name
            relation = kind
            if i == 1:
                if case == "external":
                    target = "https://example.invalid/HEADER_SENTINEL"
                if case == "missing":
                    target = "missing.xml"
                if case == "duplicate":
                    section += section
                if case == "wrong-kind":
                    relation = "footer"
            refs.append((key, relation, target))
            body = (f'<w:r><w:t>{title}・{LABELS[variant]}</w:t></w:r>'
                    '<w:r><w:rPr><w:vanish/></w:rPr><w:t>PRIVATE_SENTINEL</w:t></w:r>')
            if case == "format" and i == 1:
                body = body.replace("<w:r>", '<w:r><w:rPr><w:rFonts w:ascii="Arial"/></w:rPr>', 1)
            table = ""
            if media or (i == 1 and case in ("anchor", "crop", "table", "merged-image")):
                drawing = picture(i).replace("PIC_URI", art + "/picture")
                if boundary:
                    drawing = drawing.replace("1219200", "9753600").replace("304800", "9753600")
                if case == "hidden":
                    drawing = drawing.replace("<w:r>", "<w:r><w:rPr><w:vanish/></w:rPr>")
                if case == "anchor":
                    drawing = anchored(drawing)
                if case == "crop":
                    inset = "10%" if strict else "10000"
                    drawing = drawing.replace("<a:stretch>", f'<a:srcRect l="{inset}"/><a:stretch>')
                if case in ("table", "merged-image"):
                    table = image_table(drawing, case == "merged-image")
                elif case == "media" and i == 1:
                    bold = "<w:r><w:rPr><w:b/></w:rPr><w:t>{}</w:t></w:r>"
                    body += bold.format("A📚") + drawing + bold.format("B")
                else:
                    body += drawing
                # The same local relationship identifier must resolve to two different pixels.
                target = "media/logo." + ext
                stream = BytesIO()
                Image.new("RGB", (128, 32), COLORS[ext]).save(stream, format=ext.upper())
                files["word/" + target] = stream.getvalue()
                if i == 2 and case == "external-image":
                    target = "https://example.invalid/IMAGE_SENTINEL"
                elif i == 2 and case == "missing-image":
                    target = "media/missing.jpeg"
                relationships["word/" + name] = links(("logo", "image", target), namespace=rel)
            parts["word/" + name] = (f"wordprocessingml.{kind}",
                                    f"<w:{tag} {attrs}><w:p>{body}</w:p>{table}</w:{tag}>")
    if case == "pages":
        refs.append(("settings", "settings", "settings.xml"))
        parts["word/settings.xml"] = ("wordprocessingml.settings",
                                      f'<w:settings {attrs}><w:evenAndOddHeaders/></w:settings>')
        section += '<w:titlePg/>'
    paragraphs = ""
    total = {"pages": 3, "inherit": 2, "at-budget": 8, "over-budget": 9}.get(case, 1)
    for index in range(1, total + 1):
        pr = br = ""
        if case == "inherit" and index == 1:
            pr = f"<w:pPr><w:sectPr>{section}</w:sectPr></w:pPr>"
            section = ""
        if index < total and case != "inherit":
            br = '<w:br w:type="page"/>'
        paragraphs += f"<w:p>{pr}<w:r><w:t>本文その{index}</w:t>{br}</w:r></w:p>"
    parts[MAIN] = ("wordprocessingml.document.main",
                   f"<w:document {attrs}><w:body>{paragraphs}<w:sectPr>{section}</w:sectPr></w:body></w:document>")
    relationships[MAIN] = links(*refs, namespace=rel)
    source = package(MAIN, parts, relationships, namespace=rel)
    if not files:
        return source
    buf = BytesIO()
    with ZipFile(BytesIO(source)) as src, ZipFile(buf, "w") as dst:
        for name in src.namelist():
            value = src.read(name)
            if name == "[Content_Types].xml":
                types = "".join(f'<Default Extension="{ext}" ContentType="image/{ext}"/>' for ext in COLORS)
                value = value.replace(b"</Types>", types.encode() + b"</Types>")
            dst.writestr(ZipInfo(name), value, compress_type=ZIP_DEFLATED)
        for name, value in files.items():
            dst.writestr(ZipInfo(name), value, compress_type=ZIP_DEFLATED)
    return buf.getvalue()


def exercise_headers(browser, origin, width):
    if not __debug__ or urlsplit(origin).hostname != "127.0.0.1" or not origin.startswith("http://127.0.0.1:"):
        raise ValueError("requires assertions and a loopback server")
    PROOF.mkdir(exist_ok=True, parents=True)
    ctx = browser.new_context(viewport={"width": width, "height": 840}, service_workers="block")
    ctx.add_cookies([dict(name=COOKIE[0], value=COOKIE[1], url=origin, httpOnly=True, sameSite="Strict")])
    allowed = {origin + item for item in ASSETS}
    errors, cases, shots, pixels = [], [], [], {}
    ctx.route("**/*", lambda r: r.continue_() if r.request.url in allowed and
              r.request.method == "GET" and r.request.post_data_buffer is None else (errors.append("network"), r.abort()))
    ctx.route_web_socket("**/*", lambda sock: (errors.append("websocket"), sock.close()))
    page = ctx.new_page()
    page.add_init_script(OBSERVE + """
    window.Worker = class extends Worker {
      constructor(...args) {
        super(...args);
        this.addEventListener("message", ({data}) => {
          audit.media = data.media?.length || 0;
          audit.pages = data.pages?.length || 0;
        });
      }
    };
    """)
    page.on("pageerror", lambda _: errors.append("pageerror"))
    page.on("console", lambda msg: errors.append("console") if msg.type == "error" or "_SENTINEL" in msg.text else None)
    page.goto(origin)
    root = page.locator("#preview")
    pages = root.locator(".word-page")
    status = page.locator("#status")

    def load(key, blob, bad=False, dom_limit=False):
        before = page.evaluate("audit.responses.length")
        page.locator("#file").set_input_files(dict(name="test.docx", buffer=blob, mimeType="application/octet-stream"))
        expect(status).to_have_attribute("data-state", "error" if bad else "ready", timeout=15000)
        audit = page.evaluate("audit")
        assert audit["leaks"] == audit["violations"] == 0 and not errors, (key, errors)
        assert "_SENTINEL" not in page.content() + page.locator("body").aria_snapshot(), key
        replies = audit["responses"][before:]
        if bad:
            if dom_limit:
                assert replies == [1] and audit["pages"] == 9 and audit["media"] == 2, (key, replies)
            else:
                assert len(replies) == 1 and replies[0] in ("unsupported", "broken"), (key, replies)
            expect(root).to_be_empty()
            expect(root).to_be_hidden()
        else:
            assert replies == [1], (key, replies)
            expect(root).to_be_visible()
        cases.append(key)
        return audit

    def check_pixel(key, canvas, ext):
        expect(canvas).to_be_visible()
        pixel = canvas.evaluate("""c=>Array.from(c.getContext("2d").getImageData(
            Math.floor(c.width/2),Math.floor(c.height/2),1,1).data)""")
        assert pixel[3] == 255 and all(abs(x-y) <= 4 for x,y in zip(pixel, COLORS[ext])), (key, pixel)
        pixels[key + "-" + ext] = pixel

    for strict in (False, True):
        variant = "strict" if strict else "transitional"
        for name, labels in [("media", ["通常"]), ("pages", ["先頭", "偶数", "通常"]),
                             ("inherit", ["通常", "通常"])]:
            key = variant + "-" + name
            load(key, fixture(strict, name))
            expect(pages).to_have_count(len(labels))
            expect(root.locator("canvas")).to_have_count(2 if name == "media" else 0)
            for index, label in enumerate(labels):
                sheet = pages.nth(index)
                expect(sheet).to_contain_text(f"本文その{index + 1}")
                for kind, title, ext in [("header", "上", "png"), ("footer", "下", "jpeg")]:
                    region = sheet.locator(":scope > .word-" + kind)
                    expect(region).to_be_visible()
                    assert region.inner_text().count(title + "・" + label) == 1, key
                    if name == "media":
                        check_pixel(key, region.locator("canvas"), ext)
                        if kind == "header":
                            order = region.locator("p").evaluate("""p => Array.from(p.childNodes, n =>
                              n.nodeName === "CANVAS" ? ["image"] :
                              [n.textContent, Number(getComputedStyle(n.nodeType === Node.ELEMENT_NODE ? n : p).fontWeight) >= 600])""")
                            assert order == [["上・通常", False], ["A📚", True], ["image"], ["B", True]], (key, order)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            path = f"hf-{key}-{width}.png"
            page.screenshot(path=PROOF / path, full_page=True)
            shots.append(path)
        for name in ("anchor", "table", "crop"):
            key = variant + "-" + name
            audit = load(key, fixture(strict, name))
            header = root.locator(".word-page > .word-header")
            expect(header).to_contain_text("上・通常")
            count = 0 if name == "crop" else 1
            assert audit["media"] == count, key
            expect(root.locator("canvas")).to_have_count(count)
            if count:
                check_pixel(key, header.locator("td canvas" if name == "table" else "p canvas"), "png")
            if name == "anchor":
                expect(page.locator(".notice")).to_contain_text("浮動画像は文中に表示")
            if name in ("anchor", "crop"):
                expect(status).to_contain_text("ヘッダーの一部")
                page.locator("#omissions summary").click()
                expect(page.locator("#omissions li")).to_contain_text("ヘッダーの一部")
        hidden = load(variant + "-hidden", fixture(strict, "hidden"))
        assert hidden["media"] == 0
        expect(root.locator("canvas")).to_have_count(0)
        expect(root).to_contain_text("上・通常")
        expect(page.locator("#omissions")).to_have_count(0)
        load(variant + "-format", fixture(strict, "format"))
        expect(status).to_contain_text("ヘッダーの一部")
        page.locator("#omissions summary").click()
        expect(page.locator("#omissions li")).to_contain_text("文書全体")
        expect(page.locator("#omissions li")).to_contain_text("ヘッダーの一部")
        # Two 1024² canvases per page. Two tiny source images are decoded only once.
        limit = load(variant + "-at-budget", fixture(strict, "at-budget"))
        assert limit["media"] == 2 and limit["pages"] == 8
        canvases = root.locator("canvas")
        expect(canvases).to_have_count(16)
        assert canvases.evaluate_all("els=>els.every(c=>c.width===1024 && c.height===1024)")
        load(variant + "-over-budget", fixture(strict, "over-budget"), True, dom_limit=True)
        load(variant + "-recovery", fixture(strict, "media"))
        expect(root.locator("canvas")).to_have_count(2)
        for name in BAD:
            load(variant + "-" + name, fixture(strict, name), True)
        load(variant + "-reselect", word())
        expect(root).to_contain_text("春の読書会")
        assert not root.locator(".word-header,.word-footer,canvas").count()
    ctx.close()
    assert not errors, errors
    return dict(width=width, cases=cases, pixels=pixels, screenshots=shots, errors=errors)


def main():
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(SITE))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        try:
            origin = f"http://127.0.0.1:{server.server_port}/"
            runs = [exercise_headers(browser, origin, w) for w in (1100, 390)]
            result = dict(browser=browser.version, runs=runs, wasm_sha256=sha256((SITE/"engine.wasm").read_bytes()).hexdigest())
            (PROOF/"headers.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()
