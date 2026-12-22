"""Paired, small Strict / Transitional probes for the common browser renderer."""
from functools import partial
from io import BytesIO
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import sync_playwright

from fixtures import REL, package, slides
from office import assets, mutate
from prepub import merged
from preview import ASSETS, COOKIE, Handler, SITE
from word_gate import AUDIT

OUT = Path(__file__).resolve().parents[2] / "target/iso-refresh"


def stable(blob):
    # Mutated fixtures carry the current ZIP time. Fix it before hashing or loading.
    out = BytesIO()
    with ZipFile(BytesIO(blob)) as doc, ZipFile(out, "w") as dst:
        for name in doc.namelist():
            dst.writestr(ZipInfo(name), doc.read(name), compress_type=ZIP_DEFLATED)
    return out.getvalue()


def word(strict, case):
    ns = ("http://purl.oclc.org/ooxml/wordprocessingml/main" if strict else
          "http://schemas.openxmlformats.org/wordprocessingml/2006/main")
    rel = "http://purl.oclc.org/ooxml/officeDocument/relationships" if strict else REL
    settings = {
        "base": "",
        "align": '<w:jc w:val="center"/>',
        "gap": '<w:spacing w:before="240"/>',
        "line": '<w:spacing w:line="276" w:lineRule="auto"/>',
        "indent": '<w:ind w:firstLine="360"/>',
        "break": '<w:pageBreakBefore/>',
        "off": '<w:pageBreakBefore w:val="0"/>',
        "unsafe": '<w:ind w:firstLine="99999999999"/>',
        "all": '<w:spacing w:before="240" w:line="276"/><w:ind w:firstLine="360"/><w:jc w:val="start"/>',
    }
    settings["reverse"] = settings["gap"]
    settings.update({a: f'<w:jc w:val="{a}"/>' for a in ("start", "end", "both")})
    prev = '<w:pPr><w:spacing w:after="180"/></w:pPr>' if case == "all" else ""
    if case == "reverse":
        prev = '<w:pPr><w:spacing w:after="360"/></w:pPr>'
    xml = (f'<w:document xmlns:w="{ns}"><w:body><w:p>{prev}<w:r><w:t>週次報告</w:t></w:r></w:p>'
           f'<w:p><w:pPr>{settings[case]}</w:pPr><w:r><w:t>第一倉庫</w:t></w:r>'
           '<w:r><w:rPr><w:vanish/></w:rPr><w:t>PRIVATE_SENTINEL</w:t></w:r></w:p>'
           '<w:p><w:r><w:t>出庫済み</w:t></w:r></w:p></w:body></w:document>')
    if case == "indent":
        xml = xml.replace("第一倉庫", "第一倉庫</w:t><w:br/><w:t>第一倉庫")
    main = "word/document.xml"
    return package(main, {main: ("wordprocessingml.document.main", xml)}, {}, namespace=rel)


def sheet(strict, case):
    ss = '<cellXfs count="1"><xf numFmtId="0"/></cellXfs>'
    data = '<c r="A1"><v>72523</v></c>'
    if case in ("boolean", "invalid"):
        raw = "2" if case == "invalid" else "0"
        cells = (f'<c r="A1" t="b"><v>{raw}</v></c>'
                 '<c r="B1" t="b"><f>IF(1,1,"CODE_SENTINEL")</f><v>1</v></c>')
        style = ss
    else:
        cells = ('<c r="A1" t="inlineStr"><is><t>第一倉庫から第二倉庫へ振替出庫</t></is></c>'
                 '<c r="B1" t="inlineStr"><is><t>済</t></is></c>')
        if case.startswith("manual"):
            cells = cells.replace("<t>第一倉庫から第二倉庫へ振替出庫", '<t xml:space="preserve"> 港\n町 ')
        flag = int(case in ("wrap", "manual-on"))
        italic = "<i/>" if case == "italic" else '<i val="0"/>'
        style = (f'<fonts count="1"><font>{italic}</font></fonts>'
                 f'<cellXfs count="1"><xf numFmtId="0" fontId="0" applyFont="1" applyAlignment="1">'
                 f'<alignment wrapText="{flag}"/></xf></cellXfs>')
    return mutate(merged(strict, "plain"), {
        "xl/styles.xml": [(ss, style)],
        "xl/s.xml": [(data, cells), ('<mergeCells><mergeCell ref="A1:C2"/></mergeCells>', ""),
                     ("<sheetData>", '<cols><col min="1" max="2" width="10" customWidth="1"/></cols><sheetData>'
                      if case not in ("boolean", "invalid") else "<sheetData>")]})


def presentation(strict, case):
    size = {"multi": 750, "small": 1200, "large": 1800, "break": 1200, "overflow": 4000, "invalid": 99}.get(case)
    padding = {"multi": 0, "zero": 0, "default": 91440, "wide": 2000000, "thin": 632459}.get(case)
    props = "" if size is None else f'<a:rPr sz="{size}"/>'
    text = "倉庫別予算" if case == "overflow" else "港"
    content = f'<a:pPr algn="l"/><a:r>{props}<a:t>{text}</a:t></a:r>'
    if case == "break":
        content += f'<a:br/><a:r>{props}<a:t>町</a:t></a:r>'
    if case == "multi":
        content = content.replace('algn="l"', 'algn="ctr"')
        content += (f'<a:br/><a:br/><a:r>{props}<a:t>町</a:t></a:r>'
                    f'</a:p><a:p><a:pPr algn="ctr"/><a:r>{props}<a:t>店</a:t></a:r>')
    left = "" if padding is None else f' lIns="{padding}"'
    style = '<style><a:fontRef idx="minor"><a:srgbClr val="112233"/></a:fontRef></style>'
    return mutate(slides(strict=strict, caption=content), {"ppt/slide.xml": [
        ("<txBody><a:bodyPr/>", f'{style}<txBody><a:bodyPr{left}/>')]})


CASES = [
    ("docx", word, "base align start end both gap reverse line indent break off unsafe all"),
    ("xlsx", sheet, "boolean invalid italic plain wrap manual-off manual-on"),
    ("pptx", presentation, "base small large break zero default multi wide overflow invalid"),
]


def measure(root, ext, key):
    if ext == "docx":
        p = root.locator("p")
        middle = "第一倉庫\n第一倉庫" if key == "indent" else "第一倉庫"
        assert p.all_text_contents() == ["週次報告", middle, "出庫済み"]
        return p.nth(1).evaluate("""e=>{
            const c=getComputedStyle(e);
            const r=document.createRange();
            r.selectNodeContents(e);
            const rects=Array.from(r.getClientRects()).filter(x=>x.width>0);
            return {delta:rects[0].x-rects.at(-1).x, align:c.textAlign, gap:e.previousElementSibling ?
                e.getBoundingClientRect().top-e.previousElementSibling.getBoundingClientRect().bottom : null,
                line:parseFloat(c.lineHeight)/parseFloat(c.fontSize), indent:parseFloat(c.textIndent),
                pages:document.querySelectorAll('.word-page').length};
        }""")
    if ext == "xlsx":
        return root.locator("tbody tr").first.locator("td").evaluate_all("""cells=>cells.slice(0,2).map(e=>{
            const c=getComputedStyle(e), r=document.createRange();
            // A Range around a scroll container also reports the container box.
            const node=document.createTreeWalker(e,NodeFilter.SHOW_TEXT).nextNode();
            r.selectNodeContents(node);
            const box=node.parentElement;
            return {text:e.textContent, align:c.textAlign, italic:c.fontStyle,
                scrollable:getComputedStyle(box).overflowX==="auto" && box.scrollWidth>box.clientWidth,
                lines:new Set(Array.from(r.getClientRects(),x=>x.y)).size,
                noOverflow:box.scrollWidth<=box.clientWidth+1, fits:e.scrollWidth<=e.clientWidth+1};
        })""")
    return dict(labels=root.locator("text.slide-label").evaluate_all("""nodes=>nodes.map(e=>[
        e.textContent,+e.getAttribute('font-size'),+e.getAttribute('x'),+e.getAttribute('y')])"""),
                extra=root.locator("p").all_text_contents())


def validate(ext, cases):
    if ext == "docx":
        assert [cases[k]["align"] for k in ("start", "end", "both")] == ["start", "end", "justify"]
        assert abs(cases["reverse"]["gap"] - 24) < .2
        assert abs(cases["indent"]["delta"] - 24) < .2
        assert cases["align"]["align"] == "center"
        assert abs(cases["line"]["line"] - 1.15) < .01
        assert cases["indent"]["indent"] == 24
        assert cases["break"]["pages"] == 2 and cases["off"]["pages"] <= 1
        for case in ("gap", "all"):
            assert abs(cases[case]["gap"] - 16) < .2
        assert cases["all"]["indent"] == 24
    elif ext == "xlsx":
        boolean = cases["boolean"]
        assert [c["text"] for c in boolean] == ["FALSE", "TRUE"]
        assert all(c["align"] == "center" for c in boolean)
        assert cases["italic"][0]["italic"] == "italic"
        assert cases["plain"][0]["italic"] == "normal"
        for case in ("manual-off", "manual-on"):
            cell = cases[case][0]
            assert cell["text"] == " 港\n町 " and cell["lines"] == 2
        assert cases["wrap"][0]["noOverflow"]
        for case in ("wrap", "plain", "italic"):
            a, b = cases[case]
            assert a["text"] == "第一倉庫から第二倉庫へ振替出庫" and b["text"] == "済"
            assert a["scrollable"] == (case != "wrap")
            assert a["fits"] and (a["lines"] > 1 if case == "wrap" else a["lines"] == 1)
    else:
        for key, size in (("small", 16), ("large", 24)):
            assert cases[key]["labels"][0][:2] == ["港", size]
        a, b = cases["break"]["labels"]
        assert a[:2] == ["港", 16] and b[:2] == ["町", 16] and a[3] < b[3]
        assert [cases[k]["labels"][0][2] for k in ("base", "zero", "default")] == [9.6, 0, 9.6]
        multi = [v for v in cases["multi"]["labels"] if v[0]]
        assert [v[0] for v in multi] == ["港", "町", "店"]
        assert all(v[1] == 10 and abs(v[2]-33.2) < .01 for v in multi)
        assert [round(v[3]-multi[0][3], 2) for v in multi] == [0, 24, 36]
        for key, text in (("wide", "港"), ("thin", "港"), ("overflow", "倉庫別予算")):
            assert not cases[key]["labels"] and any(text in s for s in cases[key]["extra"])


def run(browser, url, width, before, out):
    context = browser.new_context(viewport={"width": width, "height": 800}, service_workers="block")
    context.add_cookies([dict(name=COOKIE[0], value=COOKIE[1], url=url, httpOnly=True, sameSite="Strict")])
    errors = []

    def guard(route):
        if route.request.url in {url + name for name in ASSETS} and route.request.method == "GET":
            return route.continue_()
        errors.append("network")
        route.abort()

    context.route("**/*", guard)
    page = context.new_page()
    page.add_init_script(AUDIT)
    page.on("pageerror", lambda error: errors.append(str(error)[:120]))
    assert page.goto(url).status == 200
    root = page.locator("#preview")
    rows = []
    for strict in (False, True):
        for ext, build, names in CASES:
            cases = {}
            # Additional post-review control: 1 EMU left after padding.
            if not before and ext == "pptx":
                names += " thin"
            for key in names.split():
                blob = stable(build(strict, key))
                page.evaluate("replies.length=0")
                page.locator("#file").set_input_files(dict(name=key+"."+ext, buffer=blob,
                                                          mimeType="application/octet-stream"))
                page.locator('#status:is([data-state="ready"],[data-state="error"])').wait_for()
                ok = page.locator("#status").get_attribute("data-state") == "ready"
                response = page.evaluate("JSON.parse(JSON.stringify(replies[0]))")
                assert "_SENTINEL" not in json.dumps(response)+page.content()+page.locator("body").aria_snapshot()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                if not ok:
                    assert "error" in response and not root.text_content(), (ext, key, errors)
                stats = measure(root, ext, key) if ok else None
                rows.append(dict(strict=strict, ext=ext, case=key, input=sha256(blob).hexdigest(), result=stats))
                if not strict and key in ("all", "boolean", "wrap", "break", "large", "overflow"):
                    page.screenshot(path=out/f"{ext}-{key}-{width}.png", full_page=True)
                if not before:
                    assert ok == (key not in ("invalid", "unsafe")), (ext, key, strict, stats, errors)
                cases[key] = stats
            if not before:
                try:
                    validate(ext, cases)
                except Exception:
                    print(ext, strict, width, str(cases)[:1700])
                    raise
    assert not errors, errors
    context.close()
    return rows


def main():
    if not __debug__ or sys.argv[1:] not in ([], ["--before"]):
        raise ValueError("run refresh.py [--before] with assertions enabled")
    before = len(sys.argv) > 1
    out = OUT / ("red" if before else "green")
    out.mkdir(parents=True, exist_ok=True)
    snap = assets()
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(SITE))) as srv, sync_playwright() as pw:
        Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_port}/"
        browser = pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        results = {width: run(browser, url, width, before, out) for width in (390, 1100)}
        for rows in results.values():
            assert [r["input"] for r in rows] == [r["input"] for r in results[390]]
        if not before:
            baseline = Path(__file__).resolve().parents[2] / "tests/fixtures/iso-refresh/red/result.json"
            fixed = json.loads(baseline.read_text())["runs"]
            for width, rows in results.items():
                keys = ("strict", "ext", "case", "input")
                def identity(items):
                    return [tuple(row[key] for key in keys) for row in items]
                assert identity([v for v in rows if v["case"] != "thin"]) == identity(fixed[str(width)])
        browser.close()
        srv.shutdown()
        assert assets() == snap
        (out / "result.json").write_text(json.dumps(dict(browser=browser.version, assets=snap, runs=results),
                                                      indent=2, ensure_ascii=False) + "\n")
        print("PASS", out.name, [len(v) for v in results.values()])


if __name__ == "__main__":
    main()
