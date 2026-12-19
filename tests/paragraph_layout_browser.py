"""CT-138. Anchored columns, RTL, explicit tabs, symbols and literal line feeds."""
from io import BytesIO
import os
from pathlib import Path

from lxml import etree
from playwright.sync_api import expect, sync_playwright
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Pt


deck = Presentation()
deck.slide_width, deck.slide_height = Pt(840), Pt(335)
slide = deck.slides.add_slide(deck.slide_layouts[6])


def frame(x, y, width, height, **attrs):
    tf = slide.shapes.add_textbox(*map(Pt, (x, y, width, height))).text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.word_wrap = True
    tf._txBody.bodyPr.attrib.update(attrs)
    return tf.paragraphs[0]


def add(p, text, ea=None):
    r = p.add_run()
    r.text = text
    r.font.size = Pt(15)
    if ea:
        etree.SubElement(r._r.get_or_add_rPr(), qn("a:ea"), typeface=ea)
    return r


# Five cells per line, three lines in the tallest column and one in the next.
p = frame(30, 30, 172, 60, numCol="2", spcCol=str(Pt(16)), anchor="ctr")
add(p, "春夏秋冬風花雪月山川海森空雲虹星")
p = frame(260, 30, 300, 60, anchor="ctr")
p.alignment = PP_ALIGN.CENTER
tabs = etree.SubElement(p._p.get_or_add_pPr(), qn("a:tabLst"))
for pos, align in [(90, "l"), (180, "r")]:
    etree.SubElement(tabs, qn("a:tab"), pos=str(Pt(pos)), algn=align)
add(p, "時刻\t")
add(p, "便名").font.bold = True
add(p, "\t行先")
p = frame(570, 30, 220, 60, anchor="ctr")
p.alignment = PP_ALIGN.RIGHT
p._p.get_or_add_pPr().set("rtl", "1")
add(p, "رحلة ABC 456")
p = frame(570, 91, 220, 40)
p.alignment = PP_ALIGN.RIGHT
p._p.get_or_add_pPr().set("rtl", "1")
add(p, "البوابة")
add(p, " D12").font.bold = True
for y, symbol, wing, value in [(145, "§", True, "出発"), (185, "§", False, "到着")]:
    p = frame(30, y, 180, 35)
    props = p._p.get_or_add_pPr()
    props.attrib.update({"marL": str(Pt(30)), "indent": str(Pt(-30))})
    if wing:
        etree.SubElement(props, qn("a:buFont"), typeface="Wingdings")
    etree.SubElement(props, qn("a:buChar"), char=symbol)
    add(p, value)
p = frame(260, 145, 260, 60, anchor="ctr")
p.alignment = PP_ALIGN.CENTER
r = add(p, "dummy", "ＭＳ Ｐゴシック")
r._r.find(qn("a:t")).text = "予約受付\n窓口・オンライン"
p = frame(570, 145, 140, 160, vert="eaVert", anchor="ctr")
add(p, "青空")
p = frame(30, 260, 200, 42)
add(p, "通常書体", "ＭＳ ゴシック")
p = frame(260, 260, 200, 42)
run = add(p, "文字間隔", "ＭＳ Ｐゴシック")
run._r.get_or_add_rPr().set("spc", "75")
# CT-145. The default theme resolves +mn-ea to MS PGothic for Jpan.
# The first two labels fit using the font's proportional metrics. The
# controls must keep their ordinary advances and wrap where necessary.
slide = deck.slides.add_slide(deck.slide_layouts[6])
labels = [
    (["チケット・予約受付"], 170, "+mn-ea", "ja-JP", 1),
    (["チケット・予約受", "付"], 170, "+mj-ea", "ja-JP", 1),
    (["チケット・予約受付"], 170, "ＭＳ ゴシック", "ja-JP", 2),
    (["チケット・予約受付"], 170, "+mn-ea", "en-US", 2),
    (["チケット・予約受付"], 210, "+mn-ea", "ja-JP", 1),
    (["春夏秋冬山川海"], 130, "+mn-ea", "ja-JP", 2),
]
for i, (parts, width, face, lang, _) in enumerate(labels):
    p = frame(45+(i%3)*260, 50+(i//3)*135, .75*width, 60, anchor="ctr")
    p.alignment = PP_ALIGN.CENTER
    for j, text in enumerate(parts):
        r = add(p, text, face)
        r._r.get_or_add_rPr().set("lang", lang)
        if j:
            r.font.italic = True
source = BytesIO()
deck.save(source)
out = Path(__file__).resolve().parents[1] / "target/paragraph-layout"
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 960})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="schedule.pptx",
        mimeType="application/octet-stream", buffer=source.getvalue()))
    svg = page.locator("#slide svg")
    expect(svg).to_contain_text("予約受付")
    svg.screenshot(path=out/"paragraph-layout.png")
    rows = svg.locator("text").evaluate_all("""ts=>ts.map(t=>{
      const box=t.getBBox();
      return [t.textContent,+t.getAttribute("x"),+t.getAttribute("y"),
        t.style.fontFeatureSettings, box.x, box.width];
    })""")
    row = {t: props for t, *props in rows}
    assert [t for t, *_ in rows[:4]] == ["春夏秋冬風", "花雪月山川", "海森空雲虹", "星"], rows
    assert abs(row["星"][1]-row["春夏秋冬風"][1]) < .1 and row["星"][0] > 160
    assert abs(row["星"][1]-64.6) < .1 and row["海森空雲虹"][1] < 120
    left = row["時刻"][0]
    assert abs(row["便名"][0]-left-120) < .1
    assert abs(row["行先"][0]+row["行先"][4]-left-240) < 1
    assert "▪" in row and "§" in row
    assert abs(row["窓口・オンライン"][1]-row["予約受付"][1]-24) < .1
    assert "palt" in row["予約受付"][2]
    assert not row["通常書体"][2] and not row["文字間隔"][2]
    assert abs(row["青空"][0]-640*4/3) < 6
    assert row["البوابة"][0] > row[" D12"][0]
    rtl = svg.get_by_text("رحلة ABC 456", exact=True)
    assert rtl.evaluate("""t=>t.getStartPositionOfChar(0).x>t.getStartPositionOfChar(5).x &&
                            Math.abs(t.getBBox().x+t.getBBox().width-790*4/3)<4""")
    page.locator("#next").click()
    expect(page.locator("#slide")).to_have_attribute("data-page", "2")
    svg.screenshot(path=out/"japanese-wrap.png")
    nodes = svg.locator("text").evaluate_all("""ts=>ts.map(t=>{
      const b=t.getBBox();
      return [t.textContent,+t.getAttribute("y"),b.x,b.y,b.width,b.height,
              t.style.fontFeatureSettings,t.hasAttribute("textLength")];
    })""")
    for i, (parts, width, _, _, count) in enumerate(labels):
        left = (45+(i%3)*260)*4/3
        top = (50+(i//3)*135)*4/3
        group = [n for n in nodes if left-1 <= n[2] < left+width and top <= n[1] < top+80]
        assert "".join(n[0] for n in group) == "".join(parts), (i, group)
        assert len(set(n[1] for n in group)) == count, (i, group)
        for value, _, x, y, w, h, features, stretched in group:
            assert x+w <= left+width+1 and top <= y <= y+h <= top+80, (i, group)
            assert ("palt" in features) == (i < 2) and not stretched, (i, group)
    browser.close()
