"""Independent Word expectations. No private documents or legacy-reader outputs."""
from base64 import b64encode, b64decode
from io import BytesIO
from itertools import product
import json
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED

from fixtures import REL, package, links, excel

STRICT = "http://purl.oclc.org/ooxml/officeDocument/relationships"
NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
STRICT_NS = "http://purl.oclc.org/ooxml/wordprocessingml/main"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
ART = "http://schemas.openxmlformats.org/drawingml/2006/main"
MAIN = "word/document.xml"


def document(body, styles="", numbering="", strict=False, picture=False):
    ns, rel = (STRICT_NS, STRICT) if strict else (NS, REL)

    def wrap(name, contents):
        return (f'<w:{name} xmlns:w="{ns}" xmlns:r="{rel}" xmlns:mc="{MC}" '
                f'xmlns:wp="{WP}" xmlns:pic="{PIC}" xmlns:a="{ART}">{contents}</w:{name}>')

    parts = {MAIN: ("wordprocessingml.document.main", wrap("document", f"<w:body>{body}</w:body>"))}
    refs = []
    for kind, content in [("styles", styles), ("numbering", numbering)]:
        if content:
            parts["word/"+kind+".xml"] = ("wordprocessingml."+kind, wrap(kind, content))
            refs.append((kind,kind,kind+".xml"))
    if picture:
        refs += [("pic1","image","media/test.png"), ("footer","footer","footer.xml")]
        parts["word/footer.xml"] = ("wordprocessingml.footer", wrap("ftr",
            "<w:p><w:r><w:t>FOOTER_SENTINEL</w:t></w:r></w:p>"))
    data = package(MAIN, parts, {MAIN:links(*refs,namespace=rel)},namespace=rel)
    if not picture:
        return data
    buf = BytesIO()
    with ZipFile(BytesIO(data)) as src, ZipFile(buf,"w",ZIP_DEFLATED) as dst:
        for name in src.namelist():
            blob = src.read(name)
            if name=="[Content_Types].xml":
                blob = blob.replace(b'</Types>',b'<Default Extension="png" ContentType="image/png"/></Types>')
            dst.writestr(name,blob)
        dst.writestr("word/media/test.png",b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="))
    return buf.getvalue()


def visibility(flags, strict):
    d,p,a,b,r = flags

    def flag(v):
        return "" if v is None else f'<w:vanish w:val="{v}"/>'

    styles = f"""<w:docDefaults><w:rPrDefault><w:rPr>{flag(d)}</w:rPr></w:rPrDefault></w:docDefaults>
    <w:style w:type="paragraph" w:styleId="P"><w:rPr>{flag(p)}</w:rPr></w:style>
    <w:style w:type="character" w:styleId="A"><w:rPr>{flag(a)}</w:rPr></w:style>
    <w:style w:type="character" w:styleId="B"><w:basedOn w:val="A"/><w:rPr>{flag(b)}</w:rPr></w:style>"""
    body = f"""<w:p><w:pPr><w:pStyle w:val="P"/></w:pPr>
    <w:r><w:rPr><w:vanish w:val="0"/></w:rPr><w:t>OK</w:t></w:r>
    <w:r><w:rPr><w:rStyle w:val="B"/>{flag(r)}</w:rPr><w:t>MASK</w:t></w:r></w:p>"""
    return document(body,styles,strict=strict)


def hidden(flags):
    # ISO 29500-1:2026 §17.7.3. No table style. Nearest explicit value in each chain.
    d,p,a,b,r = flags
    if r is not None:
        return bool(r)
    return bool(d) or bool(p)!=bool(a if b is None else b)


FIXED = {
    (None,None,1,1,None):True,
    (None,None,1,0,None):False,
    (None,1,None,1,None):False,
    (1,1,None,None,0):False,
    (1,1,None,None,None):True,
}


def matrix(site):
    assert all(hidden(flags)==value for flags,value in FIXED.items())
    flags = list(product((None,0,1),repeat=5))
    assert len(flags)==243 and sum(map(hidden,flags))==134
    script = """
      const fs=require('fs'), mod=new WebAssembly.Module(fs.readFileSync(process.argv[1]));
      const data=JSON.parse(fs.readFileSync(0,'utf8'));
      process.stdout.write(JSON.stringify(data.map(encoded=>{
        const bytes=Buffer.from(encoded,'base64'), w=new WebAssembly.Instance(mod).exports;
        const ptr=w.oo_input(bytes.length);
        if (!ptr) throw Error('allocation');
        new Uint8Array(w.memory.buffer, ptr, bytes.length).set(bytes);
        const length=w.oo_read(1,0,0);
        return JSON.parse(new TextDecoder().decode(new Uint8Array(w.memory.buffer,w.oo_result(),length)));
      })));
    """
    report = {}
    for strict in (False,True):
        data = [b64encode(visibility(f,strict)).decode() for f in flags]
        results = json.loads(subprocess.check_output(["node","-e",script,site/"engine.wasm"],
                             input=json.dumps(data).encode(),timeout=90))
        for f,reply in zip(flags,results,strict=True):
            assert reply.get("kind")==1 and reply["blocks"]==[{"text":"OK" if hidden(f) else "OKMASK"}], (strict,f)
            assert ("MASK" in json.dumps(reply))!=hidden(f), (strict,f)
        report["strict" if strict else "transitional"] = dict(matched=len(results),hidden=134,visible=109)
    return report


def numbered(strict, suffix):
    # §17.9.28. The deleted row must not consume an ordinal.
    prop = '' if suffix is None else f'<w:suff w:val="{suffix}"/>'
    nums = f"""<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="3"/>
    <w:numFmt w:val="decimal"/>{prop}<w:lvlText w:val="%1."/></w:lvl></w:abstractNum>
    <w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>"""

    def item(t):
        return ('<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'
                f'<w:r><w:t>{t}</w:t></w:r></w:p>')

    table = ('<w:tbl><w:tblPr/><w:tblGrid><w:gridCol w:w="1000"/></w:tblGrid>'
             '<w:tr><w:trPr><w:del w:id="1" w:author="A"/></w:trPr><w:tc>'+item('DELETED_SENTINEL')+
             '</w:tc></w:tr><w:tr><w:tc><w:p/></w:tc></w:tr></w:tbl>')
    return document(item('A')+table+item('B'),numbering=nums,strict=strict)


def illustrated():
    image = f"""<w:drawing><wp:inline><wp:extent cx="12345" cy="12345"/>
    <wp:docPr id="1" name="IMAGE_SENTINEL"/><a:graphic><a:graphicData uri="{PIC}">
    <pic:pic><pic:nvPicPr><pic:cNvPr id="1" name="ALT_SENTINEL"/><pic:cNvPicPr/></pic:nvPicPr>
    <pic:blipFill><a:blip r:embed="pic1"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
    <pic:spPr><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>
    </a:graphicData></a:graphic></wp:inline></w:drawing>"""
    return document(f"""<w:p><w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Arial"/><w:b/></w:rPr><w:t>図書室の案内</w:t></w:r></w:p>
    <w:p/><w:tbl><w:tblPr/><w:tblGrid><w:gridCol w:w="1200"/><w:gridCol w:w="1800"/></w:tblGrid>
    <w:tr><w:tc><w:p><w:r><w:t>開館日</w:t></w:r></w:p></w:tc>
    <w:tc><w:p><w:r><w:rPr><w:i/></w:rPr><w:t>土曜日</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
    <w:p><w:r>{image}</w:r></w:p>
    <w:p><w:r><w:t>📚</w:t></w:r><w:r><w:rPr><w:vanish/></w:rPr><w:t>HIDDEN_SENTINEL</w:t></w:r>
    <w:r><w:rPr><w:b/><w:i/></w:rPr><w:t>読書会</w:t></w:r><w:r><w:br/><w:t>毎月開催</w:t></w:r></w:p>
    <w:sectPr><w:footerReference w:type="default" r:id="footer"/><w:titlePg/></w:sectPr>""",
    '<w:style w:type="character" w:styleId="Unused"><w:rPr><w:caps/></w:rPr></w:style>',picture=True)


def cross_part():
    # A coherent MCE choice cannot make the marker visible, whichever branch is taken.
    def choice(content):
        return ('<mc:AlternateContent><mc:Choice Requires="wp">'+content+
                '</mc:Choice><mc:Fallback/></mc:AlternateContent>')
    return document('<w:p>'+choice('<w:r><w:t>MCE_SENTINEL</w:t></w:r>')+'</w:p>',
        '<w:docDefaults><w:rPrDefault><w:rPr>'+choice('<w:vanish/>')+'</w:rPr></w:rPrDefault></w:docDefaults>')


def exercise(page, width, proof):
    from playwright.sync_api import expect
    root = page.locator("#preview")
    details = page.locator("#omissions")
    cases = []

    def load(key, blob, state="ready", name="trial.docx"):
        page.evaluate("replies.length=0")
        page.locator("#file").set_input_files(dict(name=name,mimeType="application/octet-stream",buffer=blob))
        expect(page.locator("#status")).to_have_attribute("data-state",state,timeout=15000)
        reply, = page.evaluate("replies")
        selected = root.evaluate("""e=>{let s=getSelection();s.selectAllChildren(e);
          const value=s.toString();s.removeAllRanges();return value}""")
        channels = [json.dumps(reply),page.content(),selected,page.locator("body").aria_snapshot()]
        assert all("_SENTINEL" not in ch for ch in channels),key
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),key
        if state=="error":
            assert not root.text_content() and not details.count()
        cases.append(key)
        return reply, channels

    for n,(flags,secret) in enumerate(FIXED.items()):
        reply,channels = load(f"visibility-{n}",visibility(flags,False))
        assert all(("MASK" in ch)!=secret and "OK" in ch for ch in channels)
        assert reply["blocks"]==[{"text":"OK" if secret else "OKMASK"}]
    for strict in (False,True):
        for suffix,sep in [(None,"\t"),("tab","\t"),("space"," "),("nothing","")]:
            reply,_ = load(f"list-{strict}-{suffix}",numbered(strict,suffix))
            before,table,after = reply["blocks"]
            assert before["text"]=="3."+sep+"A" and after["text"]=="4."+sep+"B"
            assert root.locator("p").all_text_contents()==[before["text"],after["text"]]
            assert table["rows"]==[[{"text":"","colspan":1,"rowspan":1}]]
    demo = illustrated()
    reply,channels = load("illustrated",demo)
    # titlePg selects the missing first footer. The default footer is not emitted.
    assert reply["stories"]==[] and len(reply["media"])==1 and "FOOTER_SENTINEL" not in str(reply)
    assert reply["omissions"]==[{"block":1,"kind":"format"}]
    assert reply["blocks"][3]["pictures"]==[[0,0,12345,12345]]
    assert "画像" in channels[3] and "フッター" not in page.locator("#status").inner_text()
    assert root.get_by_role("heading",level=1).locator("b").inner_text()=="図書室の案内"
    assert root.locator("td i").inner_text()=="土曜日"
    assert root.locator("p b i").inner_text()=="読書会"
    assert root.locator("p").last.text_content()=="📚読書会\n毎月開催"
    expect(root.locator(".word-body > :nth-child(4) canvas")).to_have_count(1)
    assert root.locator(".word-body > :nth-child(1)").get_attribute("aria-describedby")=="omission-1"
    summary = details.locator("summary")
    summary.focus()
    page.keyboard.press("Enter")
    expect(details.locator("ul")).to_be_visible()
    assert details.locator("li").count()==1
    assert "書式" in details.locator("#omission-1").inner_text()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.evaluate("window.scrollTo(0,0)")
    page.screenshot(path=proof/f"omissions-{width}.png",full_page=True)
    reply,_=load("mce-reject",cross_part(),"error")
    assert reply=={"error":"unsupported"}
    load("recover",demo)
    load("switch",excel(),name="trial.xlsx")
    assert not details.count() and "図書室の案内" not in root.text_content()
    load("reopen",demo)
    page.locator("#clear").click()
    assert not details.count() and not root.text_content()
    cases.append("clear")
    return cases


def mark_limit(page):
    """Check the total across paragraphs and cells, then recover from limit."""
    from playwright.sync_api import expect
    pair = ('<w:r><w:rPr><w:b/></w:rPr><w:t>A</w:t></w:r>'
            '<w:r><w:rPr><w:i/></w:rPr><w:t>B</w:t></w:r>')
    extra = '<w:r><w:rPr><w:b/></w:rPr><w:t>C</w:t></w:r>'
    half = pair*2500
    prefix = ('<w:p>'+half+'</w:p><w:tbl><w:tblPr/><w:tblGrid><w:gridCol w:w="1200"/></w:tblGrid>'
              '<w:tr><w:tc><w:p>'+half)
    root = page.locator("#preview")
    status = page.locator("#status")
    for end,state in [("","ready"),(extra,"error")]:
        page.evaluate("replies.length=0")
        blob = document(prefix+end+'</w:p></w:tc></w:tr></w:tbl>')
        page.locator("#file").set_input_files(dict(name="marks.docx",mimeType="application/octet-stream",buffer=blob))
        expect(status).to_have_attribute("data-state",state,timeout=15000)
        if end:
            assert page.evaluate("replies")==[{"error":"limit"}]
            assert not root.text_content() and not page.locator("#omissions").count()
        else:
            assert page.evaluate("replies[0].blocks[1].rows[0][0].marks.at(-1)")==[4999,5000,2]
            assert root.locator("b,i").count()==10000 and root.locator("td i").last.text_content()=="B"
    return dict(accepted=10000,rejected=10001)
