"""Synthetic Office theme, negative values and paragraph flow (CT-87..90)."""
from io import BytesIO
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.util import Inches, Pt

out = Path(__file__).resolve().parents[1]/"target/evidence/screenshots"
deck = Presentation()
deck.slide_width, deck.slide_height = Inches(12), Inches(6.75)
slide = deck.slides.add_slide(deck.slide_layouts[6])

def box(*args):
    return tuple(Inches(x) for x in args)

for i, kind in enumerate([XL_CHART_TYPE.COLUMN_CLUSTERED, XL_CHART_TYPE.AREA_STACKED]):
    data = CategoryChartData()
    data.categories = ["Apr", "May", "Jun", "Jul"]
    data.add_series("North", [8, 19, 13, 10])
    data.add_series("South", [12, -5 if not i else 7, 5, 9])
    chart = slide.shapes.add_chart(kind, *box(.25+5.85*i,.1,5.6,3.4),data).chart
    chart.has_title = chart.has_legend = True
    chart.chart_title.text_frame.text = ["Quarterly change","Combined volume"][i]
    chart.legend.position = XL_LEGEND_POSITION.BOTTOM

for i in range(2):
    frame = slide.shapes.add_textbox(*box(.35+5.8*i,4.05,5.45,1.66)).text_frame
    frame.word_wrap = True
    frame.margin_top = frame.margin_bottom = Pt(0)
    props = frame._txBody.bodyPr
    props.set("numCol","2")
    props.set("spcCol","182880")
    props.set("rtlCol",str(i))
    for j in range(8):
        p = frame.add_paragraph() if j else frame.paragraphs[0]
        p.text = ("東" if not i else "西")+str(j+1)+"  計測結果"
        p.font.size = Pt(22)
source = BytesIO()
deck.save(source)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width":1440,"height":1100})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="flow.pptx",
        mimeType="application/octet-stream",buffer=source.getvalue()))
    svg = page.locator("#slide svg")
    expect(svg).to_contain_text("Quarterly change")
    expect(svg).to_contain_text("-10")
    expect(svg).to_contain_text("25")
    colors = svg.locator("path").evaluate_all("ps=>ps.map(p=>p.getAttribute('fill').toLowerCase())")
    assert "#4f81bd" in colors and "#c0504d" in colors, colors
    for prefix, direction in [("東",1),("西",-1)]:
        lines = svg.locator("text").evaluate_all("""(ts,prefix)=>ts.filter(t=>t.textContent.startsWith(prefix))
            .map(t=>[t.textContent,+t.getAttribute("x"),+t.getAttribute("y")])""",prefix)
        assert [v[0] for v in lines] == [prefix+str(j+1)+"  計測結果" for j in range(8)], lines
        for j in range(4):
            assert abs(lines[j+4][2]-lines[j][2]) < .1, lines
            assert abs((lines[j+4][1]-lines[j][1])*direction-261.6)<.1, lines
    svg.screenshot(path=out/"chart-columns.png")
    browser.close()
