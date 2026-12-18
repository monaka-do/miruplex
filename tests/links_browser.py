"""CT-113. Text, home button and picture links in the public viewer."""
from io import BytesIO
import os
from pathlib import Path

from lxml import etree as xml
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Inches


deck = Presentation()
home, text, picture = (deck.slides.add_slide(deck.slide_layouts[6]) for _ in range(3))
button = home.shapes.add_shape(MSO_SHAPE.ACTION_BUTTON_HOME, Inches(1), Inches(1), Inches(1), Inches(1))
button.click_action.target_slide = text
box = home.shapes.add_textbox(Inches(1), Inches(3), Inches(8), Inches(2))
run = box.text_frame.paragraphs[0].add_run()
run.text = "External link"
run.hyperlink.address = "https://untrusted.invalid/"
run = box.text_frame.add_paragraph().add_run()
run.text = "Internal link"
rel = home.part.relate_to(picture.part, RT.SLIDE)
xml.SubElement(run._r.get_or_add_rPr(), qn('a:hlinkClick'), {
    qn("r:id"): rel, "action": "ppaction://hlinksldjump"})
text.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text = "Destination"
image = BytesIO()
Image.new("RGB", (50, 50), "#308070").save(image, "PNG")
pic = picture.shapes.add_picture(image, Inches(1), Inches(1), Inches(2), Inches(2))
pic.click_action.target_slide = home
# The file names do not correspond to the order of the destination slides.
ids = deck.slides._sldIdLst
ids.append(ids[1])
buf = BytesIO()
deck.save(buf)

out = Path(__file__).resolve().parents[1]/"target/links"
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1100})
    url = "http://127.0.0.1:4173/"
    external = []

    def local(route):
        if route.request.url.startswith(url):
            route.continue_()
        else:
            external.append(route.request.url)
            route.abort()

    page.route("**/*", local)
    page.goto(url)
    page.locator("#file").set_input_files(dict(name="links.pptx",
        mimeType="application/octet-stream", buffer=buf.getvalue()))
    host = page.locator("#slide")
    expect(host).to_have_attribute("data-page", "1")
    host.locator("svg").screenshot(path=out/"links.png")
    expect(host.locator("a, [href]")).to_have_count(0)
    first = host.get_by_text("External link")
    expect(first).to_have_attribute("fill", "#0000FF")
    assert first.evaluate("e=>e.nextElementSibling.getAttribute('stroke')===e.getAttribute('fill')")
    internal = host.locator("text[data-slide]")
    expect(internal).to_have_attribute("data-slide", "2")
    first.click()
    expect(host).to_have_attribute("data-page", "1")
    internal.press("Enter")
    expect(host).to_have_attribute("data-page", "2")
    host.locator("image").click()
    expect(host).to_have_attribute("data-page", "1")
    host.locator("g[data-slide]").click()
    expect(host).to_have_attribute("data-page", "3")
    expect(host).to_contain_text("Destination")
    assert not external and page.url == url and len(page.context.pages) == 1
    browser.close()
    print("CT-113: inert external link, keyboard, picture and button jumps")
