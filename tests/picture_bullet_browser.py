"""CT-116, CT-118. A picture bullet shares decoded media and tracks its paragraph."""
from io import BytesIO
import os
from pathlib import Path

from lxml import etree as xml
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt


def png(rgb):
    stream = BytesIO()
    Image.new("RGB", (24, 24), rgb).save(stream, "PNG")
    return stream


def item(frame, text, rid, size=100000):
    p = frame.add_paragraph() if frame.text else frame.paragraphs[0]
    p.text = text
    props = p._p.get_or_add_pPr()
    props.set("marL", "381000")
    props.set("indent", "-381000")
    xml.SubElement(props, qn("a:buSzPct"), val=str(size))
    pic = xml.SubElement(props, qn("a:buBlip"))
    xml.SubElement(pic, qn("a:blip"), {qn("r:embed"): rid})
    if text:
        p.runs[0].font.size = Pt(24)


deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[6])
frame = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(5)).text_frame
frame.word_wrap = True
ink = (210, 38, 66)
_, rid = slide.part.get_or_add_image_part(png(ink))
item(frame, "これは画像の行頭記号を含む折り返し段落です。", rid)
item(frame, "同じ画像を半分のサイズで使用", rid, 50000)
_, unused = slide.part.get_or_add_image_part(png((0, 255, 0)))
item(frame, "", unused)
vertical = slide.shapes.add_textbox(Inches(7), Inches(1), Inches(2), Inches(5)).text_frame
vertical._txBody.bodyPr.set("vert", "eaVert")
item(vertical, "縦書き", rid)
slide = deck.slides.add_slide(deck.slide_layouts[6])
blocked = slide.part.relate_to("https://invalid.example/bullet.png", RT.IMAGE, is_external=True)
item(slide.shapes.add_textbox(0, 0, Inches(6), Inches(2)).text_frame, "external", blocked)


# CT-118. Shape placeholders without a type inherit bodyStyle. The layout
# and slide deliberately reuse the same relationship id for different PNGs.
layout = deck.slide_layouts[1]
master = layout.slide_master
blue, green = (31, 91, 191), (42, 160, 88)
_, layout_id = layout.part.get_or_add_image_part(png(blue))
_, master_id = master.part.get_or_add_image_part(png(green))
blocked = master.part.relate_to("https://invalid.example/master.png", RT.IMAGE, is_external=True)


def inherited(parent, level, rid):
    tag = qn(f"a:lvl{level}pPr")
    props = parent.find(tag)
    if props is None:
        props = xml.SubElement(parent, tag)
    props.clear()
    props.set("marL", "381000")
    props.set("indent", "-381000")
    pic = xml.SubElement(props, qn("a:buBlip"))
    xml.SubElement(pic, qn("a:blip"), {qn("r:embed"): rid})


body_style = master._element.find(".//"+qn("p:bodyStyle"))
inherited(body_style, 1, master_id)
inherited(body_style, 2, master_id)
inherited(body_style, 3, blocked)
inherited(layout.placeholders[1]._element.find(".//"+qn("a:lstStyle")), 1, layout_id)
slide = deck.slides.add_slide(layout)
_, table_id = slide.part.get_or_add_image_part(png(ink))
assert layout_id == table_id
frame = slide.placeholders[1].text_frame
for level, label in enumerate(("レイアウト", "マスター", "行頭記号を解除")):
    p = frame.add_paragraph() if level else frame.paragraphs[0]
    p.text = label
    p.level = level
    p.runs[0].font.size = Pt(24)
    if level == 2:
        xml.SubElement(p._p.get_or_add_pPr(), qn("a:buNone"))
item(frame, "段落で上書き", table_id)
table = slide.shapes.add_table(1, 1, Inches(1), Inches(5), Inches(5), Inches(1)).table
item(table.cell(0, 0).text_frame, "表の画像行頭記号", table_id)
slide = deck.slides.add_slide(layout)
p = slide.placeholders[1].text_frame.paragraphs[0]
p.text = "external master"
p.level = 2
data = BytesIO()
deck.save(data)

out = Path(__file__).resolve().parents[1]/"target/picture_bullet"
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1100})
    external = []
    url = "http://127.0.0.1:4173/"

    def local(route):
        if route.request.url.startswith(url):
            route.continue_()
        else:
            external.append(route.request.url)
            route.abort()

    page.route("**/*", local)
    page.goto(url)
    page.locator("#file").set_input_files(dict(name="picture_bullets.pptx",
        mimeType="application/octet-stream", buffer=data.getvalue()))
    host = page.locator("#slide")
    expect(host).to_have_attribute("data-page", "1")
    svg = host.locator("svg")
    markers = svg.locator("image")
    expect(markers).to_have_count(3)
    hrefs = markers.evaluate_all("nodes=>nodes.map(n=>n.getAttribute('href'))")
    assert len(set(hrefs)) == 1 and hrefs[0].startswith("blob:")
    shot = Image.open(BytesIO(svg.screenshot(path=out/"picture_bullet.png"))).convert("RGB")
    boxes = markers.evaluate_all("""nodes=>nodes.map(n=>{
      const b=n.getBBox();return [b.x,b.y,b.width,b.height];
    })""")
    assert [b[2] for b in boxes] == [32, 16, 32]
    assert boxes[1][1]-boxes[0][1] > 70
    for x, y, w, h in boxes:
        pixel = shot.getpixel((round((x+w/2)*shot.width/960), round((y+h/2)*shot.height/720)))
        assert pixel == ink, pixel
    assert markers.last.bounding_box()["y"] < host.get_by_text("縦書き").bounding_box()["y"]
    page.locator("#next").click()
    expect(page.locator("#status")).to_contain_text("ExternalResource")
    expect(host).to_have_attribute("data-page", "1")
    page.locator("#next").click()
    expect(host).to_have_attribute("data-page", "3")
    expect(markers).to_have_count(4)
    inherited_shot = Image.open(BytesIO(svg.screenshot(path=out/"inherited.png"))).convert("RGB")
    for node, expected in zip(markers.all(), [blue, green, ink, ink]):
        x, y = node.evaluate("n=>{const b=n.getBBox();return [b.x+b.width/2,b.y+b.height/2]}")
        pixel = inherited_shot.getpixel((round(x*inherited_shot.width/960),
                                         round(y*inherited_shot.height/720)))
        assert pixel == expected, (pixel, expected)
    assert markers.nth(2).get_attribute("href") == markers.nth(3).get_attribute("href")
    page.locator("#next").click()
    expect(page.locator("#status")).to_contain_text("ExternalResource")
    expect(host).to_have_attribute("data-page", "3")
    assert not external
    browser.close()
    print("CT-116/118 shared PNG, vertical, table, layout/master, overrides and external rejection")
