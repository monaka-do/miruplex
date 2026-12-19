"""CT-141. Verify rendered compound bands, dash spacing, caps and curve tangents."""
from io import BytesIO
import os
from pathlib import Path

from lxml import etree as xml
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.oxml.ns import qn


def px(value):
    return int(value * 9525)


deck = Presentation()
deck.slide_width, deck.slide_height = px(960), px(540)
slide = deck.slides.add_slide(deck.slide_layouts[6])
slide.background.fill.solid()
slide.background.fill.fore_color.rgb = RGBColor.from_string("10263D")


def connector(x, y, w, h, width, **attrs):
    kind = MSO_CONNECTOR.CURVE if h else MSO_CONNECTOR.STRAIGHT
    shape = slide.shapes.add_connector(kind, px(x), px(y), px(x+w), px(y+h))
    shape.line.color.rgb = RGBColor.from_string("6DE6CA" if x < 460 else "FFBE70")
    shape.line.width = px(width)
    line = shape._element.spPr.ln
    line.attrib.update(attrs)
    return line


for i, kind in enumerate(["sng", "dbl", "thickThin", "thinThick", "tri"]):
    connector(60, 80+90*i, 320, 0, 24, cap="flat", cmpd=kind)

line = connector(490, 80, 400, 0, 12, cap="rnd")
custom = xml.SubElement(line, qn("a:custDash"))
for length in ["300000", "50000"]:
    xml.SubElement(custom, qn("a:ds"), d=length, sp="100000")

for y, pattern in [(160, "lgDashDotDot"), (240, "sysDash")]:
    line = connector(490, y, 400, 0, 12, cap="rnd")
    xml.SubElement(line, qn("a:prstDash"), val=pattern)

line = connector(490, 320, 400, 140, 8)
xml.SubElement(line, qn("a:tailEnd"), type="triangle")

buf = BytesIO()
deck.save(buf)
out = Path(__file__).resolve().parents[1]/"target/strokes"
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1050})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="strokes.pptx",
        mimeType="application/octet-stream", buffer=buf.getvalue()))
    svg = page.locator("#slide svg")
    expect(svg).to_be_visible()
    image = Image.open(BytesIO(svg.screenshot(path=out/"strokes.png"))).convert("RGB")

    def painted(x, y):
        return image.getpixel((round(image.width*x/960), round(image.height*y/540)))[1] > 120

    # Sample through the center of each band and gap, away from antialiased edges.
    for y, offsets, expected in [
        (80, [-9, 0, 9], [True, True, True]),
        (170, [-8, 0, 8], [True, False, True]),
        (260, [-9, 0, 5, 9], [True, True, False, True]),
        (350, [-9, -5, 0, 9], [True, False, True, True]),
        (440, [-10, -6, 0, 6, 10], [True, False, True, False, True]),
    ]:
        assert [painted(200, y+t) for t in offsets] == expected, y
    periods = svg.locator('path[stroke-linecap="round"]').evaluate_all(
        'els=>els.map(e=>e.getAttribute("stroke-dasharray").split(" ").map(Number))')
    assert periods == [[24, 24, 0, 18], [84, 48, 0, 48, 0, 48], [24, 24]], periods
    assert painted(486, 80) and not painted(485, 74)  # round start
    assert not painted(526, 80) and painted(538, 80) and painted(556, 80)
    curve = svg.locator('path[d*="C"]').get_attribute("d")
    assert curve == "M490 320 C590 320 690 355 690 390 C690 425 790 460 890 460", curve
    assert painted(690, 390) and painted(627.5, 341.875)
    browser.close()
