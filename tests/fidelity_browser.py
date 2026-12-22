"""Independent synthetic fixture for CT-73..82, no uploaded material needed."""
import os
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from lxml import etree as et
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls
from pptx.util import Inches

out = Path(__file__).resolve().parents[1]/"target/evidence/screenshots"
deck=Presentation()
deck.slide_width=Inches(12)
deck.slide_height=Inches(6.75)
slide=deck.slides.add_slide(deck.slide_layouts[6])
def drawing(xml):
    return parse_xml(xml.replace(" ", " "+nsdecls("a")+" ",1))
def box(x,y,w,h):
    return tuple(Inches(v) for v in (x,y,w,h))
for i,title in enumerate(["Exponential trend","Error range"]):
    data=CategoryChartData()
    data.categories=["Jan","Feb","Mar","Apr","May","Jun"]
    data.add_series("Sales",[12,19,17,28,35,52])
    chart=slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,*box(.3+5.8*i,.25,5.55,3.45),data).chart
    chart.has_title=True
    chart.chart_title.text_frame.text=title
for i,name in enumerate(["cross","dnDiag","horz","smCheck"]):
    obj=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,*box(.6+i*1.38,4.1,1.15,1.6))
    obj.fill.solid()
    prop=obj._element.spPr
    prop.replace(prop.find("{*}solidFill"),drawing(f'<a:pattFill prst="{name}"><a:fgClr><a:srgbClr val="294C77"/></a:fgClr><a:bgClr><a:srgbClr val="FFEDB6"/></a:bgClr></a:pattFill>'))
    obj.line.fill.background()
for i in range(2):
    obj=slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,*box(6.25+3.3*i,4.1+.8*i,1.7,1))
    obj.text=["Start","Finish"][i]
    obj._element.find(".//{*}fontRef").clear()
    obj._element.find(".//{*}fontRef").set("idx","minor")
    obj._element.spPr.append(drawing('<a:effectLst ><a:outerShdw blurRad="38100" dist="50800" dir="2700000"><a:srgbClr val="202844"/></a:outerShdw></a:effectLst>'))
conn=slide.shapes.add_connector(MSO_CONNECTOR.ELBOW,*box(7.95,4.6,9.55,5.4))
conn._element.spPr.append(drawing('<a:ln w="25400"><a:tailEnd type="triangle"/></a:ln>'))
source=BytesIO()
deck.save(source)
target=BytesIO()
with ZipFile(source) as src, ZipFile(target,"w",ZIP_DEFLATED) as dst:
    for name in src.namelist():
        contents=src.read(name)
        if name.startswith("ppt/charts/chart") and name.endswith(".xml"):
            root=et.fromstring(contents)
            ns="{http://schemas.openxmlformats.org/drawingml/2006/chart}"
            ser=root.find(".//"+ns+"ser")
            if name.endswith("1.xml"):
                node=et.Element(ns+"trendline")
                for k,v in [("trendlineType","exp"),("dispRSqr","1"),("dispEq","1")]:
                    et.SubElement(node,ns+k,val=v)
            else:
                node=et.Element(ns+"errBars")
                for k,v in [("errBarType","both"),("errValType","fixedVal"),("val","5")]:
                    et.SubElement(node,ns+k,val=v)
            ser.insert(ser.index(ser.find(ns+"cat")),node)
            contents=et.tostring(root)
        dst.writestr(name,contents)
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page=browser.new_page(viewport={"width":1440,"height":1100})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="fidelity.pptx",mimeType="application/octet-stream",buffer=target.getvalue()))
    svg=page.locator("#slide svg")
    expect(svg).to_contain_text("0.9642")
    expect(svg).to_contain_text("Finish")
    expect(svg.locator("path[stroke='#262626']")).to_have_count(6)
    expect(svg.locator("path[stroke='#c00000']")).to_have_count(1)
    expect(svg.locator("pattern")).to_have_count(4)
    # Two explicit diagonal shadows and five inherited theme shadows.
    expect(svg.locator("feDropShadow")).to_have_count(7)
    assert svg.locator("feDropShadow").evaluate_all("els=>els.filter(e=>Math.abs(+e.getAttribute('dx')-3.7712)<.001 && Math.abs(+e.getAttribute('dy')-3.7712)<.001).length===2")
    assert svg.locator("path[stroke-width]").evaluate_all("els=>els.some(e=>e.getAttribute('d').includes('L') && e.getAttribute('stroke')!=='none' && !['#262626','#c00000'].includes(e.getAttribute('stroke')) && e.getAttribute('d').split('L').length===4)")
    svg.screenshot(path=out/"fidelity.png")
    browser.close()
