"""Synthetic run, equation and untrusted input regression against built WASM."""
from io import BytesIO
import os
from pathlib import Path
from lxml import etree as et
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.util import Inches

deck = Presentation()
deck.slide_width, deck.slide_height = Inches(12), Inches(6.75)
slide = deck.slides.add_slide(deck.slide_layouts[6])
a = "http://schemas.openxmlformats.org/drawingml/2006/main"
m = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def paragraph(y, runs):
    shape = slide.shapes.add_textbox(Inches(.65), Inches(y), Inches(11), Inches(1))
    p = shape.text_frame.paragraphs[0]._p
    xml = f'<a:p xmlns:a="{a}" xmlns:m="{m}" xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main">{runs}</a:p>'
    p.extend(et.fromstring(xml.encode()))


def run(text, attr="", children="", size=2600):
    return f'<a:r><a:rPr sz="{size}" {attr}>{children}</a:rPr><a:t>{text}</a:t></a:r>'


paragraph(.35, run("Miruplex    /    文字と数式", 'b="1"', '<a:solidFill><a:srgbClr val="16356A"/></a:solidFill>', 3600))
paragraph(1.55, run("WWW", 'u="dbl"') + run("iii", 'strike="dblStrike"') + run("   波線", 'u="wavy"') + run("   点線", 'u="dotted"'))
paragraph(2.6, run("蛍光ペン", children='<a:highlight><a:srgbClr val="FFF061"/></a:highlight>') +
          run("    輪郭", 'b="1"', '<a:ln w="12700"><a:solidFill><a:srgbClr val="C00000"/></a:solidFill></a:ln><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>', 3400))
paragraph(3.8, run("日本語   😀  👨‍👩‍👧  🇯🇵   ") + run("Italic", 'i="1"'))
paragraph(5.15, run("分数と根号      ") + """<a14:m><m:oMath><m:f>
    <m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:rad><m:e><m:r><m:t>x</m:t></m:r></m:e>
    </m:rad></m:den></m:f></m:oMath></a14:m>""")
slide = deck.slides.add_slide(deck.slide_layouts[6])
paragraph(1, run("&lt;script&gt; &amp; &quot;", children='<a:latin typeface="url(evil)"/>'))
paragraph(3, '<a14:m><m:oMath><m:r><m:t>&lt;img&gt;</m:t></m:r></m:oMath></a14:m>')
slide = deck.slides.add_slide(deck.slide_layouts[6])
paragraph(1, '<a14:m><m:oMath><m:unsupported/></m:oMath></a14:m>')
data = BytesIO()
deck.save(data)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1050})
    page.goto("http://127.0.0.1:4173/")
    requests = []
    page.on("request", lambda r: requests.append((r.method, r.url)))
    # A cell or document paragraph can measure plain runs without a slide or data-run.
    batch = page.evaluate("""async () => {
      const {measureTextBatch,textWidth,substringWidth,fonts}=await import('/measurement.js');
      const cell=document.createElementNS("http://www.w3.org/2000/svg","text");
      cell.textContent="1234";
      cell.style.fontFamily=fonts("Arial","",false);
      const charges=[];
      let probe,width,part,limit,denied;
      const options={
        extraBytes:()=>16,
        prepare:()=>({column:1}),
        layout:([run],charge)=>{
          probe=run.probe;
          width=textWidth(probe);
          part=substringWidth(probe,0,2);
          charge(2);
        }
      };
      measureTextBatch([cell],cost=>charges.push(cost),options);
      const clean=!probe.isConnected;
      try {
        measureTextBatch([cell],cost=>{if(cost>3088)throw Error("BudgetExceeded")},options);
      } catch(e){denied=e.message}
      try {
        measureTextBatch(Array(20001).fill(cell),()=>{throw Error("reserved")},options);
      } catch(e){limit=e.message}
      return {charges,clean:clean&&!probe.isConnected&&!cell.isConnected,
              measured:width>part&&part>0,limit,denied};
    }""")
    assert batch == dict(charges=[3088,7184], clean=True, measured=True,
                         limit="LimitExceeded", denied="BudgetExceeded"), batch
    page.locator("#file").set_input_files(dict(name="style.pptx", mimeType="application/octet-stream", buffer=data.getvalue()))
    root = page.locator("#slide")
    expect(root).to_have_attribute("data-page", "1")
    expect(root.locator("mfrac msqrt")).to_have_count(1)
    expect(root.locator('rect[fill="#FFF061"]')).to_have_count(1)
    expect(root.locator('text[stroke="#C00000"]')).to_have_count(1)
    expect(root.locator('text[stroke="#C00000"]')).to_have_attribute("paint-order", "fill stroke")
    assert abs(float(root.locator('text[stroke]').get_attribute('stroke-width')) - 4/3) < .001
    expect(root.locator("path")).to_have_count(4)
    metrics = root.evaluate("""e=>{
      const t=[...e.querySelectorAll('text')], a=t.find(x=>x.textContent==='WWW'), b=t.find(x=>x.textContent==='iii');
      return {
        delta: Math.abs(+b.getAttribute('x')-a.getAttribute('x')-a.getComputedTextLength()),
        dotted: !!e.querySelector('path[stroke-dasharray]'),
        wave: !!e.querySelector('path[d*="q"]'),
        fonts: [...document.fonts].map(f=>[f.family.replaceAll('"',''),f.status])
      }
    }""")
    print("run metrics", metrics)
    assert metrics["delta"] < 1, metrics
    assert metrics["dotted"] and metrics["wave"], metrics
    for name in ("Miruplex Math", "Miruplex Emoji"):
        assert [name, "loaded"] in metrics["fonts"], metrics
    out = Path(__file__).resolve().parents[1]/"target/evidence/screenshots"
    out.mkdir(exist_ok=True, parents=True)
    root.locator("svg").screenshot(path=out/"restore.png")
    page.locator("#next").click()
    expect(root).to_have_attribute("data-page", "2")
    expect(root).to_contain_text("<script>")
    expect(root.locator("img,script")).to_have_count(0)
    page.locator("#next").click()
    expect(page.locator("#status")).to_contain_text("UnsupportedDrawing")
    expect(root).to_have_attribute("data-page", "2")
    assert all(method == "GET" and url.startswith("http://127.0.0.1:4173/") for method,url in requests)
    print("PASS style, width, MathML, font, inert text, unsupported math rollback")
    browser.close()
