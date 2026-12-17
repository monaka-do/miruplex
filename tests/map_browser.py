"""Exercise cached country mapping with independent generated geometry."""
import base64
from io import BytesIO
import os
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import zlib
from lxml import etree as et
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

NS = "http://schemas.microsoft.com/office/drawing/2014/chartex"

def polygon(x):
    code = ""
    a = b = 0
    for u, v in [(x,0),(x,2),(x+1,2),(x+1,0),(x,0)]:
        dx, dy = (u-a)*100000,(v-b)*100000
        dx, dy = [(d << 1) ^ (d >> 31) for d in (dx,dy)]
        index = (dx+dy)*(dx+dy+1)//2 + dy
        while True:
            index, rem = divmod(index,32)
            code += "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"[rem + 32*bool(index)]
            if not index:
                break
        a,b = u,v
    return code

def chart(broken):
    cache = f'<clear xmlns="{NS}"><geoLocationQueryResult><geoLocationQuery countryRegion="Alpha" entityType="countryRegion"/><geoLocations><geoLocation entityName="West"/></geoLocations></geoLocationQueryResult>'
    for i,name in enumerate(("West", "East")):
        if broken and i:
            continue
        cache += f'<geoDataEntityQueryResult><geoDataEntityQuery entityType="countryRegion" entityId="{i}"/><geoData entityId="{i}" entityName="{name}"><geoPolygons><geoPolygon numPoints="5" pcaRings="1,{polygon(i)}"/></geoPolygons></geoData></geoDataEntityQueryResult>'
    cache += "</clear>"
    encoded = base64.b64encode(zlib.compress(cache.encode(),wbits=-15)).decode()
    return f"""<chartSpace xmlns="{NS}"><chartData><data id="0">
      <strDim type="cat"><lvl ptCount="2"><pt idx="0">East</pt><pt idx="1">Alpha</pt></lvl></strDim>
      <numDim type="colorVal"><lvl ptCount="2"><pt idx="0">8</pt><pt idx="1">2</pt></lvl></numDim>
      </data></chartData><chart><plotArea><plotAreaRegion><series layoutId="regionMap">
      <dataId val="0"/><layoutPr><geography><geoCache><binary>{encoded}</binary></geoCache></geography></layoutPr>
      </series></plotAreaRegion></plotArea></chart></chartSpace>""".encode()

deck = Presentation()
for i in range(2):
    slide=deck.slides.add_slide(deck.slide_layouts[6])
    data=CategoryChartData()
    data.categories=["A","B"]
    data.add_series("Test",[2,8])
    slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(8), Inches(5), data)
src, dst = BytesIO(), BytesIO()
deck.save(src)
with ZipFile(src) as original, ZipFile(dst,"w",ZIP_DEFLATED) as out:
    for name in original.namelist():
        content=original.read(name)
        if name.startswith("ppt/charts/chart") and name.endswith(".xml"):
            content=chart(name.endswith("2.xml"))
        elif name.startswith("ppt/slides/_rels/"):
            content=content.replace(b'http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart"',b'http://schemas.microsoft.com/office/2014/relationships/chartEx"')
        elif name.startswith("ppt/slides/slide"):
            doc=et.fromstring(content)
            doc.xpath("//*[local-name()='chart']")[0].tag=f"{{{NS}}}chart"
            content=et.tostring(doc)
        out.writestr(name,content)

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page=browser.new_page()
    requests=[]
    page.on("request", lambda r: requests.append(r.url))
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="map.pptx",mimeType="application/octet-stream",buffer=dst.getvalue()))
    slide=page.locator("#slide")
    expect(slide).to_contain_text("West 2")
    expect(slide).to_contain_text("East 8")
    paths=slide.locator("path")
    expect(paths).to_have_count(2)
    assert paths.nth(0).get_attribute("fill")=="#a4cbef"
    assert paths.nth(1).get_attribute("fill")=="#144b96"
    assert paths.nth(0).bounding_box()["x"] < paths.nth(1).bounding_box()["x"]
    prev=slide.locator("svg").element_handle()
    page.locator("#next").click()
    expect(page.locator("#status")).to_contain_text("表示失敗")
    assert prev.evaluate("s=>s===document.querySelector('#slide svg')")
    assert all(url.startswith(("http://127.0.0.1:4173/","blob:","data:")) for url in requests)
    browser.close()
