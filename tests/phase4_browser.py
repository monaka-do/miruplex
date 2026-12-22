"""Synthetic regression deck. No user documents or network services."""
from io import BytesIO
import os
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from lxml import etree as ET
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
out = root / "target/evidence/screenshots"
deck = Presentation()
deck.slide_width, deck.slide_height = Inches(40/3), Inches(7.5)
blue, teal, navy = "2859D9", "008674", "11264C"
rgb = RGBColor.from_string


def label(shapes, x, y, text, size, color, bold=False):
    frame = shapes.add_textbox(*map(Inches, (x, y, 12 if size>18 else 2, .43))).text_frame
    frame.margin_left = frame.margin_top = 0
    run = frame.paragraphs[0].add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = rgb(color)


def slide(key, title):
    shapes = deck.slides.add_slide(deck.slide_layouts[6]).shapes
    label(shapes, .66, .28, key, 14, blue, True)
    label(shapes, .64, .79, title, 29, navy, True)
    return shapes


def block(shapes, x, y, w, h, color, kind=MSO_SHAPE.ROUNDED_RECTANGLE):
    shape = shapes.add_shape(kind, *map(Inches, (x, y, w, h)))
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(color)
    shape.line.fill.background()


s = slide("01   /   ENERGY REPORT", "上半期の発電実績")
data = CategoryChartData()
data.categories = [f"{i}月" for i in range(1,7)]
data.add_series("太陽光", [32,48,62,75,88,83])
data.add_series("風力", [56,63,41,52,39,27])
c = s.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, *map(Inches,(.74,1.75,11.9,4.85)), data).chart
c.has_title = True
c.chart_title.text_frame.text = "電源別の月間発電量"
c.value_axis.has_title = True
c.value_axis.axis_title.text_frame.text = "発電量（MWh）"
c.value_axis.maximum_scale = 100
c.value_axis.major_unit = 25
c.has_legend = True
c.legend.position = XL_LEGEND_POSITION.BOTTOM
c.plots[0].has_data_labels = True
c.plots[0].data_labels.show_value = True
for series, color in zip(c.series, (blue,teal)):
    series.format.fill.solid()
    series.format.fill.fore_color.rgb = rgb(color)
label(s,.68,6.9,"動作確認用の架空データ",12,"40597E")

s = slide("02   /   WORKFLOW", "電力データを届けるまで")
s.add_table(1,1,*map(Inches,(.65,2.53,12,2)))
words = ["計測","集計","分析","共有"]
for j, note in enumerate(["センサーで記録","拠点別に整理","変化を確認","レポートを配信"]):
    label(s,1.22+j*3.03,4.98,note,16,"40597E")
label(s,.68,6.9,"展開済み SmartArt の検証資料",12,"40597E")

s = slide("03   /   OPERATIONS", "30拠点の稼働状況")
icon = str(root/"assets/brand/miruplex-symbol.png")
for i in range(30):
    g = s.add_group_shape().shapes
    x,y = .61+(i%5)*2.45,1.71+(i//5)*.89
    block(g,x,y,2.30,.80,"F1F5FD")
    block(g,x+.045,y+.09,.04,.62,blue if i%2==0 else teal,MSO_SHAPE.RECTANGLE)
    block(g,x+1.85,y+.49,.27,.15,"B1C6F4",MSO_SHAPE.RIGHT_ARROW)
    if i<10:
        block(g,x+1.85,y+.29,.27,.15,"94D5CA",MSO_SHAPE.RIGHT_ARROW)
    if i<10:
        block(g,x+.12,y+.70,1.48,.02,"DCE6F9",MSO_SHAPE.RECTANGLE)
    g.add_picture(icon, Inches(x+.16), Inches(y+.09),width=Inches(.17))
    if i<20:
        g.add_picture(icon, Inches(x+1.93), Inches(y+.075), width=Inches(.14))
    label(g,x+.42,y+.04,f"拠点 {i+1:02}",12,navy,True)
    label(g,x+.16,y+.32,str(60+i),18,blue,True)
    label(g,x+.54,y+.405,"MWh",10,navy)
    label(g,x+1.05,y+.36,"稼働率",9,navy)
    label(g,x+1.05,y+.51,f"{90+i%10}%",10,teal,True)

raw = BytesIO()
deck.save(raw)
rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
dgm = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
dsp = "http://schemas.microsoft.com/office/drawing/2008/diagram"
a = "http://schemas.openxmlformats.org/drawingml/2006/main"
pr = "http://schemas.openxmlformats.org/package/2006/relationships"


def fixture(mode="ok"):
    with ZipFile(raw) as src:
        parts = {key:src.read(key) for key in src.namelist()}
    slide_path = "ppt/slides/slide2.xml"
    doc = ET.fromstring(parts[slide_path])
    graphic = doc.find(".//{"+a+"}graphicData")
    graphic.clear()
    graphic.set("uri",dgm)
    ET.SubElement(graphic, "{"+dgm+"}relIds").set("{"+rel+"}dm","rIdModel")
    parts[slide_path] = ET.tostring(doc)
    rel_path = "ppt/slides/_rels/slide2.xml.rels"
    refs = ET.fromstring(parts[rel_path])
    ET.SubElement(refs,"{"+pr+"}Relationship",Id="rIdModel",Type=rel+"/diagramData",Target="../diagrams/data1.xml")
    parts[rel_path] = ET.tostring(refs)
    ct = ET.fromstring(parts["[Content_Types].xml"])
    for path, content in [("data1","openxmlformats-officedocument.drawingml.diagramData"),("drawing1","ms-office.drawingml.diagramDrawing")]:
        ET.SubElement(ct,ct[0].tag.replace("Default","Override"),PartName="/ppt/diagrams/"+path+".xml",ContentType="application/vnd."+content+"+xml")
    parts["[Content_Types].xml"] = ET.tostring(ct)
    kind = "image" if mode=="wrong" else "diagramDrawing"
    parts["ppt/diagrams/_rels/data1.xml.rels"] = f'<Relationships xmlns="{pr}"><Relationship Id="d1" Type="http://schemas.microsoft.com/office/2007/relationships/{kind}" Target="drawing1.xml"/></Relationships>'.encode()
    model, drawing = [], []
    for j,(word,col) in enumerate(zip(words,[blue,"2049BB","087E96",teal])):
        tx = f'<a:p><a:r><a:rPr sz="2500" b="1"><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill></a:rPr><a:t>{word}</a:t></a:r></a:p>'
        model.append(f'<dgm:pt modelId="{j}"><dgm:t>{tx}</dgm:t></dgm:pt>')
        if mode=="empty" or (mode=="partial" and j==2):
            continue
        drawing.append(f'<dsp:sp><dsp:spPr><a:xfrm><a:off x="{Inches(j*3.03)}" y="0"/><a:ext cx="{Inches(2.9)}" cy="{Inches(1.9)}"/></a:xfrm><a:prstGeom prst="chevron"/><a:solidFill><a:srgbClr val="{col}"/></a:solidFill></dsp:spPr><dsp:txBody><a:bodyPr anchor="ctr" lIns="{Inches(1)}"/>{tx}</dsp:txBody></dsp:sp>')
    parts["ppt/diagrams/data1.xml"] = f'<dgm:dataModel xmlns:dgm="{dgm}" xmlns:a="{a}" xmlns:dsp="{dsp}"><dgm:ptLst>{"".join(model)}</dgm:ptLst><dgm:extLst><a:ext uri="test"><dsp:dataModelExt relId="d1"/></a:ext></dgm:extLst></dgm:dataModel>'.encode()
    parts["ppt/diagrams/drawing1.xml"] = f'<dsp:drawing xmlns:dsp="{dsp}" xmlns:a="{a}"><dsp:spTree>{"".join(drawing)}</dsp:spTree></dsp:drawing>'.encode()
    buf = BytesIO()
    with ZipFile(buf,"w",ZIP_DEFLATED) as dst:
        for k,v in parts.items():
            dst.writestr(k,v)
    return buf.getvalue()


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width":1280,"height":880})
    page.add_init_script("""
      const urls = window.liveUrls = new Set();
      const create = URL.createObjectURL.bind(URL), revoke = URL.revokeObjectURL.bind(URL);
      URL.createObjectURL = b => {const u = create(b); urls.add(u); return u};
      URL.revokeObjectURL = u => {urls.delete(u); revoke(u)};
    """)
    def observe(route):
        response = route.fetch()
        src = response.text()
        anchor = "const api = instance.exports;"
        assert src.count(anchor) == 1
        route.fulfill(response=response, body=src.replace(anchor,anchor+" self.capacity=()=>api.memory.buffer.byteLength;"))
    page.route("**/probe.worker.js", observe)
    page.goto("http://127.0.0.1:4173/")
    host = page.locator("#slide")
    def load(mode):
        page.locator("#file").set_input_files({"name":"operations.pptx","mimeType":"application/octet-stream","buffer":fixture(mode)})
        expect(host).to_have_attribute("data-page","1")
    def shot(name):
        page.evaluate("document.fonts.ready")
        page.screenshot(path=out/(name+".png"),full_page=True)
    load("empty" if os.getenv("OLD09") else "ok")
    if os.getenv("OLD09"):
        print("CT-40 title present:", "電源別の月間発電量" in host.text_content())
        page.locator("#next").click()
        expect(host).to_have_attribute("data-page","2")
        print("CT-41 published empty diagram")
        browser.close()
        raise SystemExit
    for text in ["電源別の月間発電量","発電量（MWh）","太陽光","風力","88","27"]:
        expect(host).to_contain_text(text)
    texts = host.locator("text").all_text_contents()
    assert all(str(v) in texts for v in [32,48,62,75,88,83,56,63,41,52,39,27])
    shot("09-labels")
    print("CT-40 titles, legend, values")
    page.locator("#next").click()
    expect(host).to_have_attribute("data-page","2")
    expect(host.locator("path")).to_have_count(4)
    for word in words:
        expect(host).to_contain_text(word)
    shot("10-diagram")
    page.locator("#next").click()
    expect(host).to_have_attribute("data-page","3")
    expect(host.locator("image")).to_have_count(50)
    expect(host.locator("g")).to_have_count(30)
    expect(host.locator("text")).to_have_count(152)
    expect(host.locator("path")).to_have_count(40)
    shot("11-density")
    print("T04",host.evaluate("""e=>({nodes:e.querySelectorAll('*').length,
      svgBytes:new TextEncoder().encode(e.innerHTML).length,
      images:new Set([...e.querySelectorAll('image')].map(n=>n.getAttribute('href'))).size})"""))
    worker = page.workers[-1]
    sizes = [worker.evaluate("capacity()")]
    for _ in range(10):
        page.locator("#next").click()
        expect(host).to_have_attribute("data-page","1")
        assert page.evaluate("liveUrls.size")==0
        page.locator("#prev").click()
        expect(host).to_have_attribute("data-page","3")
        assert page.evaluate("liveUrls.size")==1
        sizes.append(worker.evaluate("capacity()"))
    print("10 round trips, live URLs 1 -> 0 -> 1, WASM linear memory capacity bytes",sizes)
    for mode in ["empty","partial","wrong"]:
        load(mode)
        old = host.locator("svg").element_handle()
        page.locator("#next").click()
        expect(page.locator("#status")).to_contain_text("表示失敗")
        assert old.evaluate("el=>el===document.querySelector('#slide svg')")
        print("CT-41 old SVG retained",mode)
    browser.close()

# Additional category and pie regressions, including the ordinary line path.
def basic_charts():
    doc = Presentation()
    for kind in [XL_CHART_TYPE.LINE, XL_CHART_TYPE.BAR_CLUSTERED, XL_CHART_TYPE.PIE]:
        slide = doc.slides.add_slide(doc.slide_layouts[6])
        values = CategoryChartData()
        values.categories = ["North", "East", "West"]
        values.add_series("Demand", [15, 30, 55])
        chart = slide.shapes.add_chart(kind, *map(Inches,(1,1,8,5)), values).chart
        chart.has_legend = True
        chart.legend.position = XL_LEGEND_POSITION.RIGHT
        chart.plots[0].has_data_labels = True
        if kind == XL_CHART_TYPE.PIE:
            chart.plots[0].data_labels.show_percentage = True
        else:
            chart.plots[0].data_labels.show_value = True
    result=BytesIO()
    doc.save(result)
    return result.getvalue()


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width":1280,"height":880})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files({"name":"basic.pptx","mimeType":"application/octet-stream","buffer":basic_charts()})
    host=page.locator("#slide")
    for i in range(1,4):
        if i>1:
            page.locator("#next").click()
        expect(host).to_have_attribute("data-page",str(i))
        for cat in ["North","East","West"]:
            expect(host).to_contain_text(cat)
        for value in ["15","30","55"]:
            expect(host).to_contain_text(value+"%" if i==3 else value)
    expect(host.locator("path")).to_have_count(3)
    print("OK line, horizontal bars and pie with percentages")
    browser.close()
