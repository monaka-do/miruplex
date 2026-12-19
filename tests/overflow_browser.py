"""CT-122. Horizontal overflow uses all columns, retaining every text row."""
from io import BytesIO
import os
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Inches, Pt

deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[6])


def columns(y, cols, height, rtl=False):
    frame = slide.shapes.add_textbox(Inches(.5), Inches(y), Inches(8), Pt(height)).text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame._txBody.bodyPr.attrib.update({"numCol": str(cols), "rtlCol": str(int(rtl)), "spcCol": "228600"})
    return frame


# Automatic wrapping across runs. Sixteen 20 px CJK characters per line
# would fit even with a wide font; read the actual row count at runtime.
frame = columns(.5, 2, 26)
words = "春夏秋冬山川草木青空大地海風夕空朝日" * 8
for part in (words[:60], words[60:]):
    run = frame.paragraphs[0].add_run()
    run.text = part
    run.font.size = Pt(15)

# Eight rows overflow three short columns in reverse order.
frame = columns(3.5, 3, 26, rtl=True)
for i in range(8):
    p = frame.add_paragraph() if i else frame.paragraphs[0]
    p.text = "段" + str(i)
    p.font.size = Pt(15)

# A taller frame holds all the text; do not spread short content.
frame = columns(5.5, 2, 90)
for i in range(3):
    p = frame.add_paragraph() if i else frame.paragraphs[0]
    p.text = "短文" + str(i)
    p.font.size = Pt(15)

data = BytesIO()
deck.save(data)
out = Path(__file__).resolve().parents[1]/"target/overflow"
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1100})
    page.goto("http://127.0.0.1:4173/")
    # Unit test with direct SVG input, independent of the PPTX importer.
    rows = page.evaluate("""async()=>{
      const {layoutText}=await import('/typography.js');
      const ns='http://www.w3.org/2000/svg',root=document.createElementNS(ns,'svg');
      for(let i=0;i<9;i++){
        const t=document.createElementNS(ns,'text');
        t.textContent=String(i);
        t.setAttribute('font-size','20');
        t.setAttribute('y',20+24*i);
        t.setAttribute('data-run',JSON.stringify({box:0,line:i,width:220,height:28,columns:2,gap:20,
          latin:'',ea:'',rise:0,spacing:0,align:0,reduction:0,wrap:true}));
        root.append(t);
      }
      layoutText(root,()=>{});
      return [...root.children].map(t=>[+t.getAttribute('x'),Math.round(+t.getAttribute('y'))]);
    }""")
    assert rows == [[(i//5)*120, 20+24*(i%5)] for i in range(9)], rows
    page.locator("#file").set_input_files(dict(name="overflow.pptx",
        mimeType="application/octet-stream", buffer=data.getvalue()))
    svg = page.locator("#slide svg")
    expect(svg).to_be_visible()
    svg.screenshot(path=out/"overflow.png")
    rows = svg.locator("text").evaluate_all("""ts=>ts.map(t=>
      [t.textContent,+t.getAttribute('x'),+t.getAttribute('y')])""")
    assert "".join(t for t, x, y in rows[:-11]) == words
    left = sorted(set(round(y) for _, x, y in rows[:-11] if x < 440))
    right = sorted(set(round(y) for _, x, y in rows[:-11] if x >= 440))
    assert len(left) >= 3 and 0 <= len(left)-len(right) <= 1 and left[:len(right)] == right, (left, right)
    for i, (t, x, y) in enumerate(rows[-11:-3]):
        assert t == "段"+str(i)
        assert abs(x-(48+264*(2-i//3))) < .1 and abs(y-(336+20.6+24*(i%3))) < .1, (i, x, y)
    for i, (t, x, y) in enumerate(rows[-3:]):
        assert t == "短文"+str(i) and abs(x-48) < .1 and abs(y-(528+20.6+24*i)) < .1
    browser.close()
    print("CT-122 wrapped overflow, RTL and ordinary columns passed")
