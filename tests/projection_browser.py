"""CT-91..93. The four projections share one native, synthetic slide."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import os

from lxml import etree as et
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.util import Inches

out = Path(__file__).resolve().parents[1]/"target/evidence/screenshots"
deck = Presentation()
deck.slide_width, deck.slide_height = Inches(40/3), Inches(7.5)
slide = deck.slides.add_slide(deck.slide_layouts[6])
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
kinds = ["bar3DChart", "area3DChart", "pie3DChart", "surface3DChart"]
for i, kind in enumerate(kinds):
    data = CategoryChartData()
    data.categories = ["A","B","C","D","E"]
    rows = [[8,17,7,10,15],[15,7,12,18,5],[4,11,9,8,17]]
    if i == 3:
        rows = [[-9,-2,7,-2,-9],[0,20,34,19,0],[8,33,50,32,8],[0,19,33,20,0],[-9,-2,7,-2,-9]]
    for j, row in enumerate(rows[:1] if i==2 else rows):
        data.add_series("S"+str(j+1),row)
    dims = map(Inches,(.24+6.58*(i%2),.15+3.68*(i//2),6.24,3.43))
    chart = slide.shapes.add_chart(XL_CHART_TYPE.PIE if i==2 else XL_CHART_TYPE.COLUMN_CLUSTERED,*dims,data).chart
    chart.has_title = chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.RIGHT
    chart.chart_title.text_frame.text = ["Depth series","Area","Exploded pie","Surface"][i]
src, dst = BytesIO(), BytesIO()
deck.save(src)
with ZipFile(src) as original, ZipFile(dst,"w",ZIP_DEFLATED) as new:
    for name in original.namelist():
        data=original.read(name)
        if name.startswith("ppt/charts/chart") and name.endswith(".xml"):
            index=int(Path(name).stem[5:])-1
            root=et.fromstring(data)
            plot=root.find(".//"+C+"plotArea")
            pie=index==2
            obj=plot.find(C+("pieChart" if pie else "barChart"))
            obj.tag=C+kinds[index]
            view=et.Element(C+"view3D")
            for key,val in [("rotX",30 if pie else 15),("rotY",0 if pie else 20),("rAngAx",0)]:
                et.SubElement(view,C+key,val=str(val))
            plot.addprevious(view)
            if pie:
                obj.find(C+"ser/"+C+"tx").addnext(et.Element(C+"explosion",val="22"))
            else:
                obj.find(C+"grouping").set("val","standard")
                if index:
                    obj.remove(obj.find(C+"barDir"))
                et.SubElement(obj,C+"axId",val="903")
                z=et.SubElement(plot,C+"serAx")
                et.SubElement(z,C+"axId",val="903")
                et.SubElement(z,C+"scaling")
                et.SubElement(z,C+"axPos",val="b")
                et.SubElement(z,C+"crossAx",val=obj.findall(C+"axId")[1].get("val"))
            data=et.tostring(root)
        new.writestr(name,data)
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page=browser.new_page(viewport={"width":1440,"height":1050})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="projection.pptx",mimeType="application/octet-stream",buffer=dst.getvalue()))
    svg=page.locator("#slide svg")
    expect(svg).to_contain_text("Exploded pie")
    expect(svg).to_contain_text("40–60")
    expect(svg).to_contain_text("-20–0")
    # A right legend with an omitted value must not add a series key on top.
    assert svg.locator("text").evaluate_all("""ts=>!ts.some(t=>t.textContent==="S1" &&
        +t.getAttribute("x")<640 && +t.getAttribute("y")>360)""")
    assert svg.evaluate("""svg=>{
        const nodes=[...svg.querySelectorAll("path,text")];
        const last=nodes.findLastIndex(n=>n.tagName==="path");
        return nodes.slice(last+1).filter(n=>/^[A-E]$/.test(n.textContent)).length===5;
    }""")
    assert svg.locator("path").evaluate_all("""paths=>{
      const quadrants=[0,0,0,0];
      for(const p of paths){
        const b=p.getBBox();
        if(!Number.isFinite(p.getTotalLength()))return false;
        quadrants[+(b.x>640)+2*(b.y>360)]++;
      }
      return quadrants[0]===45 && quadrants[1]>=12 && quadrants[2]>5 && quadrants[3]>32;
    }""")
    svg.screenshot(path=out/"projection.png")
    browser.close()
