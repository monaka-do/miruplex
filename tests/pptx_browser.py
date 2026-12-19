"""Run against npm run preview. Python 3, python-pptx and Playwright."""
import io
import os
import re
import zipfile
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from PIL import Image
from playwright.sync_api import sync_playwright, expect


def sample():
    deck = Presentation()
    for title in ("最初のページ", "次のページ"):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_textbox(0, 0, 200000, 100000).text = title
    slide = deck.slides[0]
    image = io.BytesIO()
    Image.new("RGB", (800, 600), (12, 65, 145)).save(image, format="PNG", compress_level=0)
    slide.shapes.add_picture(image, 0, 0, 500000, 500000)
    slide.shapes.add_table(2, 2, 1000000, 200000, 5000000, 3000000)
    data = CategoryChartData()
    data.categories = ["A", "B"]
    data.add_series("試験", (2, 3))
    slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, 5000000, 3000000, data)
    buf = io.BytesIO()
    deck.save(buf)
    with zipfile.ZipFile(buf) as z:
        return {p: z.read(p) for p in z.namelist()}


def pack(parts, compression=zipfile.ZIP_DEFLATED):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as z:
        for p, data in parts.items():
            z.writestr(p, data)
    return buf.getvalue()


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 360, "height": 720})
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    page.goto("http://127.0.0.1:4173/")
    out = page.locator("output")
    detail = page.locator("#detail")
    expect(out).to_contain_text("接続成功")

    # IN-04. Reuse the parsed SVG only after validation. Cancellation and
    # malformed replacements must leave the previous display and owner intact.
    page.evaluate("""async () => {
      const {publish,clear}=await import('/view.js');
      const {ledger,MiB}=await import('/budget.js');
      const host=document.createElement('div');
      const initial=ledger.snapshot().owners;
      const parse=DOMParser.prototype.parseFromString;
      const ns='http://www.w3.org/2000/svg';
      const svg=body=>`<svg xmlns="${ns}" viewBox="0 0 20 20">${body}</svg>`;
      const valid=svg('<rect width="10" height="10"/>');
      let root,child;
      DOMParser.prototype.parseFromString=function(...args){
        const doc=parse.apply(this,args);
        root=doc.documentElement;
        child=root.firstElementChild;
        return doc;
      };
      async function show(xml,current=()=>true){
        const job=ledger.reserve('job',MiB);
        try { await publish(host,xml,[],0,current,job,0,()=>{throw Error("unexpected image")}); }
        finally { ledger.release(job); }
      }
      try {
        await show(valid);
        const shown=host.firstElementChild;
        if(shown!==root || shown.firstElementChild!==child || child.ownerDocument!==document ||
           child.namespaceURI!==ns) throw Error("SVG was copied or lost its namespace");
        for(const xml of [svg('<script/>'),svg('<g><image href="https://example.invalid/a"/></g>'),
            svg('<g xmlns="urn:other"/>'),svg('<rect onload=""/>'),'<wrong>', '<!DOCTYPE svg>'+valid]){
          try { await show(xml); throw Error("invalid SVG accepted"); }
          catch(e){ if(e.message!=="InvalidSVG") throw e; }
          if(root.ownerDocument===document || host.firstElementChild!==shown)
            throw Error("invalid SVG transferred");
        }
        await show(valid,()=>false);
        if(root.parentNode || host.firstElementChild!==shown || ledger.snapshot().owners!==initial+1)
          throw Error("cancelled SVG published or retained");
      } finally {
        DOMParser.prototype.parseFromString=parse;
        clear(host);
      }
      if(ledger.snapshot().owners!==initial) throw Error("SVG owner leaked");
    }""")

    def select(data):
        page.locator("#file").set_input_files(
            {"name": "検査.pptx", "mimeType": "application/octet-stream", "buffer": data}
        )

    parts = sample()
    p = "ppt/presentation.xml"
    s1 = "ppt/slides/slide1.xml"
    s2 = "ppt/slides/slide2.xml"
    rel = "ppt/_rels/presentation.xml.rels"
    select(pack(parts))
    expect(page.locator("#count")).to_have_text("2")
    expect(page.locator("#size")).to_have_text("9144000 × 6858000 EMU")
    expect(detail).to_contain_text(s1)
    expect(detail).to_contain_text("図形など 4 件")
    expect(detail).to_contain_text("ppt/slideLayouts/")
    expect(detail).to_contain_text("ppt/slideMasters/")
    expect(detail).to_contain_text("ppt/theme/")
    expanded = int(re.search(r"累積展開量　([0-9,]+)", detail.text_content())[1].replace(",", ""))
    assert expanded < len(parts["ppt/media/image1.png"])
    print("OK text + picture + table + chart", expanded, "bytes expanded, image", len(parts["ppt/media/image1.png"]))
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#prev").click()
    expect(detail).to_contain_text(s2)
    page.locator("#next").click()
    expect(detail).to_contain_text(s1)
    print("OK Chromium", browser.version, "python-pptx, EMU, layout, circular navigation")
    # Three clicks in the same JS task prevent a Worker response between clicks.
    page.evaluate("""() => {
      window.published = [];
      const target = document.querySelector('#detail');
      new MutationObserver(() => {
        if (target.textContent.includes('.xml')) published.push(target.textContent);
      }).observe(target, {childList:true});
      for (let n=0;n<3;n++) document.querySelector('#next').click();
    }""")
    expect(detail).to_contain_text(s2)
    page.wait_for_timeout(150)
    assert len(page.evaluate("published")) == 1
    print("OK CT-06: latest request only")
    ids = re.findall(rb"<p:sldId [^>]+/>", parts[p])
    assert len(ids) == 2
    swapped = parts[p].replace(b"".join(ids), b"".join(reversed(ids)))
    select(pack({**parts, p: swapped}, zipfile.ZIP_STORED))
    expect(detail).to_contain_text(s2)
    expect(page.locator("#page")).to_have_value("1")
    print("OK stored ZIP and reversed slide order")

    select(pack({**parts, s2: b"<bad>"}))
    expect(detail).to_contain_text(s1)
    page.locator("#next").click()
    expect(detail).to_contain_text("BrokenRequiredPart")
    page.locator("#prev").click()
    expect(detail).to_contain_text(s1)
    print("OK lazy slide error and recovery")

    for name in ["ppt/media/image1.png", "ppt/charts/chart1.xml"]:
        select(pack({k:v for k,v in parts.items() if k!=name}))
        expect(detail).to_contain_text("BrokenRequiredPart")
        expect(page.locator("#deck")).to_be_visible()
        page.locator("#next").click()
        expect(detail).to_contain_text(s2)
    print("OK missing image/chart: slide failure isolated")
    # File name and internal path alone do not authorize the PPTX reader.
    types = "[Content_Types].xml"
    for mime in (b"wordprocessingml.document", b"spreadsheetml.sheet"):
        other = parts[types].replace(b"presentationml.presentation.main+xml", mime + b".main+xml")
        assert other != parts[types]
        select(pack({**parts, types: other}))
        expect(out).to_contain_text("UnsupportedDocument")
        expect(page.locator("#deck")).to_be_hidden()
    for data, code in [
        (pack({**parts, p: b'<document xmlns="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>'}), "BrokenRequiredPart"),
        (b"not zip", "InvalidPackage"),
        (pack({**parts, "../outside": b""}), "InvalidPackage"),
        (pack({**parts, p: parts[p].replace(b"".join(ids), b"")}), "EmptyPresentation"),
        (pack({**parts, p: b"<x>"*129+b"</x>"*129}), "LimitExceeded"),
        (pack({**parts, p: b"<!DOCTYPE x><x/>"}), "BrokenRequiredPart"),
        (pack({**parts, rel: parts[rel].replace(b'slides/slide1.xml', b'https://example.invalid/x" TargetMode="External')}), "BrokenRequiredPart"),
        (pack({k:v for k,v in parts.items() if k!=s2}), "BrokenRequiredPart"),
    ]:
        select(data)
        expect(out).to_contain_text(code)
        expect(page.locator("#deck")).to_be_hidden()
    select(pack(parts))
    expect(detail).to_contain_text(s1)
    assert all(u.startswith(("http://127.0.0.1:4173/","blob:http://127.0.0.1:4173/")) for u in requests)
    print("OK invalid packages, no external request, file replacement")
    browser.close()
