"""CT-94..101: synthetic deck; no user slides or external assets."""
from io import BytesIO
from pathlib import Path
import os
from lxml import etree as ET
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE as Chart
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches

deck = Presentation()
deck.slide_width, deck.slide_height = Inches(12), Inches(6.75)
slide = deck.slides.add_slide(deck.slide_layouts[6])
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

def box(*args):
    return tuple(map(Inches, args))

for kind, bounds in [(MSO_SHAPE.ROUNDED_RECTANGULAR_CALLOUT, (7.5,4,2.4,1.3)),
                     (MSO_SHAPE.DOWN_ARROW, (10.5,4,.7,1.6))]:
    shape = slide.shapes.add_shape(kind, *box(*bounds))
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string("126660")

for i, kind in enumerate([Chart.COLUMN_CLUSTERED, Chart.BAR_CLUSTERED, Chart.LINE]):
    data = CategoryChartData()
    data.categories = ["First", "Next", "Last"]
    data.add_series("Not a legend", [1200, 900, 600])
    chart = slide.shapes.add_chart(kind, *box(.4+6*(i%2), .25+3.35*(i//2),5.2,2.9), data).chart
    chart.has_legend = False
    plot = chart._chartSpace.find(".//"+C+"plotArea")
    axis = plot.find(C+"valAx")
    axis.find(C+"delete").attrib.clear()
    ET.SubElement(axis.find(C+"scaling"), C+"min", val="0")
    if i == 1:
        plot.find(C+"catAx/"+C+"scaling/"+C+"orientation").set("val","maxMin")
    if i < 2:
        labels = chart.plots[0]
        labels.has_data_labels = True
        labels.data_labels.show_value = True
        labels.data_labels.number_format = "#,##0"
        for point, color in [(0,"007567"),(2,"BD4509")]:
            fill = chart.series[0].points[point].format.fill
            fill.solid()
            fill.fore_color.rgb = RGBColor.from_string(color)
    else:
        labels = ET.SubElement(plot.find(".//"+C+"ser"), C+"dLbls")
        entry = ET.SubElement(labels,C+"dLbl")
        ET.SubElement(entry,C+"idx",val="1")
        rich = ET.SubElement(ET.SubElement(entry,C+"tx"), C+"rich")
        run = ET.SubElement(ET.SubElement(rich,A+"p"),A+"r")
        ET.SubElement(run,A+"t").text = "Goal 40%"
        ET.SubElement(labels,C+"showVal",val="0")

stream=BytesIO()
deck.save(stream)
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page=browser.new_page(viewport={"width":1440,"height":1000})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="styles.pptx",
        mimeType="application/octet-stream",buffer=stream.getvalue()))
    svg=page.locator("#slide svg")
    expect(svg).to_contain_text("Goal 40%")
    expect(svg).not_to_contain_text("Not a legend")
    expect(svg.get_by_text("1,200",exact=True)).to_have_count(2)
    expect(svg.locator('path[fill="#126660"]')).to_have_count(2)
    def bar(color):
        return svg.locator(f'rect[fill="#{color}"]').evaluate_all(
            "rs=>rs.map(r=>r.getBBox()).filter(b=>b.width>b.height).map(b=>b.y)")
    assert len(bar("007567")) == len(bar("BD4509")) == 1
    assert bar("007567")[0] < bar("BD4509")[0]
    svg.screenshot(path=Path(__file__).resolve().parents[1]/"target/evidence/screenshots/point-styles.png")
    browser.close()
