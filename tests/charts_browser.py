"""Generate native charts in memory, inspect the live SVG and record Chromium."""
from copy import deepcopy
from io import BytesIO
import os
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as xml
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE as Type
from pptx.util import Inches, Pt

out = Path(__file__).resolve().parents[1] / "evidence/screenshots"
deck = Presentation()
deck.slide_width, deck.slide_height = Inches(13+1/3), Inches(7.5)
blue, orange = "2859D9", "DE5A2B"
rgb = RGBColor.from_string


def label(slide, y, text, size, color):
    frame = slide.shapes.add_textbox(*map(Inches, (.7, y, 12, .65))).text_frame
    para = frame.paragraphs[0]
    para.font.size = Pt(size)
    para.font.color.rgb = rgb(color)
    run = para.add_run()
    run.text = text
    run.font.bold = size >= 14


def chart(kind, name, title, note, data):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    label(slide, .24, name, 14, blue)
    label(slide, .77, title, 30, "11264C")
    label(slide, 6.66, note + "      /      動作確認用の架空データ", 13, "40597E")
    c = slide.shapes.add_chart(kind, *map(Inches, (.8, 1.91, 11.55, 4.45)), data).chart
    c.has_legend = False
    for series, color in zip(c.series, (blue, orange)):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = rgb(color)
        series.format.line.color.rgb = rgb(color)


cat = CategoryChartData()
cat.categories = [f"{i}月" for i in range(1, 7)]
cat.add_series("実績（MWh）", [38, 59, 52, 78, 71, 94])
cat.add_series("計画（MWh）", [45, 51, 60, 70, 80, 90])
chart(Type.COLUMN_CLUSTERED, "01    /    GENERATION", "上半期の発電実績と計画",
      "棒は実績、折れ線は計画。両系列とも同じ目盛を使用", cat)
xy = XyChartData()
for title, pts in [("東地区", [(1, 13), (3, 18), (4, 32), (6, 41), (8, 53), (9, 64)]),
                   ("西地区", [(2, 22), (5, 42), (7, 60), (8, 72)])]:
    series = xy.add_series(title)
    for point in pts:
        series.add_data_point(*point)
chart(Type.XY_SCATTER, "02    /    SUNLIGHT", "日照時間と発電量の関係",
      "横軸は日照時間（時間）、縦軸は発電量（MWh）", xy)
area = CategoryChartData()
area.categories = [f"{i}時" for i in range(6, 20, 2)]
area.add_series("発電出力（MW）", [2, 21, 57, 84, 72, 39, 4])
chart(Type.AREA, "03    /    SOLAR OUTPUT", "太陽光発電の時間別出力",
      "正午に最大出力 84 MW を記録", area)

dual = CategoryChartData()
dual.categories = [f"{i}月" for i in range(1, 7)]
dual.add_series("発電量 MWh", [45, 60, 72, 86, 82, 100])
dual.add_series("自家消費率", [.80, .50, .64, .55, .7, .75])
chart(Type.COLUMN_CLUSTERED, "04    /    ENERGY USE", "発電量と自家消費率の推移",
      "2月の発電量は 60 MWh、自家消費率は 50%", dual)

raw = BytesIO()
deck.save(raw)
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def secondary_axis(root, broken):
    plot = root.find(".//" + C + "plotArea")
    left = plot.find(C + "valAx")
    top = deepcopy(plot.find(C + "catAx"))
    right = deepcopy(left)
    plot.append(top)
    plot.append(right)
    for axis, key, cross, pos in [(top, "901", "902", "t"), (right, "902", "901", "r")]:
        axis.find(C + "axId").set("val", key)
        axis.find(C + "crossAx").set("val", cross)
        axis.find(C + "axPos").set("val", pos)
        axis.find(C + "crosses").set("val", "max")
    top.find(C + "delete").set("val", "1")
    right.remove(right.find(C + "majorGridlines"))
    right.find(C + "axPos").addnext(xml.Element(C + "numFmt", formatCode="0%", sourceLinked="0"))
    for axis, maximum, step in [(left, "120", "30"), (right, "1", "0.25")]:
        scaling = axis.find(C + "scaling")
        xml.SubElement(scaling, C + "max", val=maximum)
        xml.SubElement(scaling, C + "min", val="0")
        xml.SubElement(axis, C + "majorUnit", val=step)
    refs = plot.find(C + "lineChart").findall(C + "axId")
    refs[0].set("val", "901")
    refs[1].set("val", "999" if broken else "902")


def fixture(broken=False):
    buf = BytesIO()
    with ZipFile(raw) as source, ZipFile(buf, "w", ZIP_DEFLATED) as dest:
        for path in source.namelist():
            data = source.read(path)
            if path in ("ppt/charts/chart1.xml", "ppt/charts/chart4.xml"):
                root = xml.fromstring(data)
                bars = root.find(".//" + C + "barChart")
                line = xml.Element(C + "lineChart")
                xml.SubElement(line, C + "grouping", val="standard")
                line.append(bars.findall(C + "ser")[1])
                for axis in bars.findall(C + "axId"):
                    line.append(deepcopy(axis))
                bars.addnext(line)
                if path.endswith("chart4.xml"):
                    secondary_axis(root, broken)
                data = xml.tostring(root)
            if broken and path == "ppt/charts/chart2.xml":
                root = xml.fromstring(data)
                point = root.find(".//" + C + "yVal//" + C + "pt")
                point.getparent().remove(point)
                data = xml.tostring(root)
            if broken and path == "ppt/charts/chart3.xml":
                root = xml.fromstring(data)
                plot = root.find(".//" + C + "plotArea")
                for axis in ("catAx", "valAx"):
                    plot.remove(plot.find(C + axis))
                area_chart = plot.find(C + "areaChart")
                for ref in area_chart.findall(C + "axId"):
                    area_chart.remove(ref)
                data = xml.tostring(root)
            dest.writestr(path, data)
    return buf.getvalue()


with sync_playwright() as pw:
    # CT-103: rasterize complete tiles in a fixed order for full-page VRT.
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"),
                                 args=["--disable-partial-raster", "--num-raster-threads=1"])
    page = browser.new_page(viewport={"width": 1280, "height": 880})
    page.goto("http://127.0.0.1:4173/")
    slide = page.locator("#slide")

    def load(broken=False):
        page.locator("#file").set_input_files({"name": "generation.pptx",
            "mimeType": "application/octet-stream", "buffer": fixture(broken)})
        expect(slide).to_have_attribute("data-page", "1")

    def shot(name):
        page.evaluate("""async () => {
            await document.fonts.ready;
            await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
        }""")
        page.screenshot(path=out/(name+".png"), full_page=True)

    if os.getenv("BASELINE08"):
        load(True)
        page.locator("#page").fill("3")
        page.locator("#page").press("Enter")
        expect(slide).to_have_attribute("data-page", "3")
        print("CT-39 previous build published area without axes")
        browser.close()
        raise SystemExit
    load()
    title = slide.get_by_text("上半期の発電実績と計画")
    styles = [title.get_attribute(a) for a in ("font-size", "fill", "font-weight")]
    delta = slide.evaluate("""el=> {
        const bars=[...el.querySelectorAll("rect")].filter(r=>!["none","#ffffff"].includes(r.getAttribute("fill").toLowerCase()));
        const dots=[...el.querySelectorAll("ellipse")];
        if (bars.length!==6 || dots.length!==6) throw Error("series lost");
        return Math.max(...bars.map((r,i)=>Math.abs(+r.getAttribute("x")
          + r.getAttribute("width")/2 - dots[i].getAttribute("cx"))))
    }""")
    print("CT-36 max center delta", delta, "CT-38 title", styles)
    if os.getenv("BASELINE"):
        page.locator("#next").click()
        expect(page.locator("#status")).to_contain_text("表示失敗")
        print("CT-37", page.locator("#status").inner_text())
        browser.close()
        raise SystemExit
    assert delta < 1e-6 and styles == ["40", "#11264C", "700"]
    expect(slide.locator('line[stroke="#DE5A2B"]')).to_have_count(5)
    shot("05-combo")
    page.locator("#next").click()
    expect(slide).to_have_attribute("data-page", "2")
    expect(slide.locator('ellipse[fill="#2859D9"]')).to_have_count(6)
    expect(slide.locator('ellipse[fill="#DE5A2B"]')).to_have_count(4)
    print("CT-37 scatter 6+4 points")
    shot("06-scatter")
    page.locator("#next").click()
    expect(slide).to_have_attribute("data-page", "3")
    path = slide.locator('path[fill="#2859D9"]').get_attribute("d")
    assert path.endswith(" Z") and path.count(" L ") == 8
    shot("07-area")
    page.locator("#next").click()
    expect(slide).to_have_attribute("data-page", "4")
    expect(slide).to_contain_text("発電量 MWh（左軸）")
    expect(slide).to_contain_text("自家消費率（右軸）")
    expect(slide).to_contain_text("100%")
    expect(slide).to_contain_text("75%")
    expect(slide).to_contain_text("120")
    error = slide.evaluate("""el => {
        const bars=el.querySelectorAll('rect[fill="#2859D9"]');
        const dots=el.querySelectorAll('ellipse[fill="#DE5A2B"]');
        const bottom=+bars[1].getAttribute('y') + +bars[1].getAttribute('height');
        const top=+Array.from(el.querySelectorAll('text')).find(e=>e.textContent==="120").getAttribute("y") - 18*0.32;
        const height=bottom-top;
        if (height<100 || bars.length!==6 || dots.length!==6) throw Error("series");
        return Math.max(Math.abs(+bars[1].getAttribute('height')/height-0.5),
            Math.abs((bottom-dots[1].getAttribute('cy'))/height-0.5),
            Math.abs((bottom-dots[0].getAttribute('cy'))/height-0.8))
    }""")
    assert error < 1e-6, error
    print("OK dual axes 60/120 and 50%/100%, normalized error", error)
    shot("08-dual")
    load(True)
    previous = slide.locator("svg").element_handle()
    page.locator("#next").click()
    expect(page.locator("#status")).to_contain_text("表示失敗")
    assert previous.evaluate("el=>el===document.querySelector('#slide svg')")
    print("OK area closed, incomplete scatter withheld")
    page.locator("#page").fill("3")
    page.locator("#page").press("Enter")
    expect(page.locator("#status")).to_contain_text("3枚目の表示失敗")
    assert previous.evaluate("el=>el===document.querySelector('#slide svg')")
    print("OK CT-39 area with missing axes withheld")
    page.locator("#page").fill("4")
    page.locator("#page").press("Enter")
    expect(page.locator("#status")).to_contain_text("4枚目の表示失敗")
    assert previous.evaluate("el=>el===document.querySelector('#slide svg')")
    print("OK missing secondary axis ID withheld")
    # A second, independent deck avoids renumbering the original negative controls.
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13+1/3), Inches(7.5)
    mixed = CategoryChartData()
    mixed.categories = ["東", "西", "南", "北"]
    mixed.add_series("発電量", [12, 19, 7, 15])
    mixed.add_series("調整量", [8, -5, 14, 10])
    chart(Type.COLUMN_STACKED, "05    /    BALANCE", "地域ごとの発電量と調整量",
          "西地区の調整量はマイナス5 MWh", mixed)
    ring = CategoryChartData()
    ring.categories = ["太陽光", "風力", "水力"]
    ring.add_series("電源構成", [45, 35, 20])
    chart(Type.DOUGHNUT, "06    /    MIX", "電源別の構成比", "単位はパーセント", ring)
    data = BytesIO()
    deck.save(data)
    page.locator("#file").set_input_files({"name": "mix.pptx",
        "mimeType": "application/octet-stream", "buffer": data.getvalue()})
    expect(slide).to_contain_text("地域ごとの発電量")
    # CT-88. Square corners are intentional. Identify both series by their
    # explicit paints, including the outline of an inverted negative value.
    bars = slide.locator("rect[rx]").evaluate_all("""nodes => nodes.filter(n =>
        ["fill","stroke"].some(k=>["#2859D9","#DE5A2B"].includes(n.getAttribute(k))) && +n.getAttribute("rx")===0)
        .map(n=>({x:n.x.baseVal.value,y:n.y.baseVal.value,h:n.height.baseVal.value}))""")
    assert len(bars) == 8 and bars[1]["x"] == bars[5]["x"]
    assert abs(bars[1]["y"]+bars[1]["h"]-bars[5]["y"]) < .01
    assert abs(bars[4]["y"]+bars[4]["h"]-bars[0]["y"]) < .01
    shot("16-stacked")
    page.locator("#next").click()
    expect(slide).to_have_attribute("data-page", "2")
    expect(slide.locator("path")).to_have_count(3)
    assert slide.locator("path").evaluate_all("xs=>xs.every(p=>p.getAttribute('d').split(' A ').length===5)")
    shot("17-ring")
    browser.close()
