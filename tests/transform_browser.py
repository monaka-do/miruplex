"""CT-143. Nested scale applies to extents, never shears a rotated child."""
from io import BytesIO
import os
from pathlib import Path

from lxml import etree
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Pt


deck = Presentation()
deck.slide_width, deck.slide_height = Pt(840), Pt(460)
slide = deck.slides.add_slide(deck.slide_layouts[6])
for i, flip in enumerate(("flipH", "flipV")):
    group = slide.shapes.add_group_shape()
    inner = group.shapes.add_group_shape()
    oval = inner.shapes.add_shape(MSO_SHAPE.OVAL, Pt(92 + i * 420), Pt(54), Pt(120), Pt(120))
    oval.text = ("East", "West")[i]
    inner.rotation = 30
    tx = group._element.xpath("./p:grpSpPr/a:xfrm")[0]
    tx.set(flip, "1")
    tx.set("rot", str(45 * 60000))
    tx[1].set("cx", str(Pt(220)))
    tx[1].set("cy", str(Pt(96)))

for i, label in enumerate(("Upright", "Body", "Flip")):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(82+255*i), Pt(302), Pt(160), Pt(88))
    shape.text = label
    if i == 0:
        shape.rotation = 30
        shape.text_frame._txBody.bodyPr.set("upright", "1")
    elif i == 1:
        shape.text_frame._txBody.bodyPr.set("rot", str(90 * 60000))
    else:
        shape.rotation = 335
        shape._element.spPr.xfrm.set("flipH", "1")
        # A 3D group inside flipH used to close before the reflection,
        # leaving the text mirrored and unprojected.
        shape._element.spPr.append(etree.fromstring("""
          <a:scene3d xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
            <a:camera prst="orthographicFront"/>
            <a:lightRig rig="threePt" dir="t"/>
          </a:scene3d>"""))

source = BytesIO()
deck.save(source)
out = Path(__file__).resolve().parents[1]/"target/transform"
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="groups.pptx",
        mimeType="application/octet-stream", buffer=source.getvalue()))
    svg = page.locator("#slide svg")
    expect(svg).to_contain_text("Upright")
    svg.screenshot(path=out/"transform.png")
    data = svg.locator("text,ellipse").evaluate_all("""nodes=>nodes.map(e=>{
        const m=e.getCTM();
        return [e.localName,e.textContent,Math.atan2(m.b,m.a)*180/Math.PI,
                m.a*m.d-m.b*m.c,m.a*m.c+m.b*m.d,
                +e.getAttribute("rx"),+e.getAttribute("ry")];
    })""")
    angles = {"East": 15, "West": -165, "Upright": 0, "Body": 90, "Flip": -25}
    ovals = 0
    for tag, label, angle, det, skew, rx, ry in data:
        assert abs(skew) < 1e-5
        if tag == "ellipse":
            assert abs(rx/ry-220/96) < 1e-5
            ovals += 1
        else:
            assert det > 0 and abs(angle-angles.pop(label)) < .001, data
    assert ovals == 2 and not angles
    browser.close()
