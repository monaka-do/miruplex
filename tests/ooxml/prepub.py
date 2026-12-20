"""Common preview safety regression tests, using the release Worker and WASM.
All inputs synthetic. Positive controls are required, including after refusal.
"""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
import re
from threading import Thread
from zipfile import ZipFile

import xlsxwriter
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches
from playwright.sync_api import expect, sync_playwright

from blockers import patch, read
from fixtures import slides, package, links, REL
from preview import ASSETS, COOKIE, Handler, PROOF, SITE


def workbook(case):
    buf = BytesIO()
    with xlsxwriter.Workbook(buf, {"in_memory": True}) as wb:
        sheet = wb.add_worksheet()
        mask = wb.add_format({"num_format": ";;;"})
        if case == "conditional":
            sheet.conditional_format("A1", {"type": "cell", "criteria": ">", "value": 0, "format": mask})
        if case == "row":
            sheet.set_row(0, None, mask)
        if case == "column":
            sheet.set_column(0, 0, 12, mask)
        sheet.write_number(0, 0, 72523, mask if case == "direct" else None)
    raw = buf.getvalue()
    if case in ("row", "column"):
        raw = patch(raw, '<c r="A1" s="1">', '<c r="A1">')
    if case != "plain":
        with ZipFile(BytesIO(raw)) as src:
            assert b';;;' in src.read("xl/styles.xml")
    return raw


def merged(strict, path):
    ns = ("http://purl.oclc.org/ooxml/spreadsheetml/main" if strict else
          "http://schemas.openxmlformats.org/spreadsheetml/2006/main")
    rel = "http://purl.oclc.org/ooxml/officeDocument/relationships" if strict else REL
    main = "xl/workbook.xml"
    row = ' s="1" customFormat="1"' if path == "row" else ""
    col = '<cols><col min="1" max="1" style="1"/></cols>' if path == "column" else ""
    cond = ('<conditionalFormatting sqref="A1"><cfRule type="cellIs" dxfId="0" priority="1" '
            'operator="greaterThan"><formula>0</formula></cfRule></conditionalFormatting>'
            if path == "conditional" else "")
    fmt = '<numFmt numFmtId="164" formatCode=";;;"/>'
    dxfs = f'<dxfs count="1"><dxf>{fmt}</dxf></dxfs>' if cond else ""
    styles = (f'<numFmts count="1">{fmt}</numFmts><cellXfs count="2"><xf/>'
              '<xf numFmtId="164" applyNumberFormat="1"/></cellXfs>' if row or col else
              '<cellXfs count="1"><xf numFmtId="0"/></cellXfs>')
    return package(main, {
        main: ("spreadsheetml.sheet.main", f'<workbook xmlns="{ns}" xmlns:r="{rel}">'
               '<sheets><sheet name="表" sheetId="1" r:id="s"/></sheets></workbook>'),
        "xl/s.xml": ("spreadsheetml.worksheet", f'<worksheet xmlns="{ns}">{col}<sheetData>'
                     f'<row r="1"{row}><c r="A1"><v>72523</v></c></row></sheetData>'
                     f'<mergeCells><mergeCell ref="A1:C2"/></mergeCells>{cond}</worksheet>'),
        "xl/styles.xml": ("spreadsheetml.styles", f'<styleSheet xmlns="{ns}">{styles}{dxfs}</styleSheet>'),
    }, {main: links(("s","worksheet","s.xml"), ("style","styles","styles.xml"), namespace=rel)}, namespace=rel)


def dates(strict, epoch):
    sheet = patch(merged(strict, "plain"), '<mergeCells><mergeCell ref="A1:C2"/></mergeCells>', '')
    sheet = patch(sheet, '<sheets>', f'<workbookPr date1904="{int(epoch)}"/><sheets>')
    sheet = patch(sheet, '<cellXfs count="1"><xf numFmtId="0"/></cellXfs>',
                  '<numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/></numFmts>'
                  '<cellXfs count="2"><xf/><xf numFmtId="164" applyNumberFormat="1"/></cellXfs>')
    cells = ''.join(f'<c r="{col}1" s="1"><v>{serial}</v></c>'
                    for col, serial in zip("ABC", [59,60,61], strict=True))
    return patch(sheet, '<c r="A1"><v>72523</v></c>', cells + '<c r="D1"><v>72523</v></c>')


def deck(outside, text):
    doc = Presentation()
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    left = doc.slide_width + Inches(1) if outside else Inches(1)
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, Inches(1), Inches(2), Inches(1))
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string("335577")
    if text:
        shape.text = text
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def examples():
    # Expected value = refusal, or the complete sequence of colors/tokens to retain.
    for case in ("direct", "row", "column", "conditional", "plain"):
        yield "xlsx-"+case, workbook(case), "A1:H20", case == "plain"
    for strict in (False, True):
        tag = "strict" if strict else "transitional"
        for path in ("row", "column", "conditional", "plain"):
            yield f"xlsx-{tag}-merged-{path}", merged(strict,path), "B2:C2", path == "plain"
        zeros = patch(merged(strict, "plain"), "<sheetData>",
                      '<sheetViews><sheetView workbookViewId="0" showZeros="0"/></sheetViews><sheetData>')
        zeros = patch(zeros, '<mergeCells><mergeCell ref="A1:C2"/></mergeCells>', '')
        zeros = patch(zeros, '<c r="A1"><v>72523</v></c>',
                      '<c r="A1"><v>0</v></c><c r="B1"><f>1-1</f><v>0</v></c>'
                      '<c r="C1" t="inlineStr"><is><t>0</t></is></c><c r="D1"><v>72523</v></c>'
                      '<c r="E1"><f>1+1</f><v>17</v></c><c r="F1"><f>1+1</f></c>'
                      '<c r="G1" t="e"><f>1/0</f><v>#DIV/0!</v></c>')
        yield f"xlsx-{tag}-zeros", zeros, "A1:H20", True
        for flag, attr in (("on", ' showZeros="1"'), ("default", "")):
            yield f"xlsx-{tag}-{flag}-zeros", patch(zeros, ' showZeros="0"', attr), "A1:H20", True
        for epoch in (False, True):
            yield f"xlsx-{tag}-dates-{1904 if epoch else 1900}", dates(strict, epoch), "A1:H20", True
        inside = slides(strict=strict, caption="<a:r><a:t>LABEL72523</a:t></a:r>")
        moved = patch(inside, f'x="{9525*230}"', f'x="{9525*500}"')
        root = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><cSld><spTree>'
        shifted = patch(inside, root, root +
                        '<mc:AlternateContent><mc:Choice Requires="a"><grpSpPr><a:xfrm>'
                        '<a:off x="5000000" y="0"/><a:ext cx="3810000" cy="2857500"/>'
                        '<a:chOff x="0" y="0"/><a:chExt cx="3810000" cy="2857500"/>'
                        '</a:xfrm></grpSpPr></mc:Choice><mc:Fallback/></mc:AlternateContent>')
        yield f"ppt-{tag}-mce-transform", shifted, "", False
        yield f"ppt-{tag}-only-chart", moved, "", ["3366CC","chart"]
        label = patch(inside, f'x="{9525*60}"', f'x="{9525*600}"')
        yield f"ppt-{tag}-only-label", label, "", ["3366CC","22AA66"]
        moved = patch(moved, f'x="{9525*60}"', f'x="{9525*600}"')
        partial_shape = patch(inside, f'x="{9525*230}"', f'x="{9525*399}"')
        yield f"ppt-{tag}-partial", partial_shape, "", False
        yield f"ppt-{tag}-outside", moved, "", ["3366CC"]
        yield f"ppt-{tag}-inside", inside, "", ["3366CC", "chart", "22AA66"]
    yield "ppt-outside", deck(True, "LABEL72523"), "", []
    yield "ppt-blank", deck(False, ""), "", ["335577"]
    yield "ppt-visible", deck(False, "みなと"), "", ["335577"]


ZERO_ROW = ["", "", "0", "72523", "17", "未計算", "#DIV/0!"]


def expected_cells(key):
    if key.endswith("-dates-1904"):
        return ["1904-02-29","1904-03-01","1904-03-02","72523"]
    if key.endswith("-dates-1900"):
        if "-strict-" in key:
            return ["1900-02-27","1900-02-28","1900-03-01","72523"]
        return ["1900-02-28","1900-02-29","1900-03-01","72523"]
    if not key.endswith("-zeros"):
        return ["72523"]
    return ["0", "0"] + ZERO_ROW[2:] if key.endswith(("-on-zeros", "-default-zeros")) else ZERO_ROW


def verify(key, answer, expected):
    if expected is False:
        assert answer == {"error":"unsupported"}, (key, answer.get("error"))
    elif key.startswith("xlsx"):
        assert answer["kind"] == 2 and [c["text"] for c in answer["cells"]] == expected_cells(key), key
    else:
        assert answer["kind"] == 3
        items = answer["items"]
        assert [i.get("color",i["type"]) for i in items] == expected, key
        assert [i["series"] for i in items if "series" in i] == ([[[12],[-2.5]]] if "chart" in expected else [])
        assert [i["text"] for i in items if "text" in i] == (
            ["みなと"] if key=="ppt-visible" else ["LABEL72523"] if key.endswith(("-inside","-only-label")) else []), key


def check(browser, origin, cases, answers, width):
    ctx = browser.new_context(viewport={"width":width, "height":840},service_workers="block")
    ctx.add_cookies([dict(name=COOKIE[0],value=COOKIE[1],url=origin)])
    allowed = {origin + k for k in ASSETS}
    errors = []
    ctx.route("**/*", lambda r: r.continue_() if r.request.url in allowed and r.request.method=="GET"
              else (errors.append("network"),r.abort()))
    page = ctx.new_page()
    page.on("pageerror",lambda _:errors.append("pageerror"))
    page.add_init_script("""window.Worker=class extends Worker { constructor(...a){
        super(...a);this.addEventListener('message',e=>window.responses.push(e.data));}}""")
    page.goto(origin)
    page.locator("#file:enabled").wait_for(state="attached")
    for phrase in ("自動改ページは再現しません","埋め込まれた PNG","再計算しません","軸・単位・凡例"):
        expect(page.locator("#formats")).to_contain_text(phrase)
        expect(page.locator("#file")).to_have_accessible_description(re.compile(phrase))
    preview = page.locator("#preview")
    result = []
    for (key,blob,area,expected),answer in zip(cases,answers,strict=True):
        page.evaluate("window.responses=[]")
        name = "test.xlsx" if area else "test.pptx"
        page.locator("#file").set_input_files(dict(name=name,mimeType="application/octet-stream",buffer=blob))
        def wait():
            page.locator('#status[data-state="ready"],#status[data-state="error"]').wait_for(timeout=15000)
            assert len(page.evaluate("responses"))==1, key
        wait()
        if area=="B2:C2":
            # Check the initial wider range too, before the clipped request.
            first, = page.evaluate("responses")
            verify(key,first,expected)
            assert expected or "72523" not in preview.text_content()
            page.evaluate("window.responses=[]")
            page.locator("#range").fill(area)
            page.locator("#apply").click()
            wait()
        assert page.evaluate("responses")==[answer], key
        assert preview.is_visible()==(expected is not False), key
        selected = preview.evaluate("""e=>{let s=getSelection();s.selectAllChildren(e);
            let v=s.toString();s.removeAllRanges();return v}""")
        channels = [preview.inner_text(),selected,preview.aria_snapshot()]
        if expected is False:
            assert not preview.inner_html() and not selected, key
        if expected is not False:
            notice = page.locator("#status").inner_text()
            assert ("再計算していません" if area else "軸・単位・凡例") in notice, key
        if key.endswith("-zeros") or "-dates-" in key:
            cells = expected_cells(key)
            assert preview.locator("tbody tr").first.locator("td").all_text_contents() == cells + [""]*(8-len(cells))
        if key.endswith("-zeros"):
            assert preview.get_by_role("cell", name="0", exact=True).count() == expected_cells(key).count("0")
        visible = expected is True or key.endswith(("-inside","-only-label"))
        chart = key.endswith(("-inside","-only-chart"))
        for i, value in enumerate(channels):
            # AX includes both row names and cell names in tables.
            assert ("72523" in value) == visible, key
            if i < 2 or not area:
                assert value.count("72523")==int(visible), key
            assert value.count("みなと")==int(key=="ppt-visible"), key
            assert ("-2.5" in value)==chart, key
            if chart:
                assert value.index("系列 1") < value.index("系列 2"), key
        if not area and expected is not False:
            colors = preview.locator("polygon").evaluate_all("ps=>ps.map(p=>p.getAttribute('fill').slice(1).toUpperCase())")
            assert colors==["FFE4B7" if c=="chart" else c for c in expected], key
        if key in ("ppt-visible","xlsx-plain","ppt-transitional-inside"):
            page.screenshot(path=PROOF/f"prepub-{key}-{width}.png",full_page=True)
        assert not errors, (key, errors)
        result.append(dict(case=key,range=area,status=answer.get("error","ready")))
    ctx.close()
    return result


def main():
    if not __debug__:
        raise RuntimeError("assertions required")
    PROOF.mkdir(parents=True,exist_ok=True)
    cases = list(examples())
    answers = read(False, [(166 if area else 167,blob,area) for _,blob,area,_ in cases])
    for (key,_,_,expected),answer in zip(cases,answers,strict=True):
        verify(key,answer,expected)
    def hashes():
        return {p.name:sha256(p.read_bytes()).hexdigest() for p in SITE.iterdir() if p.is_file()}
    assets = hashes()
    with ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(SITE))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever,daemon=True).start()
        origin=f"http://127.0.0.1:{server.server_port}/"
        browser=pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        results={w:check(browser,origin,cases,answers,w) for w in (390,1100)}
        version=browser.version
        browser.close()
    assert hashes()==assets
    proof=dict(assets=assets,browser=version,runs=results,wasm=len(cases),
               channels=["worker","DOM","selection","aria_snapshot"])
    (PROOF/"prepub.json").write_text(json.dumps(proof,ensure_ascii=False,indent=2)+"\n")
    print("PASS prepub",len(cases),"inputs, 2 widths")


if __name__=="__main__":
    main()
