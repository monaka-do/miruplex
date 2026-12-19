"""CT-119/120/121. Resolve theme media and inherit title properties."""
from io import BytesIO
import os
from pathlib import Path

from lxml import etree as xml
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt


def fixture(external=False):
    deck = Presentation()
    master = deck.slide_master
    master.element.find(".//"+qn("p:bgRef")).set("idx", "1003")
    mapping = master.element.find(qn("p:clrMap"))
    mapping.attrib.update(dict(bg1="dk1", tx1="lt1"))
    theme = master.part.part_related_by(RT.THEME)
    if external:
        rid = theme.relate_to("https://invalid.example/theme.png", RT.IMAGE, is_external=True)
    else:
        image = Image.new("RGB", (320, 240), "#0C3366")
        draw = ImageDraw.Draw(image)
        for radius in (50, 65, 90, 125):
            draw.ellipse((-radius, -radius, radius, radius), outline="#237589", width=2)
        draw.rectangle((0, 223, 319, 239), fill="#137978")
        png = BytesIO()
        image.save(png, "PNG")
        png.seek(0)
        rid = theme.relate_to(deck.part.package.get_or_add_image_part(png), RT.IMAGE)
    root = xml.fromstring(theme.blob)
    fill = root.find(".//"+qn("a:bgFillStyleLst"))[2]
    fill.clear()
    fill.tag = qn("a:blipFill")
    xml.SubElement(fill, qn("a:blip"), {qn("r:embed"): rid})
    xml.SubElement(xml.SubElement(fill, qn("a:stretch")), qn("a:fillRect"))
    theme.blob = xml.tostring(root)
    layout = deck.slide_layouts[0]
    layout.placeholders[0].element.find(".//"+qn("a:bodyPr")).set("anchor", "b")
    for i in range(2):
        slide = deck.slides.add_slide(layout)
        title = slide.shapes.title
        title.text = "テーマの背景と配色"
        title.text_frame.paragraphs[0].runs[0].font.size = Pt(32)
        if i:
            title.text_frame._txBody.bodyPr.set("anchor", "t")
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = RGBColor.from_string("F1F8FF")
            override = slide._element.find(qn("p:clrMapOvr"))
            override.clear()
            attrs = dict(mapping.attrib, tx1="dk1", bg1="lt1")
            xml.SubElement(override, qn("a:overrideClrMapping"), attrs)
    data = BytesIO()
    deck.save(data)
    return dict(name="theme.pptx", mimeType="application/octet-stream", buffer=data.getvalue())


def visibility_fixture():
    deck = Presentation()
    layout, custom = deck.slide_layouts[6], deck.slide_layouts[5]
    custom.element.set("showMasterSp", "false")

    def label(shapes, name, top):
        box = shapes.add_textbox(Inches(1), Inches(top), Inches(5), Inches(.5))
        box.text = name
        return box.element

    first = deck.slides.add_slide(layout)
    # Move plain text boxes into the inherited parts. They have no local media.
    for owner, name, top in [(deck.slide_master, "MASTER", 1),
                             (layout, "LAYOUT", 2), (custom, "CUSTOM", 2)]:
        node = label(first.shapes, name, top)
        node.find(".//"+qn("p:cNvPr")).set("id", "100")
        owner.element.find(".//"+qn("p:spTree")).append(node)

    outer = first.shapes.add_group_shape()
    inner = outer.shapes.add_group_shape()
    label(inner.shapes, "SECRET", 3)
    inner.element.find("./"+qn("p:nvGrpSpPr")+"/"+qn("p:cNvPr")).set("hidden", "1")
    label(outer.shapes, "SIBLING", 4)
    single = label(first.shapes, "PRIVATE", 5)
    single.find(".//"+qn("p:cNvPr")).set("hidden", "true")
    first.element.set("show", "0")  # Hidden slideshow pages remain navigable.
    second = deck.slides.add_slide(layout)
    second.element.set("showMasterSp", "0")
    label(second.shapes, "LOCAL", 3)
    third = deck.slides.add_slide(custom)
    third.shapes.title.text = "TITLE"  # Geometry must still come from the layout.
    data = BytesIO()
    deck.save(data)
    return dict(name="visibility.pptx", mimeType="application/octet-stream", buffer=data.getvalue())


out = Path(__file__).resolve().parents[1]/"target/template"
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1100})
    url = "http://127.0.0.1:4173/"
    outside = []

    def local(route):
        if route.request.url.startswith(url):
            route.continue_()
        else:
            outside.append(route.request.url)
            route.abort()

    page.route("**/*", local)
    page.goto(url)
    page.locator("#file").set_input_files(fixture())
    host = page.locator("#slide")
    svg = host.locator("svg")
    for i, ink, bg in [(1, "#ffffff", (12, 51, 102)), (2, "#000000", (241, 248, 255))]:
        expect(host).to_have_attribute("data-page", str(i))
        expect(svg.locator("image")).to_have_count(2-i)
        title = svg.get_by_text("テーマの背景と配色")
        assert title.get_attribute("fill").lower() == ink
        y = float(title.get_attribute("y"))
        assert (340 < y < 380 if i == 1 else 245 < y < 285), y
        shot = Image.open(BytesIO(svg.screenshot(path=out/f"theme-{i}.png"))).convert("RGB")
        assert shot.getpixel((shot.width-20, 20)) == bg
        if i == 1:
            assert shot.getpixel((20, shot.height-20)) == (19, 121, 120)
            page.locator("#next").click()
    page.locator("#file").set_input_files(fixture(True))
    expect(page.locator("#status")).to_contain_text("ExternalResource")
    page.locator("#file").set_input_files(visibility_fixture())
    for i, expected in enumerate([{"MASTER", "LAYOUT", "SIBLING"}, {"LOCAL"}, {"CUSTOM", "TITLE"}], 1):
        expect(host).to_have_attribute("data-page", str(i))
        assert set(svg.locator("text").all_text_contents()) == expected
        svg.screenshot(path=out/f"visibility-{i}.png")
        if i < 3:
            page.locator("#next").click()
    assert not outside
    browser.close()
