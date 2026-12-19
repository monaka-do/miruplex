"""CT-123–125. Shape outlines and labels after wrapping and rotation."""
from io import BytesIO
import os
from pathlib import Path

from lxml import etree as xml
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN, MSO_AUTO_SIZE
from pptx.oxml.ns import qn
from pptx.util import Pt


def px(value):
    return int(value * 9525)


deck = Presentation()
deck.slide_width, deck.slide_height = px(960), px(540)
slide = deck.slides.add_slide(deck.slide_layouts[6])
slide.background.fill.solid()
slide.background.fill.fore_color.rgb = RGBColor.from_string("10263D")


def box(kind, x, y, width, height, label, color, font=17, angle=0):
    shape = slide.shapes.add_shape(kind, px(x), px(y), px(width), px(height))
    shape.rotation = angle
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(color)
    shape.line.color.rgb = RGBColor.from_string("FFFFFF")
    shape.line.width = Pt(1.5)
    frame = shape.text_frame
    frame.margin_top = frame.margin_bottom = frame.margin_left = frame.margin_right = px(3)
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = frame.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.font.size = Pt(font)
    run.font.bold = True
    run.font.color.rgb = RGBColor.from_string("FFFFFF")
    run.text = label
    return shape


for i, (kind, label) in enumerate([(MSO_SHAPE.RECTANGLE, "矩形"),
                                   (MSO_SHAPE.ROUNDED_RECTANGLE, "角丸"),
                                   (MSO_SHAPE.OVAL, "楕円")]):
    shape = box(kind, 58+300*i, 62, 244, 112, label, "076D72")
    shape.line.width = Pt(1.5 + i*.75)
    xml.SubElement(shape._element.spPr.ln, qn("a:prstDash"), val="dash")

panel = box(MSO_SHAPE.RECTANGLE, 58, 228, 844, 242, "", "234567")
panel.line.width = Pt(3)
xml.SubElement(panel._element.spPr.ln.find(".//"+qn("a:srgbClr")), qn("a:alpha"), val="40000")
box(MSO_SHAPE.ROUNDED_RECTANGLE, 110, 310, 176, 78, "回転", "167768", angle=30)
box(MSO_SHAPE.ROUNDED_RECTANGLE, 380, 310, 176, 78, "上下反転", "98511F", angle=180)
box(MSO_SHAPE.ROUNDED_RECTANGLE, 674, 322, 104, 54, "明日の予定表", "365BA4", font=18)
buf = BytesIO()
deck.save(buf)
out = Path(__file__).resolve().parents[1]/"target/outline"
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1050})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="outline.pptx",
        mimeType="application/octet-stream", buffer=buf.getvalue()))
    svg = page.locator("#slide svg")
    expect(svg).to_be_visible()
    image = Image.open(BytesIO(svg.screenshot(path=out/"outline.png"))).convert("RGB")

    def rgb(x, y):
        return image.getpixel((round(image.width*x/960), round(image.height*y/540)))

    # Check both the repeated gaps and the increasing dash length.
    pixels = [max(rgb(x, y)[0] for y in range(60, 64)) for x in range(66, 290)]
    gaps = sum(a < 128 <= b for a, b in zip(pixels, pixels[1:]))
    assert gaps >= 10, gaps
    periods = svg.locator("[stroke-dasharray]").evaluate_all("""els=>els.map(e=>
      e.getAttribute("stroke-dasharray").split(/[ ,]+/).map(Number))""")
    assert periods == [[8, 6], [12, 9], [16, 12]], periods
    assert rgb(400, 260) == (35, 69, 103)
    assert svg.locator('[stroke-opacity="0.4"]').count() == 1
    assert all(abs(c-t) <= 5 for c, t in zip(rgb(400, 229), (123, 143, 164))), rgb(400, 229)
    for label, angle in [("回転", 30), ("上下反転", 180)]:
        actual = svg.get_by_text(label, exact=True).evaluate("""el=>{
          const m=el.getCTM();return Math.abs(Math.atan2(m.b,m.a)*180/Math.PI)
        }""")
        assert abs(actual-angle) < .01, actual
    rows = svg.locator("text").evaluate_all("""els=>els.filter(e=>+e.getAttribute('x')>660
      && +e.getAttribute('y')>280).map(e=>[e.textContent,+e.getAttribute('y')])""")
    assert len(rows) == 2 and "".join(r[0] for r in rows) == "明日の予定表", rows
    assert abs((rows[0][1]+rows[1][1])/2-349-10) < 5, rows
    browser.close()
