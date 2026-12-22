"""CT-83..86. Synthetic, unmodified python-pptx theme."""
from io import BytesIO
import os
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.util import Inches

out = Path(__file__).resolve().parents[1]/"target/evidence/screenshots"
deck = Presentation()
deck.slide_width, deck.slide_height = Inches(12), Inches(6.75)
slide = deck.slides.add_slide(deck.slide_layouts[6])
for i, name in enumerate(["ISOSCELES_TRIANGLE", "SUN", "DONUT", "CIRCULAR_ARROW",
                          "CUBE", "CAN", "BEVEL", "CLOUD_CALLOUT"]):
    obj = slide.shapes.add_shape(getattr(MSO_SHAPE, name), Inches(.45 + 2.9*(i%4)),
                                 Inches(.45 + 2.85*(i//4)), Inches(2.35), Inches(1.9))
    if i == 0:
        obj.text = "A"
slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(.5), Inches(6.1),
                           Inches(11.5), Inches(6.1))
source = BytesIO()
deck.save(source)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width":1440,"height":1100})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="presets.pptx",
        mimeType="application/octet-stream",buffer=source.getvalue()))
    svg = page.locator("#slide svg")
    expect(svg).to_contain_text("A")
    assert svg.locator("path[opacity]").count() >= 7
    assert svg.locator("path").evaluate_all("els=>els.some(p=>p.getAttribute('d').split('M').length>=10)")
    img = Image.open(BytesIO(svg.screenshot(path=out/"presets.png"))).convert("RGB")
    w,h = img.size
    def painted(x,y):
        return min(img.getpixel((int(x*w/12),int(y*h/6.75)))) < 205
    assert not painted(7.425,1.4) and painted(7.425,.64)
    assert painted(1.7,3.46) and painted(1.7,4.4) and painted(2.6,4.4)
    assert sum(any(painted(i/10,6.1+j*.01) for j in range(-3,4)) for i in range(6,115)) >= 105
    browser.close()
