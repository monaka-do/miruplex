"""Browser checks against a loopback-only build and generated Office packages."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import os
from threading import Thread
from zipfile import ZipFile, ZIP_DEFLATED

from playwright.sync_api import expect, sync_playwright
from build import OUT, SITE

NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"


def docx(body, ns=NS, content=MAIN):
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", f"""
        <Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
          <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
          <Override PartName="/word/document.xml" ContentType="{content}"/>
        </Types>""")
        archive.writestr("_rels/.rels", f"""
        <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
          <Relationship Id="r1" Type="{REL}/officeDocument" Target="word/document.xml"/>
        </Relationships>""")
        archive.writestr("word/document.xml",
                         f'<w:document xmlns:w="{ns}" xmlns:r="{REL}"><w:body>{body}</w:body></w:document>')
        archive.writestr("word/_rels/document.xml.rels", f"""
        <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
          <Relationship Id="r2" Type="{REL}/hyperlink" Target="https://invalid.example/" TargetMode="External"/>
        </Relationships>""")
    return stream.getvalue()


def sample():
    body = """<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>海辺の図書室　春の活動報告</w:t></w:r></w:p>
    <w:p><w:r><w:t>桜の季節に合わせて、今年も</w:t></w:r>
    <w:r><w:rPr><w:b/></w:rPr><w:t>朝の読書会</w:t></w:r>
    <w:r><w:t>を開きました。参加者が持ち寄った本をきっかけに、地元の風景を語り合いました。</w:t></w:r></w:p>
    <w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t>月ごとの参加状況</w:t></w:r></w:p>
    <w:tbl>"""
    for i, row in enumerate([("開催月", "テーマ", "参加人数"), ("3月", "海の生き物", "18人"), ("4月", "丘の上の桜", "24人")]):
        style = "" if i else "<w:rPr><w:b/></w:rPr>"
        body += "<w:tr>" + "".join(f"<w:tc><w:p><w:r>{style}<w:t>{s}</w:t></w:r></w:p></w:tc>" for s in row) + "</w:tr>"
    return docx(body + """</w:tbl><w:p><w:r><w:rPr><w:i/></w:rPr><w:t>次回は5月の第2土曜日です。</w:t>
        <w:br/><w:t>お気に入りの一冊をお持ちください。</w:t></w:r></w:p>""")


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check():
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(SITE))) as http, sync_playwright() as pw:
        Thread(target=http.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{http.server_port}/"
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        page = browser.new_page(viewport={"width":1100, "height":880})
        unexpected = []
        allowed = {origin + s for s in ("", "word.css", "worker.js", "word.js", "word.wasm")}

        def local(route):
            if route.request.url in allowed:
                route.continue_()
            else:
                unexpected.append(route.request.url)
                route.abort()

        page.context.route("**/*", local)
        page.on("pageerror", lambda e: unexpected.append(str(e)))
        page.goto(origin)
        status = page.locator("output")

        def load(blob):
            page.locator("input").set_input_files(dict(name="sample.docx", mimeType="application/octet-stream", buffer=blob))

        good = sample()
        (OUT/"sample.docx").write_bytes(good)
        load(good)
        expect(status).to_contain_text("簡易表示")
        expect(page.locator("h1")).to_have_text("海辺の図書室　春の活動報告")
        expect(page.locator("h2")).to_have_count(1)
        expect(page.locator("article > p b")).to_have_text("朝の読書会")
        expect(page.locator("td")).to_have_count(9)
        assert "\n" in page.locator("i").inner_text()
        for width in (1100, 390):
            page.set_viewport_size({"width":width, "height":880})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=OUT/f"word-{width}.png", full_page=True)
        load(docx("""<w:p><w:hyperlink r:id="r2"><w:r><w:t>&lt;img src="https://invalid.example/"&gt;</w:t>
             <w:drawing/></w:r></w:hyperlink></w:p>"""))
        expect(status).to_contain_text("部分表示")
        expect(page.locator("article")).to_contain_text("<img")
        expect(page.locator("article img,article a,article script")).to_have_count(0)
        load(docx("<w:p><w:r><w:rPr><w:b w:val='0'/></w:rPr><w:t>本文</w:t></w:r></w:p>",
                  ns="http://purl.oclc.org/ooxml/wordprocessingml/main"))
        expect(page.locator("article p")).to_have_text("本文")
        expect(page.locator("article b")).to_have_count(0)
        for bad in [b"broken", docx("<w:p><w:r><w:t><w:x/></w:t></w:r></w:p>"),
                    docx("<w:tbl><w:tr>"+"<w:tc/>"*65+"</w:tr></w:tbl>"), docx("", ns="wrong"), docx("", content="application/xml"),
                    docx("<w:p/>"*10001), docx("<w:p><w:r><w:t>"+"a"*1048577+"</w:t></w:r></w:p>")]:
            load(bad)
            expect(status).to_contain_text("開けません")
            expect(page.locator("article")).to_be_hidden()
        load(b"a"*(8*1024**2+1))
        expect(status).to_contain_text("8 MiB")
        load(docx("<w:p/>"*9000))
        load(good)
        expect(page.locator("h1")).to_have_count(1)
        expect(page.locator("article > p")).to_have_count(2)
        assert not unexpected, unexpected
        print("PASS", browser.version, "DOCX / HTML / limits / external resources / replacement")
        browser.close()
        http.shutdown()


if __name__ == "__main__":
    check()
