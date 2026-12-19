"""CT-128. Vertical kana advances, punctuation and column transitions."""
from io import BytesIO
import os
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Pt

from playwright.sync_api import expect, sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page()
    page.goto("http://127.0.0.1:4173/")
    rows = page.evaluate("""async()=>{
      const {layoutText}=await import('/typography.js');
      const make=name=>document.createElementNS("http://www.w3.org/2000/svg",name);
      function layout(value,columns,extent,spacing=0){
        const root=make("svg"), gap=15;
        for(const part of [value].flat()){
          const t=make("text");
          root.append(t);
          t.textContent=part;
          t.setAttribute("font-size","20");
          t.setAttribute("data-run",JSON.stringify({box:1,line:1,width:30,columns,gap,
            height:columns*extent+(columns-1)*gap,flowY:10,flowOffset:0,vertical:1,
            latin:"",ea:"Noto Sans CJK JP",rise:0,spacing,align:0,reduction:0,wrap:true}));
        }
        layoutText(root,()=>{});
        return [...root.children].map(el=>[el.textContent,+el.getAttribute("y"),
          +el.getAttribute("textLength")]);
      }
      return [
        layout("へ".repeat(13),3,100),
        layout("へ".repeat(7),2,100,1),
        layout("山川へ森。",2,84),
        layout("山川へ。森",2,88),
        layout("山川へ。森",2,94),
        layout(["山川へ","。","森"],2,88),
        layout(["山川へ森","。"],2,84),
      ];
    }""")
    # A narrow kana fits six per band. Explicit letter spacing keeps the grid.
    assert rows[0] == [["へ"*6, 10, 0], ["へ"*6, 125, 0], ["へ", 240, 0]], rows
    assert rows[1] == [["へ"*4, 10, 0], ["へ"*3, 125, 0]], rows
    # A trailing stop can tighten with its row. An internal stop still
    # needs separation from the next character, unless the band is wide.
    assert rows[2] == [["山川へ森。", 10, 84]], rows
    assert rows[3] == [["山川へ。", 10, 0], ["森", 113, 0]], rows
    assert rows[4] == [["山川へ。森", 10, 0]], rows
    assert [r[0] for r in rows[5]] == ["山川へ", "。", "森"], rows
    assert rows[5][0][1] == 10 < rows[5][1][1] < 98 and rows[5][2][1] == 113, rows
    assert len(rows[6]) == 2 and abs(sum(r[2] for r in rows[6])-84) < .01, rows
    # Compare the same paragraph with and without a separately coloured stop.
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(480), Pt(280)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i, label in enumerate(["同じ書式", "句点の色を変更"]):
        x = Pt(50+220*i)
        title = slide.shapes.add_textbox(x, Pt(15), Pt(185), Pt(32))
        title.text = label
        title.text_frame.paragraphs[0].runs[0].font.size = Pt(18)
        frame = slide.shapes.add_textbox(x, Pt(60), Pt(100), Pt(191)).text_frame
        frame.word_wrap = True
        frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
        frame._txBody.bodyPr.attrib.update(dict(vert="eaVert", numCol="2", spcCol=str(Pt(15))))
        for part in (["山川へ", "。", "森"] if i else ["山川へ。森"]):
            run = frame.paragraphs[0].add_run()
            run.text = part
            run.font.size = Pt(20)
            run.font.color.rgb = RGBColor.from_string("E3482D" if part == "。" else "106B92")
    data = BytesIO()
    deck.save(data)
    page.locator("#file").set_input_files(dict(name="columns.pptx",
        mimeType="application/octet-stream", buffer=data.getvalue()))
    svg = page.locator("#slide svg")
    expect(svg).to_be_visible()
    out = Path(__file__).resolve().parents[1]/"target/vertical"
    out.mkdir(parents=True, exist_ok=True)
    svg.screenshot(path=out/"punctuation.png")
    lines = svg.locator("text").evaluate_all("""els=>els.filter(t=>t.style.writingMode)
        .map(t=>[t.textContent, +t.getAttribute('x'), +t.getAttribute('y')])""")
    for i in range(2):
        cols = {}
        for text, x, _ in lines:
            if i*290 < x < (i+1)*290:
                cols[x] = cols.get(x, "") + text
        assert list(cols.values()) == ["山川へ。", "森"], lines
    browser.close()
