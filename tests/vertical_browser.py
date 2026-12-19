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

# CT-126. Every band starts on the right, with a separate inline origin.
slide = deck.slides.add_slide(deck.slide_layouts[6])
sample = "春夏秋冬" * 11
for n in (1, 2, 3):
    frame = slide.shapes.add_textbox(Pt(288*n-170), Pt(55), Pt(72), Pt(225)).text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.word_wrap = True
    props = frame._txBody.bodyPr
    props.set("vert", "eaVert")
    props.set("numCol", str(n))
    props.set("spcCol", str(Pt(11.25)))
    run = frame.paragraphs[0].add_run()
    run.text = sample
    run.font.size = Pt(15)
    run.font.color.rgb = RGBColor.from_string("106B92")

source = BytesIO()
deck.save(source)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto("http://127.0.0.1:4173/")
    # CT-127. Upright stacked text starts on the left. Both sizes must
    # wrap after six cells; a separate case covers the Latin/digit boundary.
    stacked = page.evaluate("""async()=>{
      const {layoutText}=await import('/typography.js');
      const ns="http://www.w3.org/2000/svg",root=document.createElementNS(ns,"svg");
      [20,32,24].forEach((size,i)=>{
        const t=document.createElementNS(ns,"text");
        t.textContent=i===2?"春夏秋冬山川花鳥風月ABC 2026":"春夏秋冬山川空";
        t.setAttribute("font-size",String(size));
        t.setAttribute("x","10");
        t.setAttribute("data-run",JSON.stringify({box:i,line:i,width:160,height:size*(i===2?16.4:8),
          columns:1,gap:0,flowY:0,flowOffset:0,vertical:4,latin:"",ea:"",rise:0,spacing:0,align:0,
          reduction:0,wrap:true}));
        root.append(t);
      });
      layoutText(root,()=>{});
      return [...root.children].map(t=>[t.textContent,+t.getAttribute("x"),+t.getAttribute("y")]);
    }""")
    assert [t for t, _, _ in stacked] == ["春夏秋冬山川", "空"]*2 + ["春夏秋冬山川花鳥風月ABC ", "2026"], stacked
    for (_, x, y), (_, xx, yy) in zip(stacked[::2], stacked[1::2]):
        assert 10 < x < 42 and xx > x and yy == y, stacked
    # CT-126. 113px per band. Six CJK cells (120px) only fit with
    # punctuation spacing, while an uninterrupted sequence must wrap.
    compact = page.evaluate("""async()=>{
      const {layoutText}=await import('/typography.js');
      const ns="http://www.w3.org/2000/svg",root=document.createElementNS(ns,"svg");
      ["春夏。秋冬山","春夏秋冬山川"].forEach((value,i)=>{
        const t=document.createElementNS(ns,"text");
        t.textContent=value;
        t.setAttribute("font-size","20");
        t.setAttribute("data-run",JSON.stringify({box:i,line:i,width:30,height:246,columns:2,
          gap:20,flowY:10,flowOffset:0,vertical:1,latin:"",ea:"",rise:0,spacing:0,align:0,
          reduction:0,wrap:true}));
        root.append(t);
      });
      layoutText(root,()=>{});
      return [...root.children].map(t=>[t.textContent,+t.getAttribute("y")]);
    }""")
    assert compact == [["春夏。秋冬山", 10], ["春夏秋冬山", 10], ["川", 143]], compact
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
            if mode == "wordArtVert":
                assert d[1] > a[1]+50, items
            else:
                assert d[1] < a[1]-50, items
        start = 3 if mode == "vert270" else 2
        assert abs(a[start]-d[start]) < 3, items
    page.locator("#next").click()
    expect(page.locator("#slide")).to_have_attribute("data-page", "2")
    svg.screenshot(path=out/"bands.png")
    rows = svg.locator("text").evaluate_all("""els=>els.map(t=>[
      t.textContent,+t.getAttribute("x"),+t.getAttribute("y")])""")
    for n in (1, 2, 3):
        group = [(text, x, y) for text, x, y in rows if (n-1)*384 <= x < n*384]
        assert "".join(t for t, _, _ in group) == sample, group
        ys = sorted(set(y for _, _, y in group))
        assert len(ys) == n, group
        for j, y in enumerate(ys):
            assert abs(y-55*4/3-j*315/n) < .1, group
            xs = [x for _, x, v in group if v == y]
            assert xs[0] == group[0][1] and all(a>b for a,b in zip(xs,xs[1:])), group
    browser.close()
