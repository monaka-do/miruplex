"""Compare synthetic DOCX semantics with the current HTML. Exit 1 on mismatch."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
from threading import Thread
from zipfile import ZipFile, ZIP_DEFLATED

from playwright.sync_api import expect, sync_playwright
from build import OUT
from check import NS, REL, SITE, Quiet, docx, sample


def with_part(body, part, xml):
    """Add a referenced numbering or styles part to the small DOCX fixture."""
    return add_part(docx(body), part, xml)


def add_part(blob, part, xml):
    stream = BytesIO()
    with ZipFile(BytesIO(blob)) as src, ZipFile(stream, "w", ZIP_DEFLATED) as dst:
        for name in src.namelist():
            data = src.read(name).decode()
            if name == "[Content_Types].xml":
                data = data.replace("</Types>", f'<Override PartName="/word/{part}.xml" '
                                    f'ContentType="application/vnd.openxmlformats-officedocument.'
                                    f'wordprocessingml.{part}+xml"/></Types>')
            elif name == "word/_rels/document.xml.rels":
                data = data.replace("</Relationships>", f'<Relationship Id="r-{part}" Type="{REL}/{part}" '
                                    f'Target="{part}.xml"/></Relationships>')
            dst.writestr(name, data)
        dst.writestr(f"word/{part}.xml", xml)
    return stream.getvalue()


def alternate_docx():
    # The unknown extension cannot be selected. The fallback hides the text.
    alternate = """<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
       xmlns:x="urn:unknown"><mc:Choice Requires="x"><x:prop/></mc:Choice>
       <mc:Fallback><w:vanish/></mc:Fallback></mc:AlternateContent>"""
    return docx(f'<w:p><w:r><w:rPr>{alternate}</w:rPr><w:t>SECRET</w:t></w:r></w:p>')


def controls():
    def wrap(content):
        return ('<w:sdt><w:sdtPr><w:alias w:val="SECRET"/><w:showingPlcHdr/></w:sdtPr>'
                f'<w:sdtContent>{content}</w:sdtContent></w:sdt>')

    title = wrap('<w:p><w:r><w:t>企画</w:t></w:r></w:p>')
    line = wrap('<w:r><w:t>読書会</w:t></w:r>'
                '<w:r><w:rPr><w:vanish/></w:rPr><w:t>SECRET</w:t></w:r>')
    first = wrap('<w:tc><w:p><w:r><w:t>会場</w:t></w:r></w:p></w:tc>')
    return docx(f'{title}<w:p>{line}</w:p><w:tbl><w:tblGrid><w:gridCol/><w:gridCol/></w:tblGrid>'
                f'<w:tr>{first}<w:tc><w:p><w:r><w:t>図書室</w:t></w:r></w:p></w:tc></w:tr>'
                '</w:tbl>')


def style_bullet():
    body = "".join(f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
                   f'<w:r><w:t>{text}</w:t></w:r></w:p>'
                   for style, text in [('Subtitle', '持ち物'), ('List', '筆記用具')])
    styles = f"""<w:styles xmlns:w="{NS}">
      <w:style w:type="paragraph" w:styleId="Subtitle"><w:pPr><w:numPr>
        <w:ilvl w:val="1"/></w:numPr></w:pPr></w:style>
      <w:style w:type="paragraph" w:styleId="List"><w:pPr><w:numPr>
        <w:numId w:val="1"/></w:numPr></w:pPr></w:style></w:styles>"""
    numbering = f"""<w:numbering xmlns:w="{NS}">
      <w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/>
      <w:numFmt w:val="bullet"/><w:pStyle w:val="List"/><w:lvlText w:val="&#xF0B7;"/>
      <w:rPr><w:rFonts w:ascii="Symbol"/></w:rPr></w:lvl></w:abstractNum>
      <w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>"""
    return add_part(with_part(body, "styles", styles), "numbering", numbering)


def fixtures():
    yield "controls", controls()
    yield "styleBullet", style_bullet()
    yield "basic", sample()
    yield "deletedRow", docx("""<w:tbl><w:tr><w:trPr><w:del w:id="1" w:author="A"/></w:trPr>
      <w:tc><w:p><w:r><w:t>DELETED</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:p><w:r><w:t>公開</w:t></w:r></w:p></w:tc></w:tr></w:tbl>""")
    yield "fieldCode", docx("""<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>
      <w:r><w:t>HIDDEN</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>
      <w:r><w:t>公開</w:t></w:r></w:p>""")
    yield "hidden", docx("""<w:p><w:r><w:t>公開</w:t></w:r>
      <w:r><w:rPr><w:vanish/></w:rPr><w:t>非表示</w:t></w:r></w:p>""")
    yield "styled", with_part("""<w:p><w:r><w:t>公開</w:t></w:r>
      <w:r><w:rPr><w:rStyle w:val="Hide"/></w:rPr><w:t>非表示</w:t></w:r></w:p>""",
      "styles", f"""<w:styles xmlns:w="{NS}"><w:style w:type="character" w:styleId="Hide">
      <w:name w:val="Hide"/><w:rPr><w:vanish/></w:rPr></w:style></w:styles>""")
    yield "revision", docx("""<w:p><w:r><w:t>期限</w:t></w:r>
      <w:del w:id="1" w:author="A"><w:r><w:delText>昨日</w:delText></w:r></w:del>
      <w:ins w:id="2" w:author="B"><w:r><w:t>明日</w:t></w:r></w:ins></w:p>""")
    yield "numbering", with_part("".join(f"""<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/>
      <w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>"""
      for text in ("確認", "承認")), "numbering", f"""<w:numbering xmlns:w="{NS}">
      <w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="3"/>
      <w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>
      <w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>""")
    yield "merge", docx("""<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/><w:gridCol/></w:tblGrid>
      <w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr><w:p><w:r><w:t>担当</w:t></w:r></w:p></w:tc>
      <w:tc><w:p><w:r><w:t>金額</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:p><w:r><w:t>東</w:t></w:r></w:p></w:tc>
      <w:tc><w:p><w:r><w:t>西</w:t></w:r></w:p></w:tc>
      <w:tc><w:p><w:r><w:t>50円</w:t></w:r></w:p></w:tc></w:tr></w:tbl>""")


def observe(page, key):
    article = page.locator("article")
    selection = article.evaluate("""node => {
        const s = getSelection();
        s.selectAllChildren(node);
        const result = s.toString();
        s.removeAllRanges();
        return result;
    }""")
    return dict(key=key, width=page.evaluate("innerWidth"), text=article.text_content(),
                visible=article.is_visible(), reply=page.evaluate("window.lastReply"),
                selection=selection, aria=page.locator("body").aria_snapshot(),
                notice=page.locator("output").inner_text(),
                items=article.locator('ol[start="3"] > li').all_text_contents(),
                cells=article.locator("tr").evaluate_all(
                    "rows=>rows.map(row=>Array.from(row.cells,c=>[c.textContent,c.colSpan]))"))


def evaluate(page, key, blob, observations):
    page.locator("input").set_input_files(dict(name=key+".docx", mimeType="application/octet-stream", buffer=blob))
    notice = page.locator("output")
    expect(notice).not_to_contain_text("読み込み中", timeout=15000)
    article = page.locator("article")
    measured = observe(page, key)
    observations.append(measured)
    text = measured["text"]
    spans = article.locator("tr:first-child td").evaluate_all("cells=>cells.map(c=>c.colSpan)")
    cells = measured["cells"]
    checks = {
        "controls": text == "企画読書会会場図書室" and cells == [[["会場", 1], ["図書室", 1]]]
                    and "SECRET" not in str(measured),
        "styleBullet": "".join(text.split()) == "持ち物•筆記用具",
        "basic": article.locator("h1").count() == 1 and article.locator("td").count() == 9 and "24人" in text,
        "deletedRow": cells == [[["公開", 1]]],
        "fieldCode": text == "公開" and "フィールド" in measured["notice"],
        "hidden": text == "公開",
        "styled": text == "公開",
        "revision": text == "期限明日",
        "numbering": measured["items"] == ["確認", "承認"]
                     or "".join(text.split()) == "3.確認4.承認",
        "merge": cells == [[["担当", 2], ["金額", 1]], [["東", 1], ["西", 1], ["50円", 1]]],
    }
    ok = checks[key] and article.is_visible()
    if key in ("hidden", "styled", "revision", "fieldCode", "deletedRow"):
        forbidden = {"deletedRow":"DELETED", "fieldCode":"HIDDEN", "revision":"昨日"}.get(key, "非表示")
        reply, selection = measured["reply"], measured["selection"]
        ok &= bool(reply and "blocks" in reply and text in selection)
        ok &= all(forbidden not in value for value in (str(reply), selection, measured["aria"]))
    print(key, "PASS" if ok else "FAIL", spans)
    if key != "basic":
        page.screenshot(path=OUT/f"{key}-{page.viewport_size['width']}.png", full_page=True)
    return ok


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--report", type=Path, help="Synthetic observations for the verification harness")
    args = cli.parse_args()
    observations = []
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(SITE))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}/"
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        print(browser.version)
        failures = 0
        for width in (1100, 390):
            print("width", width)
            page = browser.new_page(viewport={"width":width, "height":880}, service_workers="block")
            page.context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin) else r.abort())
            page.add_init_script("""window.Worker = class extends Worker {
                constructor(...args) {
                    super(...args);
                    window.lastReply = null;
                    this.addEventListener("message", e => window.lastReply = e.data);
                }
            }""")
            page.goto(origin)
            for key, blob in fixtures():
                failures += not evaluate(page, key, blob, observations)
            page.locator("input").set_input_files(dict(
                name="alternate.docx", mimeType="application/octet-stream", buffer=alternate_docx()))
            expect(page.locator("output")).to_contain_text("開けません")
            expect(page.locator("article")).to_be_empty()
            assert "SECRET" not in page.locator("body").aria_snapshot()
            observations.append(observe(page, "alternate"))
            print("alternate PASS (rejected)")
            page.close()
        browser.close()
        server.shutdown()
    if args.report:
        args.report.write_text(json.dumps(observations), encoding="utf-8")
    print("Failed checks", failures)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
