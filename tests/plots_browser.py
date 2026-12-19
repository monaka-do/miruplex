"""CT-142, CT-147. Compare four native chart projections and the underlying quantities."""
from io import BytesIO
import os
from pathlib import Path
import re

from lxml import etree
from playwright.sync_api import expect, sync_playwright
from pptx import Presentation
from pptx.chart.data import BubbleChartData, CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE as Type, XL_LEGEND_POSITION as Legend
from pptx.oxml.ns import qn
from pptx.util import Pt


def categories(labels, rows):
    data = CategoryChartData()
    data.categories = labels
    for name, values in rows:
        data.add_series(name, values)
    return data


def fixture():
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    slide = deck.slides.add_slide(deck.slide_layouts[6])

    def plot(kind, col, row, data):
        return slide.shapes.add_chart(kind, Pt(24 + col*465), Pt(20 + row*256),
                                      Pt(438), Pt(232), data).chart

    pie = plot(Type.PIE, 0, 0, categories("ABCD", [("Income", (35, 27, 21, 17))]))
    chart = pie._chartSpace.xpath("c:chart")[0]
    area = chart.find(qn("c:plotArea"))
    area.find(qn("c:pieChart")).tag = qn("c:pie3DChart")
    view = etree.Element(qn("c:view3D"))
    chart.insert(chart.index(area), view)
    for tag, value in [("rotX", "30"), ("rotY", "40"), ("rAngAx", "0")]:
        etree.SubElement(view, qn("c:"+tag), val=value)
    plot(Type.RADAR_FILLED, 1, 0, categories(["Time", "Cost", "Scale", "Risk", "Quality"],
         [("A", (4, 3, 4, 2, 5)), ("B", (2, 5, 2, 4, 3))]))
    data = BubbleChartData()
    series = data.add_series("R")
    for point in POINTS:
        series.add_data_point(*point)
    bubble = plot(Type.BUBBLE, 0, 1, data)
    bubble.has_legend = True
    chart = plot(Type.AREA_STACKED_100, 1, 1,
                 categories(["Q1", "Q2", "Q3", "Q4"], [("X", (1, 3, 4, 2)), ("Y", (4, 3, 1, 4))]))
    chart.value_axis.tick_labels.number_format = "0%"
    # CT-147. Same data and scale, opposite sides for the legend.
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for row, position in enumerate((Legend.LEFT, Legend.RIGHT)):
        chart = slide.shapes.add_chart(Type.COLUMN_CLUSTERED, Pt(40), Pt(24 + row*260),
                                       Pt(880), Pt(220), categories(["Q1", "Q2", "Q3"], SERIES)).chart
        chart.has_legend = True
        chart.legend.position = position
        # python-pptx may omit the default right position.
        legend = chart._chartSpace.xpath(".//c:legend")[0]
        if position == Legend.RIGHT:
            pos = legend.find(qn("c:legendPos"))
            if pos is None:
                pos = etree.Element(qn("c:legendPos"))
                legend.insert(0, pos)
            pos.set("val", "r")
        chart.value_axis.minimum_scale = 0
        chart.value_axis.maximum_scale = 100
        chart.value_axis.major_unit = 20
        for series, color in zip(chart.series, COLORS):
            series.format.fill.solid()
            series.format.fill.fore_color.rgb = RGBColor.from_string(color)
    stream = BytesIO()
    deck.save(stream)
    return stream.getvalue()


SERIES = [("MWM WORLDWIDE MANUFACTURING", (20, 80, 45)), ("WESTERN WORKSHOP MONITORING", (55, 30, 90))]
COLORS = ["245F94", "CA551B"]


def check_legends(svg):
    boxes = svg.locator("text,rect,line").evaluate_all("""els => els.map(e => {
        const b = e.getBBox();
        return [e.textContent, e.tagName, b.x, b.y, b.x+b.width, b.y+b.height, e.getAttribute("fill")];
    })""")
    for row in range(2):
        group = [b for b in boxes if row*360 < b[3] < (row+1)*360]
        ticks = [b for b in group if b[0].isdigit()]
        assert {t[0] for t in ticks} == {"0", "20", "40", "60", "80", "100"}
        names = [b for b in group if b[0] in {name for name, _ in SERIES}]
        assert [b[0] for b in sorted(names, key=lambda b: b[3])] == [s[0] for s in SERIES]
        for name in names:
            assert 40*4/3 <= name[2] < name[4] <= 920*4/3, name
            for tick in ticks:
                assert (name[4]+2 <= tick[2] or tick[4]+2 <= name[2] or
                        name[5] <= tick[3] or tick[5] <= name[3]), (name, tick)
            if row:
                assert name[2] >= (40 + 880*.75)*4/3, name
        marks = sorted((b for b in group if b[1] == "rect" and b[4]-b[2] < 30), key=lambda b: b[3])
        assert [b[6].upper() for b in marks] == ["#" + color for color in COLORS]
        # Reconstruct each column from the actual value-axis span, in category order.
        grid = [b[3] for b in group if b[1] == "line" and b[4]-b[2] > 200]
        bars = sorted((b for b in group if b[1] == "rect" and b[4]-b[2] > 30), key=lambda b: b[2])
        assert len(bars) == 6
        for i, bar in enumerate(bars):
            assert bar[6].upper() == "#" + COLORS[i % 2]
            value = 100 * (bar[5] - bar[3]) / (max(grid) - min(grid))
            assert abs(value - SERIES[i % 2][1][i // 2]) < .001


POINTS = [(1, 2, 3), (3, 4, 6), (5, 1, 9), (6, 5, 12)]
out = Path(__file__).resolve().parents[1] / "target/plots"
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="plots.pptx",
        mimeType="application/octet-stream", buffer=fixture()))
    expect(page.locator("#slide")).to_have_attribute("data-page", "1")
    svg = page.locator("#slide svg")
    expect(svg).to_contain_text("Income")
    expect(svg).to_contain_text("100%")
    expect(svg.locator("feDropShadow")).to_have_count(2)
    expect(svg.locator("text").filter(has_text=re.compile("^R$"))).to_have_count(2)
    svg.screenshot(path=out/"plots.png")
    paths = svg.locator("path").evaluate_all("""els => els.map(p => {
        const b = p.getBBox(); return [p.getAttribute('d'), b.x, b.y, b.width, b.height]
    })""")
    # Only narrow outer wall facets are visible on an unexploded pie.
    walls = [w for d,x,y,w,h in paths if x<620 and y<340 and d.count("L")==3]
    assert len(walls)>20 and max(walls)<16, (len(walls), max(walls, default=0))
    axes = sorted((x,y,w,h) for d,x,y,w,h in paths if y>355 and d.count("M")==2)
    assert len(axes)==2, axes
    left, top, width, height = axes[0]
    assert sum(1 for _,x,y,w,h in paths if y>355 and w==0 and 0<h<10)==9
    circles = svg.locator("ellipse").evaluate_all("""els=>els.map(e=>
        ['cx','cy','rx'].map(k=>+e.getAttribute(k)))""")
    bubbles = sorted(c for c in circles if c[0] < left+width)
    assert len(bubbles)==4 and len(circles)==5, circles
    for (u,v,r), (x,y,size) in zip(bubbles, POINTS):
        assert abs((u-left)/width-x/8)<.001 and abs((v-top)/height-(1-y/6))<.001
        assert abs((r/bubbles[-1][2])**2-size/12)<.001
    # The normalized area bands must share the same boundary in both directions.
    bands = [[float(k) for k in re.findall(r"-?[0-9.]+", d)][1::2]
             for d,x,y,w,h in paths if x>645 and y>355 and d.count("L")==8]
    low, high = bands
    assert low[1:5] == high[5:][::-1]
    assert high[1:5] == [high[1]]*4
    for y, fraction in zip(low[1:5], [.2, .5, .8, 1/3]):
        assert abs((low[0]-y)/(low[0]-high[1])-fraction)<.001
    page.locator("#next").click()
    expect(page.locator("#slide")).to_have_attribute("data-page", "2")
    svg.screenshot(path=out/"legend.png")
    check_legends(svg)
    browser.close()
    print("CT-142/147 plot geometry, side legends, tick bounds, series order and values")
