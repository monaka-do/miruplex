"""CT-140. Check clipping, mirrored image tiles, hatch contrast and gradient outlines."""
from io import BytesIO
import os
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Pt

out = Path(__file__).resolve().parents[1] / "target/paint"
out.mkdir(parents=True, exist_ok=True)


def px(n):
    return round(n*9525)


deck = Presentation()
deck.slide_width, deck.slide_height = px(1200), px(675)
slide = deck.slides.add_slide(deck.slide_layouts[6])


def label(x, y, text, width, size=16):
    f = slide.shapes.add_textbox(px(x), px(y), px(width), px(44)).text_frame
    f.margin_left = f.margin_top = 0
    r = f.paragraphs[0].add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.bold = True
    r.font.color.rgb = RGBColor.from_string("152945")


def shape(kind, x, y, w, h):
    el = slide.shapes.add_shape(kind, px(x), px(y), px(w), px(h))._element
    el.remove(el.find(qn("p:style")))
    return el.spPr


label(54, 27, "画像の切り抜きとタイル反転", 1000, 23)
# The four quadrants distinguish x, y and xy flips, including image reuse.
a, b, c, d = (30, 65, 135), (24, 172, 148), (247, 176, 64), (184, 54, 90)
img = Image.new("RGB", (160, 160), a)
for box, color in [((80, 0, 160, 80), b), ((0, 80, 80, 160), c), ((80, 80, 160, 160), d)]:
    img.paste(color, box)
data = BytesIO()
img.save(data, "PNG")
data.seek(0)
_, rid = slide.part.get_or_add_image_part(data)
for i, (kind, title) in enumerate([(MSO_SHAPE.STAR_5_POINT, "star5"),
                                    (MSO_SHAPE.HEXAGON, "hexagon"),
                                    (MSO_SHAPE.ROUNDED_RECTANGLE, "roundRect"),
                                    (MSO_SHAPE.ROUNDED_RECTANGLE, "tile  /  xy")]):
    x = 54 + i*280
    tile = '<a:tile sx="50000" sy="50000" flip="xy" algn="tl"/>' if i == 3 else (
        '<a:srcRect l="10000" r="10000"/><a:stretch><a:fillRect/></a:stretch>')
    if i == 1:
        tile = '<a:srcRect l="30000"/><a:stretch><a:fillRect l="-10000" r="-10000"/></a:stretch>'
    fill = parse_xml(f'<a:blipFill {nsdecls("a","r")}><a:blip r:embed="{rid}"/>{tile}</a:blipFill>')
    if i == 0:
        pic = slide.shapes.add_picture(data, px(x), px(92), px(248), px(160))._element
        pic.spPr.find(qn("a:prstGeom")).set("prst", "star5")
        fill.tag = qn("p:blipFill")
        pic.replace(pic.find(qn("p:blipFill")), fill)
    else:
        shape(kind, x, 92, 248, 160).append(fill)
    label(x, 260, title, 240)

label(54, 318, "パターン塗りとグラデーション線", 1000, 23)
patterns = ("wdUpDiag", "pct5", "dkHorz", "trellis", "divot", "zigZag")
for i, name in enumerate(patterns):
    x = 54 + i*184
    prop = shape(MSO_SHAPE.RECTANGLE, x, 380, 164, 84)
    prop.append(parse_xml(f'<a:pattFill {nsdecls("a")} prst="{name}">'
        '<a:fgClr><a:srgbClr val="1E4187"/></a:fgClr><a:bgClr><a:srgbClr val="FFF2CC"/></a:bgClr></a:pattFill>'))
    label(x, 475, name, 170)

outline = shape(MSO_SHAPE.ROUNDED_RECTANGLE, 62, 550, 1076, 76)
outline.append(parse_xml(f'<a:solidFill {nsdecls("a")}><a:srgbClr val="FFFFFF"/></a:solidFill>'))
outline.append(parse_xml(f'<a:ln {nsdecls("a")} w="152400"><a:gradFill><a:gsLst>'
    '<a:gs pos="0"><a:srgbClr val="FF0000"/></a:gs><a:gs pos="100000"><a:srgbClr val="0000FF"/></a:gs>'
    '</a:gsLst><a:lin ang="0"/></a:gradFill></a:ln>'))
deck_data = BytesIO()
deck.save(deck_data)

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1080})
    page.goto("http://127.0.0.1:4173/")
    page.add_style_tag(content="main{width:1200px} #slide{border-radius:0}")
    page.locator("#file").set_input_files(dict(name="paint.pptx", buffer=deck_data.getvalue(),
                                               mimeType="application/octet-stream"))
    expect(page.locator("#slide")).to_have_attribute("data-page", "1")
    svg = page.locator("#slide svg")
    shot = Image.open(BytesIO(svg.screenshot(path=out/"paint.png"))).convert("RGB")
    assert shot.width == 1200
    pixel = shot.getpixel
    white = (255, 255, 255)
    for x in (54, 334, 614, 894):
        assert pixel((x+3, 95)) == white
        if x in (54, 614):
            assert pixel((x+113, 157)) == a
    assert pixel((54+80, 110)) == white  # between star tips
    assert pixel((334+15, 120)) == white  # outside the hexagon
    # Center stripe at x=60 after both source and stretch offsets.
    assert pixel((334+52, 157)) == a and pixel((334+65, 157)) == b
    assert pixel((614+15, 120)) == a
    for row, colors in enumerate(((a,b,b,a), (c,d,d,c), (c,d,d,c), (a,b,b,a))):
        for col, color in enumerate(colors):
            assert pixel((914+40*col, 112+40*row)) == color, (col, row)
    for i, (lo, hi) in enumerate(((.3,.48), (.02,.07), (.45,.55), (.66,.8), (.07,.17), (.2,.35))):
        tile = shot.crop((62+i*184, 388, 206+i*184, 452))
        ratio = (255-sum(tile.getchannel("R").tobytes())/(144*64))/(255-30)
        assert lo < ratio < hi, (patterns[i], ratio)
    assert pixel((62,588))[0]>245 and pixel((1138,588))[2]>245
    assert all(110 < channel < 145 for channel in pixel((600,550))[::2])
    assert pixel((600,588)) == white
    assert sum(pixel((600,y)) != white for y in range(530,570)) == 16
    assert page.evaluate("""async()=>{
      const {validateSvg}=await import('/view.js');
      return ['url(https://invalid.example/a)','url(#mpg2)','url(#mpg1)'].every((stroke,i)=>{
        const defs=i===2?'<defs><pattern id="mpg1"><path stroke="url(#mpg1)"/></pattern></defs>':'';
        const doc=new DOMParser().parseFromString('<svg xmlns="http://www.w3.org/2000/svg">'+defs+
          '<rect stroke="'+stroke+'"/></svg>', 'image/svg+xml');
        try{validateSvg(doc);return false}catch(e){return e.message==='InvalidSVG'}
      });
    }""")
    browser.close()
    print("CT-140 clipped pictures, mirrored tiles, six patterns and scoped strokes passed")
