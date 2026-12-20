"""W1/W2 synthetic contract. Only the OPC helpers and local server are shared."""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import os
from threading import Thread

from playwright.sync_api import sync_playwright

from fixtures import links, package
from preview import ASSETS, COOKIE, Handler, SITE
from readiness import MAIN, NS, REL, STRICT, STRICT_NS, document

OUT = SITE.parents[1] / "gates" / "meaning.json"
LABEL = dict(field="フィールド命令", image="画像", footer="フッター", format="一部の書式")
WIDTHS = (390, 1100)
REFUSALS = {
    "comments": ("unsupported", "この文書には検証版で扱えない形式や機能があります。"),
    # 未定義の w:rStyle を拒否するのは可視性を保証するための製品上の制限。規格上の拒否要件ではない。
    "unknown": ("broken", "読み込めませんでした。文書の形式や指定した番号を確認してください。"),
}


def samples(strict):
    def doc(body, **kwargs):
        return document(body, strict=strict, **kwargs)

    styles = """
    <w:style w:type="paragraph" w:styleId="Lead"><w:pPr><w:outlineLvl w:val="2"/></w:pPr></w:style>
    <w:style w:type="character" w:styleId="Heavy"><w:rPr><w:b/></w:rPr></w:style>
    <w:style w:type="character" w:styleId="Closed"><w:rPr><w:vanish/></w:rPr></w:style>
    <w:style w:type="character" w:styleId="Child"><w:basedOn w:val="Closed"/></w:style>"""
    story = """
    <w:p><w:pPr><w:pStyle w:val="Lead"/></w:pPr><w:r><w:t>一</w:t></w:r></w:p>
    <w:p/>
    <w:p><w:pPr><w:pStyle w:val="Lead"/><w:outlineLvl w:val="9"/></w:pPr>
      <w:r><w:t xml:space="preserve">📖  </w:t></w:r>
      <w:r><w:rPr><w:rStyle w:val="Heavy"/></w:rPr><w:t>赤</w:t></w:r>
      <w:r><w:rPr><w:rStyle w:val="Child"/></w:rPr><w:t>STYLE_SENTINEL</w:t></w:r>
      <w:r><w:rPr><w:b/><w:i/></w:rPr><w:t>🟢</w:t></w:r>
      <w:r><w:br/><w:tab/></w:r>
      <w:del w:id="1" w:author="AUTHOR_SENTINEL"><w:r><w:delText>OLD_SENTINEL</w:delText></w:r></w:del>
      <w:ins w:id="2" w:author="AUTHOR_SENTINEL"><w:r><w:rPr><w:i/></w:rPr><w:t>é</w:t></w:r></w:ins>
      <w:r><w:t>終</w:t></w:r></w:p>
    <w:p><w:pPr><w:outlineLvl w:val="8"/></w:pPr><w:r><w:t>九</w:t></w:r></w:p>"""
    # Half-open UTF-16 intervals in the final visible string, independent of run boundaries.
    yield "unicode", doc(story, styles=styles), [
        dict(text="一", outline=2), dict(text=""),
        dict(text="📖  赤🟢\n\té終", marks=[[4, 5, 1], [5, 7, 3], [9, 11, 2]]),
        dict(text="九", outline=8)], []

    nums = """<w:abstractNum w:abstractNumId="4"><w:lvl w:ilvl="0"><w:start w:val="9"/>
    <w:numFmt w:val="decimal"/><w:suff w:val="nothing"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>
    <w:num w:numId="1"><w:abstractNumId w:val="4"/></w:num>"""

    def item(t):
        return ('<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'
                f'<w:r><w:rPr><w:b/></w:rPr><w:t>{t}</w:t></w:r></w:p>')

    table = """<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/><w:gridCol/></w:tblGrid>
    <w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/><w:vMerge w:val="restart"/></w:tcPr>
    <w:p><w:r><w:rPr><w:i/></w:rPr><w:t>📍</w:t></w:r></w:p><w:p/>
    <w:p><w:r><w:rPr><w:b/></w:rPr><w:t>東京</w:t></w:r></w:p></w:tc>
    <w:tc><w:p><w:r><w:t>北</w:t></w:r></w:p></w:tc></w:tr>
    <w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/><w:vMerge/></w:tcPr><w:p/></w:tc>
    <w:tc><w:p><w:r><w:rPr><w:i/></w:rPr><w:t>南</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"""
    deleted = ('<w:tbl><w:tblGrid><w:gridCol/></w:tblGrid><w:tr><w:trPr>'
               '<w:del w:id="3" w:author="X"/></w:trPr><w:tc>'+item("ROW_SENTINEL")+'</w:tc></w:tr></w:tbl>')
    yield "cells", doc(item("始")+deleted+table+item("後"), numbering=nums), [
        dict(text="9.始", marks=[[2, 3, 1]]),
        dict(rows=[[dict(text="📍\n\n東京", marks=[[0, 2, 2], [4, 6, 1]], colspan=2, rowspan=2),
                    dict(text="北", colspan=1, rowspan=1)],
                   [dict(text="南", marks=[[0, 1, 2]], colspan=1, rowspan=1)]]),
        dict(text="10.後", marks=[[3, 4, 1]])], []

    # A single field crosses run boundaries. No instruction or hidden break survives.
    field = """<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>
    <w:r><w:instrText> MERGEFIELD CODE_SENTINEL </w:instrText></w:r>
    <w:r><w:fldChar w:fldCharType="separate"/></w:r>
    <w:r><w:rPr><w:rFonts w:ascii="Arial"/><w:i/></w:rPr><w:t>保存</w:t></w:r>
    <w:r><w:fldChar w:fldCharType="end"/></w:r>
    <w:r><w:rPr><w:vanish/></w:rPr><w:br/><w:tab/><w:t>TEXT_SENTINEL</w:t></w:r></w:p>"""
    yield "field", doc("<w:p/>"+field), [dict(text=""), dict(text="保存", marks=[[0, 2, 2]])], [
        (2, "field"), (2, "format")]

    base = "http://purl.oclc.org/ooxml/drawingml" if strict else "http://schemas.openxmlformats.org/drawingml/2006"
    picture = f"""<w:p><w:r><w:drawing xmlns:wp="{base}/wordprocessingDrawing"
        xmlns:a="{base}/main" xmlns:pic="{base}/picture">
        <wp:inline><wp:extent cx="100" cy="100"/><wp:docPr id="1" name="ALT_SENTINEL"/>
        <a:graphic><a:graphicData uri="{base}/picture"><pic:pic>
        <pic:nvPicPr><pic:cNvPr id="1" name="ALT_SENTINEL"/><pic:cNvPicPr/></pic:nvPicPr>
        <pic:blipFill><a:blip r:embed="pic1"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
        <pic:spPr><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>
        </pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing><w:t>図</w:t></w:r></w:p>
        <w:sectPr><w:footerReference w:type="default" r:id="footer"/><w:titlePg/></w:sectPr>"""
    # Cropping remains an explicit omission. Uncropped inline PNGs are
    # exercised by readiness.illustrated and office.body_image.
    crop = "10%" if strict else "10000"
    picture = picture.replace("<a:stretch>", f'<a:srcRect l="{crop}"/><a:stretch>')
    yield "media", doc(deleted.replace(item("ROW_SENTINEL"), "<w:p/>")+"<w:p/>"+picture, picture=True), [
        dict(text=""), dict(text="図")], [(2, "image")]

    ns, rel = (STRICT_NS, STRICT) if strict else (NS, REL)
    main = f"""<w:document xmlns:w="{ns}"><w:body><w:p><w:commentRangeStart w:id="7"/>
    <w:r><w:t>本文</w:t></w:r><w:commentRangeEnd w:id="7"/>
    <w:r><w:commentReference w:id="7"/></w:r></w:p></w:body></w:document>"""
    comments = f"""<w:comments xmlns:w="{ns}"><w:comment w:id="7" w:author="AUTHOR_SENTINEL">
    <w:p><w:r><w:t>COMMENT_SENTINEL</w:t></w:r></w:p></w:comment></w:comments>"""
    yield "comments", package(MAIN, {
        MAIN: ("wordprocessingml.document.main", main),
        "word/comments.xml": ("wordprocessingml.comments", comments)},
        {MAIN: links(("c", "comments", "comments.xml"), namespace=rel)}, namespace=rel), None, []
    yield "unknown", doc('<w:p><w:r><w:t>先頭</w:t></w:r></w:p><w:p><w:r><w:rPr>'
                         '<w:rStyle w:val="Missing"/></w:rPr><w:t>UNKNOWN_SENTINEL</w:t></w:r></w:p>'), None, []


WATCH = """
window.replies = [];
window.transientLeak = false;
new MutationObserver(changes => {
  for (const change of changes) {
    for (const n of [...change.addedNodes, ...change.removedNodes]) {
      if ((n.outerHTML || n.textContent || '').includes('_SENTINEL')) transientLeak = true;
    }
    if ((change.oldValue || '').includes('_SENTINEL')) transientLeak = true;
  }
}).observe(document,{childList:true,subtree:true,attributeOldValue:true,characterDataOldValue:true});
window.Worker = class extends Worker {
  constructor(...args) {
    super(...args);
    this.addEventListener("message", e => replies.push(e.data));
  }
};
"""

# Recover the *computed* style of each text node, not just the b/i markup.
READ = """
root => {
  function text(e) {
    const walker = document.createTreeWalker(e,NodeFilter.SHOW_TEXT);
    const marks = [];
    let whole = '';
    for(let t; t=walker.nextNode();) {
      const css = getComputedStyle(t.parentElement);
      const bits = Number(css.fontWeight >= 600) + 2*Number(css.fontStyle === 'italic');
      if (bits && t.length) {
        const prev = marks.at(-1);
        if (prev && prev[1]===whole.length && prev[2]===bits) prev[1] += t.length;
        else marks.push([whole.length,whole.length+t.length,bits]);
      }
      whole += t.data;
    }
    if (whole!==e.innerText) throw Error("rendered characters differ");
    const out = {text:whole};
    if (marks.length) out.marks=marks;
    if (e.tagName==='P') {
      if (e.hasAttribute('role') || e.hasAttribute('aria-level')) {
        if (e.role!=='heading' || !e.ariaLevel) throw Error('outline');
        out.outline=Number(e.ariaLevel)-1;
      }
    } else {
      out.colspan=e.colSpan;
      out.rowspan=e.rowSpan;
    }
    return out;
  }
  return Array.from(root.children, el => {
    if (el.tagName==='P') return text(el);
    if (el.tagName!=='TABLE') throw Error('unexpected block');
    return {rows:Array.from(el.rows,r=>Array.from(r.cells,text))};
  });
}
"""


def check(page, item, session):
    name, data, blocks, notes = item
    page.evaluate("replies.length=0")
    page.locator("#file").set_input_files(dict(name="sample.docx", buffer=data, mimeType="application/octet-stream"))
    page.locator('#status[data-state=ready],#status[data-state=error]').wait_for(timeout=15000)
    root = page.locator("#preview")
    status = page.locator("#status")
    details = page.locator("#omissions")
    replies = page.evaluate("replies")
    assert len(replies) == 1, name
    reply, = replies
    if blocks is None:
        code, message = REFUSALS[name]
        assert reply == {"error": code}, (name, reply.get("error"))
        assert status.get_attribute("data-state") == "error" and root.is_hidden(), name
        assert status.inner_text() == message, name
        assert not root.text_content() and not root.locator("*").count(), name
    else:
        assert status.get_attribute("data-state") == "ready" and root.is_visible(), (name, reply.get("error"))
        assert reply["kind"] == 1 and reply["blocks"] == blocks, (name, "Worker structure")
        assert root.evaluate(READ) == blocks, (name, "rendered structure")
        for block in blocks:
            if "outline" in block:
                heading = root.get_by_role("heading", level=block["outline"] + 1)
                assert heading.count() == 1 and heading.text_content() == block["text"]
    assert reply.get("omissions", []) == [dict(block=n, kind=k) for n, k in notes], (name, "omissions")
    assert details.count() == bool(notes)
    if notes:
        details.locator("summary").click()
        rows = details.locator("li")
        assert rows.count() == len({n for n, _ in notes})
        for number, kind in notes:
            location = f"本文の {number} 番目" if number else "文書全体"
            row = rows.filter(has_text=location)
            assert row.is_visible() and LABEL[kind] in row.inner_text() and LABEL[kind] in status.inner_text()
            if number:
                block = root.locator(":scope > *").nth(number-1)
                assert block.get_attribute("aria-describedby") == row.get_attribute("id") == f"omission-{number}"
    selection = root.evaluate("""e=>{const s=getSelection();s.selectAllChildren(e);
        const t=s.toString();s.removeAllRanges();return t}""")
    ax = session.send("Accessibility.getFullAXTree")["nodes"]
    assert ax and not page.evaluate("transientLeak")
    for channel in (replies, page.content(), selection, ax):
        assert "_SENTINEL" not in json.dumps(channel, ensure_ascii=False), (name, "private marker")
    return dict(case=name, state="refused" if blocks is None else "ready", notices=len(notes))


def hashes():
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(SITE.iterdir()) if p.is_file()}


def main():
    if not __debug__:
        raise RuntimeError("assertions required")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    cases = []
    assets = hashes()
    unexpected = []
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(SITE))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}/"
        browser = pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        version = browser.version
        for width in WIDTHS:
            ctx = browser.new_context(viewport={"width": width, "height": 840}, service_workers="block")
            ctx.add_cookies([dict(name=COOKIE[0], value=COOKIE[1], url=origin, httpOnly=True)])
            allowed = {origin + path for path in ASSETS}
            ctx.route("**/*", lambda route: route.continue_() if route.request.url in allowed
                      and route.request.method == "GET" else (unexpected.append("network"), route.abort()))
            ctx.on("console", lambda _: unexpected.append("console"))
            page = ctx.new_page()
            page.on("pageerror", lambda _: unexpected.append("pageerror"))
            session = ctx.new_cdp_session(page)
            session.on("Log.entryAdded", lambda msg: unexpected.append("log")
                       if "_SENTINEL" in json.dumps(msg) else None)
            session.send("Log.enable")
            page.add_init_script(WATCH)
            page.goto(origin)
            for strict in (False, True):
                valid = next(samples(strict))
                for item in samples(strict):
                    result = check(page, item, session)
                    if result["state"] == "refused":
                        recovery = check(page, valid, session)
                        assert recovery["state"] == "ready"
                        result.update(error=REFUSALS[result["case"]][0], recovered_with=recovery["case"])
                    cases.append(dict(width=width, strict=strict, **result))
                    assert not unexpected, unexpected[:1]
            ctx.close()
        browser.close()
    assert not unexpected and hashes() == assets and len(cases) == 24
    assert sum("recovered_with" in case for case in cases) == 8
    proof = dict(assets=assets, chromium=version, cases=cases, synthetic=True,
                 checks=["worker", "dom_text", "computed_marks_utf16", "outline", "spans", "omission_links"],
                 marker_checks=["worker", "dom", "mutation", "selection", "cdp_ax", "console", "cdp_log"],
                 unexpected_events=len(unexpected))
    OUT.write_text(json.dumps(proof, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("PASS meaning", len(cases), OUT.name)


if __name__ == "__main__":
    main()
