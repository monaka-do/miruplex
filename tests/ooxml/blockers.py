"""Synthetic CT-156..163/166..167 checks. Build both sites before running this suite."""
from base64 import b64encode
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
from zipfile import ZipFile, ZIP_DEFLATED

from playwright.sync_api import sync_playwright, expect

from fixtures import excel, slides
import readiness as spec
from word_gate import SITE, Handler, COOKIE, WIDTHS, preflight
from check import SITE as OLD, Quiet

OUT = Path(sys.argv[1]) if __name__ == "__main__" else None
JS = """
const fs=require('fs'), legacy=process.argv[2]==='legacy';
const mod=new WebAssembly.Module(fs.readFileSync(process.argv[1]));
const all=JSON.parse(fs.readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(all.map(([b,k,range])=>{
 const w=new WebAssembly.Instance(mod).exports;
 const bytes=Buffer.concat([Buffer.from(range),Buffer.from(b,'base64')]);
 const ptr=legacy?w.allocate(bytes.length):w.oo_input(bytes.length);
 if(!ptr) throw Error('allocation');
 new Uint8Array(w.memory.buffer,ptr,bytes.length).set(bytes);
 const n=legacy?w.parse_docx():w.oo_read(k,0,range.length);
 return JSON.parse(new TextDecoder().decode(new Uint8Array(w.memory.buffer,legacy?w.output():w.oo_result(),n)));
})));
"""


def patch(blob, before, after):
    result = BytesIO()
    count = 0
    with ZipFile(BytesIO(blob)) as src, ZipFile(result, "w", ZIP_DEFLATED) as dst:
        for name in src.namelist():
            xml = src.read(name).decode()
            count += xml.count(before)
            dst.writestr(name, xml.replace(before, after))
    assert count == 1, (before, count)
    return result.getvalue()


def examples(strict, legacy):
    def doc(body, styles="", numbering=""):
        return spec.document(body, styles, numbering, strict=strict)

    def run(text, props=""):
        return f'<w:r><w:rPr>{props}</w:rPr><w:t>{text}</w:t></w:r>'

    def p(text):
        return f'<w:p>{run(text)}</w:p>'

    # For Word, exact paragraphs (including suffix characters) or exact logical cell order.
    for flags, masked in spec.FIXED.items():
        yield 157, str(flags), spec.visibility(flags, strict), ["OK" if masked else "OKMASK"]
    for v in ["1", "0"]:
        hide = f'<w:vanish w:val="{v}"/>'
        yield 156, v, doc('<w:p>'+run("公開")+run("MASK", hide)+'</w:p>'), ["公開" if v=="1" else "公開MASK"]
    revision = ('<w:p>'+run("期限")+'<w:del w:id="1" w:author="A"><w:r><w:delText>昨日</w:delText></w:r></w:del>'
                '<w:ins w:id="2" w:author="B">'+run("明日")+'</w:ins></w:p>')
    yield 158, "final", doc(revision), ["期限明日"]
    for suffix, sep in [("", "\t"), ("tab", "\t"), ("nothing", ""), ("space", " "), ("override", "\t")]:
        override = suffix == "override"
        prop = f'<w:suff w:val="{suffix}"/>' if suffix and not override else ""
        nums = ('<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="3"/>'
                '<w:numFmt w:val="decimal"/>'+prop+'<w:lvlText w:val="%1."/></w:lvl></w:abstractNum>'
                '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>')
        items = [(1,"確認"),(1,"承認")]
        want = [f"3.{sep}確認",f"4.{sep}承認"]
        if override:
            nums += ('<w:num w:numId="2"><w:abstractNumId w:val="0"/><w:lvlOverride w:ilvl="0">'
                     '<w:startOverride w:val="8"/></w:lvlOverride></w:num>')
            items = [(1,"確認"),(2,"東"),(1,"承認"),(2,"西")]
            want = ["3.\t確認","8.\t東","4.\t承認","9.\t西"]
        body = "".join(f'<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="{i}"/></w:numPr></w:pPr>'
                       +run(t)+'</w:p>' for i,t in items)
        yield 159, suffix or "omitted", doc(body, numbering=nums), want
    grid = '<w:tbl><w:tblPr/><w:tblGrid>' + '<w:gridCol/>'*3 + '</w:tblGrid>'
    body = grid+'<w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>'+p("担当")+'</w:tc><w:tc>'+p("金額")+'</w:tc></w:tr>'
    body += '<w:tr>'+''.join('<w:tc>'+p(t)+'</w:tc>' for t in ("東","西","50円"))+'</w:tr></w:tbl>'
    yield 160, "third-column", doc(body), ["担当","金額","東","西","50円"]
    for style in (False, True):
        alt = ('<mc:AlternateContent xmlns:x="urn:unknown"><mc:Choice Requires="w x"><x:prop/></mc:Choice>'
               '<mc:Fallback><w:vanish/></mc:Fallback></mc:AlternateContent>')
        styles = '<w:style w:type="character" w:styleId="S"><w:rPr>'+alt+'</w:rPr></w:style>' if style else ""
        body = '<w:p>'+run("公開")+run("SECRET",'<w:rStyle w:val="S"/>' if style else alt)+'</w:p>'
        yield 161, "style" if style else "direct", doc(body, styles), None if legacy else ["公開"]
    for delete in [True,False]:
        prop = '<w:trPr><w:del w:id="1" w:author="A"/></w:trPr>' if delete else ""
        body = ('<w:tbl><w:tblPr/><w:tblGrid><w:gridCol/></w:tblGrid><w:tr>'+prop+'<w:tc>'+p("DELETED")+
                '</w:tc></w:tr><w:tr><w:tc>'+p("公開")+'</w:tc></w:tr></w:tbl>')
        yield 162, str(delete), doc(body), ["公開"] if delete else ["DELETED","公開"]
    begin, sep, end = (f'<w:r><w:fldChar w:fldCharType="{x}"/></w:r>' for x in ("begin","separate","end"))
    instruction = '<w:r><w:instrText> MERGEFIELD SECRET </w:instrText></w:r>'
    for name, content, want in [
        ("irregular",begin+run("HIDDEN")+end,["公開"]),
        ("normal",begin+instruction+sep+run("結果")+end,["結果公開"]),
        ("unclosed",begin+instruction,None), ("double",begin+instruction+sep+sep+end,None)]:
        yield 163, name, doc('<w:p>'+content+run("公開")+'</w:p>'), want
    if legacy:
        return
    for prop in ("hidden","veryHidden","row","column"):
        blob = excel(strict=strict, hidden=prop)
        before, after = (f'state="{prop}"','state="visible"') if prop in ("hidden","veryHidden") else ('hidden="1"','hidden="0"')
        yield 166, prop+"-visible", patch(blob,before,after), ["PRIVATE_SENTINEL"]
        yield 166, prop, blob, None
    blob = slides(strict=strict,hidden=True)
    for v in ["1","0","true","false","omitted"]:
        attr = "" if v=="omitted" else f' show="{v}"'
        yield 167, v, patch(blob,' show="0"',attr), None if v in ("0","false") else ["987654321","-2.5"]


def read(legacy, items):
    path = OLD/"word.wasm" if legacy else SITE/"engine.wasm"
    data = [(b64encode(blob).decode(), 2 if n==166 else 3 if n==167 else 1, area) for n,blob,area in items]
    return json.loads(subprocess.check_output(["node","-e",JS,path,"legacy" if legacy else "common"],
                                              input=json.dumps(data).encode(), timeout=120))


def paragraphs(response, legacy):
    def text(block):
        return "".join(r["text"] for r in block["runs"]) if legacy else block["text"]
    result = []
    for block in response["blocks"]:
        if "rows" not in block:
            result.append(text(block))
        else:
            for row in block["rows"]:
                for cell in row:
                    result.append("".join(map(text,cell["paragraphs"])) if legacy else cell["text"])
    return result


def verify(n, reply, want, legacy):
    if want is None:
        if n==163:
            assert list(reply)==["error"] and reply["error"] in ("UnsupportedDocument","InvalidDocument","broken","unsupported"), reply
        else:
            assert reply=={"error":"UnsupportedDocument" if legacy else "unsupported"}, reply
    elif n<166:
        assert paragraphs(reply,legacy)==want, reply
        if n==160:
            assert [[c["span" if legacy else "colspan"] for c in row] for row in reply["blocks"][0]["rows"]]==[[2,1],[1,1,1]]
    else:
        assert reply["kind"]==n-164 and all(x in json.dumps(reply) for x in want), reply
        if n==166:
            assert json.dumps(reply).count("PRIVATE_SENTINEL")==1
    return [t for t in ("MASK","SECRET","昨日","DELETED","HIDDEN","FORMULA_SENTINEL","REMOTE_SENTINEL",
                         "PRIVATE_SENTINEL","987654321","-2.5") if t not in "".join(want or [])]


def check_wasm(legacy, strict):
    flags = list(product([None,0,1],repeat=5))
    replies = read(legacy,[(157,spec.visibility(f,strict),"") for f in flags])
    for f,r in zip(flags,replies,strict=True):
        assert paragraphs(r,legacy)==["OK" if spec.hidden(f) else "OKMASK"], (f,r)
        assert not spec.hidden(f) or "MASK" not in str(r)
    items = list(examples(strict,legacy))
    values = read(legacy,[(n,b,"A1:H20" if n==166 else "") for n,_,b,_ in items])
    clipped = iter(read(legacy,[(n,b,"B2:C2") for n,_,b,_ in items if n==166]))
    rows = []
    for (n,key,b,want),r in zip(items,values,strict=True):
        try:
            forbidden = verify(n,r,want,legacy)
            assert all(t not in str(r) for t in forbidden)
            clip = next(clipped) if n==166 else None
            if n==166:
                verify(n,clip,want,legacy)
                assert all(t not in str(clip) for t in forbidden)
            rows.append((n,key,b,want,r,forbidden,clip))
        except Exception:
            print(legacy,strict,n,key, str(r)[:270])
            raise
    return rows


def observe(page, legacy, item, width, strict):
    n,key,blob,want,r,forbidden,clip = item
    ext = {166:"xlsx",167:"pptx"}.get(n,"docx")
    root = page.locator("article" if legacy else "#preview")
    for step in range(2 if n==166 else 1):
        page.evaluate("window.replies=[];delete document.body.dataset.done")
        if step:
            page.locator("#range").fill("B2:C2")
            page.locator("#apply").click()
        else:
            page.locator('input[type=file]').set_input_files(dict(name="sample."+ext,
                mimeType="application/octet-stream",buffer=blob))
        page.locator('body[data-done="yes"]').wait_for(timeout=15000)
        if legacy:
            expect(page.locator("output")).not_to_contain_text("読み込み中")
        else:
            page.locator('#status[data-state="ready"],#status[data-state="error"]').wait_for(timeout=15000)
        assert page.evaluate("replies")==[clip if step else r]
        text = root.text_content()
        sel = root.evaluate("""e=>{let s=getSelection();s.selectAllChildren(e);
            const t=s.toString();s.removeAllRanges();return t}""")
        ax = page.locator("body").aria_snapshot()
        assert all(t not in channel for t in forbidden for channel in [page.content(),sel,ax])
        if want is None:
            assert root.is_hidden() and not text and not sel and root.locator("*").count()==0
            if legacy:
                assert "開けませんでした" in page.locator("output").inner_text()
            else:
                assert page.locator("#status").get_attribute("data-state")=="error"
            continue
        assert root.is_visible()
        compact = lambda s: "".join(s.split())
        if n < 166:
            assert compact(root.inner_text())==compact(sel)==compact("".join(want)), (text,sel,want)
            if n==159:
                assert text=="".join(want), (text,want)
            if n==160:
                assert root.locator("tr").evaluate_all(
                    "rows=>rows.map(r=>Array.from(r.cells,c=>[c.textContent,c.colSpan]))"
                )==[[["担当",2],["金額",1]],[["東",1],["西",1],["50円",1]]]
        elif n==166:
            assert text.count(want[0])==1 and want[0] in sel and want[0] in ax
            span = 2 if step else 3
            assert root.locator(f'[colspan="{span}"]').text_content()==want[0]
        else:
            assert root.locator("svg polygon").count()>=2
            assert all(t in channel for t in want for channel in (text,sel,ax))
        if not strict and (n,key) in [(159,"override"),(157,"(None, None, 1, 1, None)")]:
            page.screenshot(path=OUT/f"{n}-{'legacy' if legacy else 'common'}-{width}.png",full_page=True)


def run(browser, legacy):
    site, handler = (OLD,Quiet) if legacy else (SITE,Handler)
    errors, results = [], []
    with ThreadingHTTPServer(("127.0.0.1",0),partial(handler,directory=str(site))) as srv:
        Thread(target=srv.serve_forever,daemon=True).start()
        origin = f"http://127.0.0.1:{srv.server_port}/"
        for strict in (False,True):
            data = check_wasm(legacy,strict)
            for width in WIDTHS:
                page = browser.new_page(viewport=dict(width=width,height=840),service_workers="block")
                if not legacy:
                    page.context.add_cookies([dict(name=COOKIE[0],value=COOKIE[1],url=origin)])
                page.on("pageerror",lambda err: errors.append(str(err)))
                page.context.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin)
                                   and r.request.method=="GET" else (errors.append("network"),r.abort()))
                page.add_init_script("""window.Worker=class extends Worker {
                    constructor(...a){super(...a);this.addEventListener('message',e=>{
                      window.replies.push(e.data);document.body.dataset.done='yes'})}}""")
                page.goto(origin)
                for item in data:
                    try:
                        observe(page,legacy,item,width,strict)
                    except Exception:
                        print(legacy,strict,width,item[:2],errors[:1])
                        raise
                page.close()
            for n,key,_,want,r,_,clip in data:
                results.append(dict(id=f"CT-{n}",strict=strict,case=key,expected=want,
                                    error=r.get("error"),ranges=["A1:H20","B2:C2"] if n==166 else [],
                                    wasm=True,worker_dom_selection_ax=list(WIDTHS)))
    assert not errors, errors
    return results


def hashes():
    return {k:{p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(site.iterdir()) if p.is_file()}
            for k,site in [("legacy",OLD),("common",SITE)]}


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    OUT.mkdir(parents=True,exist_ok=True)
    assets = hashes()
    proof = dict(assets=assets,version="ten-"+sha256(json.dumps(assets,sort_keys=True).encode()).hexdigest()[:20],
                 matrix_per_reader=dict(strict=243,transitional=243,direct_per_class=162,inherited_per_class=81))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        proof["chromium"]=browser.version
        for legacy in (True,False):
            proof["legacy" if legacy else "common"]=run(browser,legacy)
        browser.close()
    assert assets==hashes()
    (OUT/"proof.json").write_text(json.dumps(proof,ensure_ascii=False,indent=2)+"\n")
    print(proof["version"],"PASS")
