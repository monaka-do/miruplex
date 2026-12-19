"""CT-130..132, CT-134..136. Verify geometry and ratios in the published browser SVG."""
from io import BytesIO
import os
from pathlib import Path
import re

from lxml import etree
from playwright.sync_api import expect, sync_playwright
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor
from pptx.util import Pt

out = Path(__file__).resolve().parents[1] / "target/challenge"
out.mkdir(parents=True, exist_ok=True)
deck = Presentation()
deck.slide_width, deck.slide_height = Pt(900), Pt(480)
slide = deck.slides.add_slide(deck.slide_layouts[6])
names = ["mathNotEqual", "leftRightUpArrow", "gear6", "pie", "frame",
         "flowChartPunchedTape", "wave", "curvedRightArrow", "teardrop", "rightArrowCallout"]
for i, name in enumerate(names):
    x, y = 22 + (i % 5)*112, 30 + (i // 5)*150
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(x), Pt(y), Pt(90), Pt(90))
    shape._element.spPr.prstGeom.set("prst", name)

for i, sweep in enumerate([21600000, -21600000]):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(128+192*i), Pt(339), Pt(96), Pt(96))
    props = shape._element.spPr
    props.replace(props.prstGeom, etree.fromstring(f"""
      <a:custGeom xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
        <a:pathLst><a:path w="100" h="100">
          <a:moveTo><a:pt x="100" y="50"/></a:moveTo>
          <a:arcTo wR="50" hR="50" stAng="0" swAng="{sweep}"/><a:close/>
        </a:path></a:pathLst>
      </a:custGeom>"""))

data = CategoryChartData()
data.categories = ["A", "B", "C", "D"]
data.add_series("Blue", [1, 3, 6, 2])
data.add_series("Orange", [3, 3, 2, 8])
chart = slide.shapes.add_chart(XL_CHART_TYPE.AREA_STACKED_100, Pt(592), Pt(48), Pt(286), Pt(375), data)
chart.chart.value_axis.tick_labels.number_format = "0%"
slide = deck.slides.add_slide(deck.slide_layouts[6])
shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(48), Pt(131), Pt(220), Pt(220))
shape.fill.solid()
shape.fill.fore_color.rgb = RGBColor.from_string("003366")
props = shape._element.spPr
props.replace(props.prstGeom, etree.fromstring("""
  <a:custGeom xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
    <a:pathLst><a:path w="100" h="100" fill="lighten">
      <a:moveTo><a:pt x="50" y="0"/></a:moveTo>
      <a:lnTo><a:pt x="100" y="100"/></a:lnTo>
      <a:lnTo><a:pt x="0" y="100"/></a:lnTo><a:close/>
    </a:path></a:pathLst>
  </a:custGeom>"""))
radar = slide.shapes.add_chart(XL_CHART_TYPE.RADAR_FILLED, Pt(350), Pt(38), Pt(506), Pt(405), data)
radar.chart.has_legend = False
radar.chart.has_title = True
radar.chart.chart_title.text_frame.text = "Survey"
for series, color in zip(radar.chart.series, ["227766", "EC8655"]):
    series.format.fill.solid()
    series.format.fill.fore_color.rgb = RGBColor.from_string(color)
source = BytesIO()
deck.save(source)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="drawing.pptx",
        mimeType="application/octet-stream", buffer=source.getvalue()))
    expect(page.locator("#slide")).to_have_attribute("data-page", "1")
    expect(page.locator("#status")).not_to_contain_text("省略")
    svg = page.locator("#slide svg")
    expect(svg).to_contain_text("100%")
    svg.screenshot(path=out/"drawing.png")
    paths = svg.locator("path").evaluate_all("""els => els.map(p => {
      const r = p.getBoundingClientRect(), s = p.ownerSVGElement.getBoundingClientRect();
      return [p.getAttribute('d'), (r.x + r.width/2 - s.x)*900/s.width,
              (r.y + r.height/2 - s.y)*480/s.height, r.width*900/s.width, r.height*480/s.height];
    })""")
    for i, name in enumerate(names):
        cx, cy = 67 + (i % 5)*112, 75 + (i // 5)*150
        assert any(abs(x-cx)<25 and abs(y-cy)<25 and w>40 and h>40
                   for _, x, y, w, h in paths), name
    circles = [d for d, x, y, w, h in paths if x<550 and y>320 and 94<w<98 and 94<h<98]
    assert len(circles) == 2 and all(d.count("A")==2 for d in circles)
    # Upper and lower boundaries share a vertex at each category.
    bands = [[float(v) for v in re.findall(r"-?[0-9.]+", d)][1::2]
             for d,x,y,w,h in paths if x>590 and d.count("L")==8]
    assert len(bands)==2, bands
    lower, upper = bands
    bottom, top = lower[0], upper[1]
    assert bottom>top and upper[1:5]==[top]*4
    assert lower[1:5]==upper[5:][::-1]
    for edge, ratio in zip(lower[1:5], [.25,.50,.75,.20]):
        assert abs((bottom-edge)/(bottom-top)-ratio)<.001
    page.locator("#next").click()
    expect(page.locator("#slide")).to_have_attribute("data-page", "2")
    expect(svg).to_contain_text("Survey")
    expect(svg).not_to_contain_text("Orange")
    svg.screenshot(path=out/"radar.png")
    colors = svg.locator("path").evaluate_all("els=>els.map(el=>el.getAttribute('fill')?.toUpperCase())")
    assert {"#6685A3", "#227766", "#EC8655"}.issubset(colors), colors
    browser.close()
