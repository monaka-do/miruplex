"""CT-111. Wrapped text must move the following paragraph's number with it."""
from io import BytesIO
import os
from pathlib import Path

from lxml import etree as xml
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[6])


def paragraph(box, text, props):
    para = box.add_paragraph() if box.text else box.paragraphs[0]
    para.text = text
    para._p.insert(0, xml.fromstring(
        f'<a:pPr xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" {props}</a:pPr>'))
    para.runs[0].font.size = Pt(15)


def frame(x):
    box = slide.shapes.add_textbox(Inches(x), Inches(1), Inches(4), Inches(5)).text_frame
    box.word_wrap = True
    return box


items = frame(.5)
paragraph(items, "折り返しのある段落の次の番号を本文の行に合わせます。", 'marL="342900">')
margin = 'marL="342900" indent="-342900">'
paragraph(items, "記号", margin+'<a:buClr><a:srgbClr val="C00000"/></a:buClr><a:buChar char="■"/>')
for text in ("番号A", "番号B"):
    paragraph(items, text, margin+'<a:buAutoNum type="arabicPeriod"/>')
paragraph(items, "番号C", margin+'<a:buAutoNum type="romanUcParenR" startAt="4"/>')
other = frame(5)
for text in ("固定行間A", "固定行間B"):
    paragraph(other, text, '><a:lnSpc><a:spcPts val="3000"/></a:lnSpc>')
paragraph(other, "均等割付", 'algn="dist">')
paragraph(other, "両端揃えの折り返しを検査する長い文章です。最後は短く。", 'algn="just">')

data = BytesIO()
deck.save(data)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1100})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="paragraph.pptx",
        mimeType="application/octet-stream", buffer=data.getvalue()))
    svg = page.locator("#slide svg")
    expect(svg).to_be_visible()
    output = Path(__file__).resolve().parents[1]/"target/paragraph"
    output.mkdir(parents=True, exist_ok=True)
    svg.screenshot(path=output/"paragraph.png")
    rows = svg.locator("text").evaluate_all("""els=>Object.fromEntries(els.map(e=>[
      e.textContent, {x:+e.getAttribute('x'), y:+e.getAttribute('y'), color:e.getAttribute('fill'),
                      width:+e.getAttribute('textLength')}]))""")
    for mark, text in [("■", "記号"), ("1.", "番号A"), ("2.", "番号B"), ("IV)", "番号C")]:
        assert rows[mark]["y"] == rows[text]["y"]
        assert abs(rows[mark]["x"]+36-rows[text]["x"]) < .01
    assert rows["■"]["color"] == "#C00000"
    assert abs(rows["固定行間B"]["y"] - rows["固定行間A"]["y"] - 40) < .01
    assert abs(rows["均等割付"]["width"]-364.8)<.01
    assert any(t.startswith("両端揃え") and abs(v["width"]-364.8)<.01 for t,v in rows.items())
    assert any(t.endswith("短く。") and not v["width"] for t,v in rows.items())
    browser.close()
    print("CT-111 paragraph alignment, fixed spacing and list positions passed")
