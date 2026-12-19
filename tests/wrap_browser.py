"""CT-114/117. Preserve words and decimal numbers across a change of run style."""
from io import BytesIO
import os
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

deck = Presentation()
slide = deck.slides.add_slide(deck.slide_layouts[6])


def sample(x, y, parts, width=180):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), int(width*9525), Inches(1.5)).text_frame
    box.margin_left = box.margin_right = 0
    box.word_wrap = True
    for i, text in enumerate(parts):
        run = box.paragraphs[0].add_run()
        run.text = text
        run.font.size = Pt(15)
        run.font.name = "Liberation Mono"
        run.font.color.rgb = RGBColor.from_string("174A80" if i%2==0 else "A73815")


samples = [
    ["Display: ", "inter", "national"],
    ["Balance: 1,", "234", ".50"],
    ["ABCD ", "ABCDEFGH", "IJKL"],
    ["0123456789ABCDEFGHIJ"],
    ["日本語と English words 123.45"],
    ["語one two test"],
]
for i, parts in enumerate(samples):
    sample(.5+3*(i%3), 1+2*(i//3), parts, 150 if i==5 else 180)

data = BytesIO()
deck.save(data)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1100})
    page.goto("http://127.0.0.1:4173/")
    # Unit check independent of the PPTX reader. A decimal separator can
    # occupy its own run, and must travel with both sides of the number.
    def layout(parts):
        return page.evaluate("""async parts=>{
      const {layoutText}=await import('/typography.js');
      const ns='http://www.w3.org/2000/svg', root=document.createElementNS(ns,'svg');
      for(const part of parts){
        const t=document.createElementNS(ns,'text');
        t.textContent=part;
        t.setAttribute('font-size','20');
        t.setAttribute('data-run',JSON.stringify({line:0,box:0,width:150,height:200,
          latin:'Liberation Mono',ea:'',rise:0,spacing:0,align:0,gap:0,columns:1,reduction:0,wrap:true}));
        root.append(t);
      }
      layoutText(root,()=>{});
      return [...root.children].map(t=>[t.textContent,Number(t.getAttribute('y'))]);
    }""", parts)

    assert layout(["Invoice: 123", ".", "4567"]) == [["Invoice: ", 0], ["123", 24], [".", 24], ["4567", 24]]
    assert layout(["ABCDEF123456 123456ABCDEF"]) == [["ABCDEF123456 ", 0], ["123456ABCDEF", 24]]
    assert layout(["ABCDEF123456", " ", "123456ABCDEF"]) == [
        ["ABCDEF123456", 0], [" ", 0], ["123456ABCDEF", 24]]
    # CT-117. The final word fits after a small adjustment to single
    # spaces. Double spaces and all-Latin paragraphs retain their gaps.
    assert layout(["語one two test"]) == [["語one two test", 0]]
    assert layout(["語one two ", "test"]) == [["語one two ", 0], ["test", 0]]
    assert layout(["語one  two xyz"]) == [["語one  two ", 0], ["xyz", 24]]
    assert layout(["語one ", " two xyz"]) == [["語one ", 0], [" two ", 0], ["xyz", 24]]
    assert layout(["語one ", " ", "two xyz"]) == [
        ["語one ", 0], [" ", 0], ["two ", 0], ["xyz", 24]]
    assert layout(["語one two tests"]) == [["語one two ", 0], ["tests", 24]]
    assert layout(["ABone two test"]) == [["ABone two ", 0], ["test", 24]]
    # CT-145. The final Japanese stop can use a half-cell only if the
    # column permits hanging and there is space in the gutter. A colour
    # boundary before the stop must not affect the line break.
    def columns(parts, hanging=True, gap=24, extent=44, ea="MS PGothic"):
        return page.evaluate("""async ({parts,hanging,gap,extent,ea})=>{
          const {layoutText}=await import('/typography.js');
          const ns='http://www.w3.org/2000/svg', root=document.createElementNS(ns,'svg');
          for(const value of parts){
            const t=document.createElementNS(ns,'text');
            t.textContent=value;
            t.setAttribute('font-size','20');
            t.setAttribute('y','24');
            t.setAttribute('fill',root.children.length?'#AC423B':'#106B92');
            t.setAttribute('data-run',JSON.stringify({line:0,box:0,width:extent*2+gap,height:240,
              latin:'Liberation Mono',ea,rise:0,spacing:0,align:0,gap,columns:2,
              reduction:0,wrap:true,hanging}));
            root.append(t);
          }
          layoutText(root,()=>{});
          document.body.append(root);
          const lines=new Map();
          for(const t of root.children){
            const y=+t.getAttribute('y');
            const end=+t.getAttribute('x')+t.getComputedTextLength();
            if(end>extent+gap/2+.5)throw Error("text entered adjacent column");
            lines.set(y,(lines.get(y)||"")+t.textContent);
          }
          root.remove();
          return [...lines.values()];
        }""", dict(parts=parts, hanging=hanging, gap=gap, extent=extent, ea=ea))

    for parts in [["春秋。"], ["春秋", "。"]]:
        assert columns(parts) == ["春秋。"]
        assert columns(parts, hanging=False) == ["春秋", "。"]
        assert columns(parts, gap=4) == ["春秋", "。"]
        # A full-width stop in a 20px font may hang by 5px but not 8px.
        assert columns(parts, extent=52, ea="ＭＳ ゴシック") == ["春秋", "。"]
        assert columns(parts, extent=56, ea="ＭＳ ゴシック") == ["春秋。"]
    address = "https://demo.invalid/map/list"
    lines = columns(["地図 " + address + " 案内"], extent=144)
    assert lines[0] == "地図 " and "".join(lines[1:]) == address + " 案内", lines
    assert columns(["地図 ABC"], extent=144) == ["地図 ABC"]
    page.locator("#file").set_input_files(dict(name="wrap.pptx",
        mimeType="application/octet-stream", buffer=data.getvalue()))
    svg = page.locator("#slide svg")
    expect(svg).to_be_visible()
    output = Path(__file__).resolve().parents[1]/"target/wrap"
    output.mkdir(parents=True, exist_ok=True)
    svg.screenshot(path=output/"wrap.png")
    nodes = svg.locator("text").evaluate_all("""els=>els.map(e=>({
      value:e.textContent, x:+e.getAttribute('x'), y:+e.getAttribute('y'), w:e.getComputedTextLength()
    }))""")
    for i, parts in enumerate(samples):
        x, y = 48+288*(i%3), 96+192*(i//3)
        lines = {}
        for n in nodes:
            if x-.01<=n["x"]<x+240 and y<=n["y"]<y+144:
                assert n["x"]+n["w"]<=x+181, n
                lines.setdefault(n["y"], []).append(n["value"])
        rows = ["".join(row) for row in lines.values()]
        assert "".join(rows) == "".join(parts), rows
        if i == 5:
            assert rows == parts
            line = next(n for n in nodes if n["value"] == parts[0])
            assert abs(line["w"]-150) < .25
            continue
        assert len(rows) >= 2
        if i < 3:
            assert rows[-1] == ["international", "1,234.50", "ABCDEFGHIJKL"][i], rows
        if i == 4:
            assert all(any(token in row for row in rows) for token in ["English", "words", "123.45"]), rows
    browser.close()
    print("CT-114/117 words, numbers, split runs and long tokens passed")
