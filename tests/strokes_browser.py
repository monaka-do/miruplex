"""CT-141. Verify rendered compound bands, dash spacing, caps and curve tangents."""
from io import BytesIO
import os
from pathlib import Path
from zipfile import ZipFile

from lxml import etree as xml
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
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


def theme_lines():
    """CT-150. Both geometries use style 2, with no local width or dash."""
    themed = Presentation()
    themed.slide_width, themed.slide_height = px(960), px(540)
    page = themed.slides.add_slide(themed.slide_layouts[6])
    page.background.fill.solid()
    page.background.fill.fore_color.rgb = RGBColor.from_string("10263D")
    rect = page.shapes.add_shape(MSO_SHAPE.RECTANGLE, px(80), px(80), px(800), px(120))
    rect.fill.background()
    for y in (260, 340, 420, 490):
        shape = page.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, px(80), px(y), px(880), px(y))
        if y == 340:
            shape.line.color.rgb = RGBColor.from_string("FFBE70")
            shape.line.width = px(10)
            xml.SubElement(shape._element.spPr.ln, qn("a:prstDash"), val="solid")
        if y == 420:
            line = shape._element.spPr.get_or_add_ln()
            line.set("cmpd", "dbl")
            xml.SubElement(line, qn("a:tailEnd"), type="triangle")
        if y == 490:
            shape.line.fill.background()
    for shape in page.shapes:
        ref = shape._element.find(".//" + qn("a:lnRef"))
        ref.clear()
        ref.set("idx", "2")
        color = xml.SubElement(ref, qn("a:srgbClr"), val="6DE6CA")
        xml.SubElement(color, qn("a:alpha"), val="50000")
    original, result = BytesIO(), BytesIO()
    themed.save(original)
    with ZipFile(original) as src, ZipFile(result, "w") as dst:
        for name in src.namelist():
            data = src.read(name)
            if name == "ppt/theme/theme1.xml":
                root = xml.fromstring(data)
                style = root.find(".//" + qn("a:lnStyleLst"))[1]
                style.clear()
                style.set("w", str(px(6)))
                fill = xml.SubElement(style, qn("a:solidFill"))
                xml.SubElement(fill, qn("a:schemeClr"), val="phClr")
                xml.SubElement(style, qn("a:prstDash"), val="dash")
                data = xml.tostring(root)
            dst.writestr(name, data)
    return result.getvalue()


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
    page.locator("#file").set_input_files(dict(name="theme-lines.pptx",
        mimeType="application/octet-stream", buffer=theme_lines()))
    shaft = svg.locator('path[d="M80 260 L880 260"]')
    expect(shaft).to_have_count(1)  # A horizontal SVG path has a zero-height layout box.
    image = Image.open(BytesIO(svg.screenshot(path=out/"theme-lines.png"))).convert("RGB")
    for stroke in [shaft, svg.locator('rect[x="80"][y="80"]')]:
        expect(stroke).to_have_attribute("stroke-width", "6")
        expect(stroke).to_have_attribute("stroke-dasharray", "24 18")
        expect(stroke).to_have_attribute("stroke-opacity", "0.5")
    assert painted(90, 260) and not painted(112, 260)
    direct = svg.locator('path[d="M80 340 L880 340"]')
    expect(direct).to_have_attribute("stroke-width", "10")
    expect(direct).to_have_attribute("stroke", "#FFBE70")
    assert direct.get_attribute("stroke-dasharray") is None
    assert direct.get_attribute("stroke-opacity") is None
    expect(svg.locator('path[stroke-width="2"][stroke-dasharray="24 18"]')).to_have_count(2)
    expect(svg.locator('path[fill-opacity="0.5"]')).to_have_count(1)
    expect(svg.locator('path[d="M80 490 L880 490"]')).to_have_count(0)
    browser.close()
