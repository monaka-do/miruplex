"""CT-115: vertical lists, run boundaries and wrapped columns."""
from io import BytesIO
import os
from pathlib import Path

from lxml import etree
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn
from pptx.util import Pt

out = Path(__file__).resolve().parents[1] / "target/vertical"
out.mkdir(parents=True, exist_ok=True)
deck = Presentation()
deck.slide_width, deck.slide_height = Pt(864), Pt(360)
slide = deck.slides.add_slide(deck.slide_layouts[6])
modes = ["eaVert", "vert", "vert270", "wordArtVert"]
for i, mode in enumerate(modes):
    x = 216*i+26
    title = slide.shapes.add_textbox(Pt(x), Pt(14), Pt(178), Pt(35))
    title.text = mode
    title.text_frame.paragraphs[0].runs[0].font.size = Pt(18)
    obj = slide.shapes.add_textbox(Pt(x), Pt(65), Pt(166), Pt(254))
    tf = obj.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = Pt(0)
    tf._txBody.bodyPr.set("vert", mode)
    for j, pieces in enumerate([["赤青", "黄緑紫灰黒白茶紺桃橙銀"], ["春夏秋冬"]]):
        p = tf.add_paragraph() if j else tf.paragraphs[0]
        props = p._p.get_or_add_pPr()
        props.set("marL", str(Pt(36)))
        props.set("indent", str(Pt(-36)))
        etree.SubElement(props, qn("a:buChar"), char="●" if not j else "◆")
        for k, piece in enumerate(pieces):
            run = p.add_run()
            run.text = piece
            run.font.size = Pt(22)
            run.font.color.rgb = RGBColor.from_string("106B92" if not k else "AC423B")

source = BytesIO()
deck.save(source)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="vertical.pptx", buffer=source.getvalue(),
                                                mimeType="application/octet-stream"))
    svg = page.locator("#slide svg")
    expect(svg).to_contain_text("春夏秋冬")
    svg.screenshot(path=out/"vertical.png")
    items = svg.locator("text").evaluate_all("""nodes=>nodes.map(el=>{
      const r=el.getBoundingClientRect();
      return [el.textContent,r.x+r.width/2,r.y,r.bottom];
    })""")
    def matches(value):
        found = [a for a in items if a[0].startswith(value)]
        assert len(found) == 4, items
        return found
    for i, mode in enumerate(modes):
        a, b, c, d, e = [matches(v)[i] for v in ("●", "赤青", "黄", "◆", "春夏")]
        assert max(abs(a[1]-b[1]), abs(b[1]-c[1]), abs(d[1]-e[1])) < 3, items
        if mode == "vert270":
            assert a[2] > b[3] >= b[2] >= c[3]-1 and d[2] > e[3], items
            assert d[1] > a[1]+50, items
        else:
            assert a[3] < b[2] <= b[3] <= c[2]+1 and d[3] < e[2], items
            assert d[1] < a[1]-50, items
        start = 3 if mode == "vert270" else 2
        assert abs(a[start]-d[start]) < 3, items
    browser.close()
