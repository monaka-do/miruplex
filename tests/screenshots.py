"""Capture the built app with a synthetic, editable PPTX. Run with npm run preview."""
from pathlib import Path
from io import BytesIO
import os
from zipfile import ZipFile, ZIP_DEFLATED
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
out = root / "evidence/screenshots"
out.mkdir(exist_ok=True)
doc = Presentation()
doc.slide_width = Inches(13+1/3)
doc.slide_height = Inches(7.5)
navy, blue, mint, white = "11264C","265DE8","39D8B2","FFFFFF"
def slide(bg):
    s = doc.slides.add_slide(doc.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = RGBColor.from_string(bg)
    return s
def box(s,x,y,w,h,color,oval=False):
    a=s.shapes.add_shape(MSO_SHAPE.OVAL if oval else MSO_SHAPE.RECTANGLE,*map(Inches,(x,y,w,h)))
    a.fill.solid()
    a.fill.fore_color.rgb=RGBColor.from_string(color)
    a.line.fill.background()
def label(s,x,y,w,text,size,color,bold=False):
    a=s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(0.7))
    f=a.text_frame
    f.margin_left=f.margin_top=0
    r=f.paragraphs[0].add_run()
    r.text=text
    r.font.size=Pt(size)
    r.font.bold=bold
    r.font.color.rgb=RGBColor.from_string(color)

s=slide(navy)
box(s,8.0,-1.4,6.4,6.4,blue,True)
box(s,9.1,-0.3,4.2,4.2,navy,True)
box(s,8.0,3.1,3.9,3.9,mint,True)
box(s,8.92,4.02,2.06,2.06,navy,True)
box(s,11.9,5.0,1.43,1.43,white)
label(s,.78,.74,7,"MIRUPLEX   /   RESEARCH",15,mint,True)
label(s,.72,2.35,8,"地域の電力を",46,white,True)
label(s,.72,3.32,8,"どう変えるか",46,white,True)
label(s,.79,4.75,7,"再生可能エネルギーの導入計画",21,"C4D5F8")
label(s,.79,6.58,7,"2026  —  2030     /     動作確認用の架空資料",13,"A9C3F1")
s=slide(white)
label(s,.65,.42,10,"02    /    ENERGY MIX",14,blue,True)
label(s,.62,.96,12,"2030年までに導入容量を2倍へ",32,navy,True)
box(s,.67,1.93,12,.02,"D9E4F3")
data=CategoryChartData()
data.categories=["2026","2027","2028","2029","2030"]
data.add_series("導入容量（MW）",(40,48,55,67,80))
s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,*map(Inches,(.78,2.48,6.35,3.77)),data)
table=s.shapes.add_table(4,3,*map(Inches,(7.7,2.6,4.96,3.18))).table
for i,row in enumerate([["電源","2026","2030"],["太陽光","24 MW","42 MW"],["風力","10 MW","26 MW"],["水力","6 MW","12 MW"]]):
    for j,v in enumerate(row):
        cell=table.cell(i,j)
        cell.fill.solid()
        cell.fill.fore_color.rgb=RGBColor.from_string("DCE9FF" if not i else "F4F8FF")
        cell.text=v
        cell.text_frame.paragraphs[0].runs[0].font.size=Pt(14)
label(s,.75,6.66,10,"出典　動作確認用の架空データ",12,"63799B")
s=slide("F3F7FF")
label(s,.8,.6,10,"03    /    Miruplex のロゴ画像",26,navy,True)
s.shapes.add_picture(str(root/"assets/brand/miruplex-full.png"),Inches(1.7),Inches(2.1),width=Inches(10))
buf=BytesIO()
doc.save(buf)
sample=buf.getvalue()
(out/"energy-demo.pptx").write_bytes(sample)
bad=BytesIO()
with ZipFile(BytesIO(sample)) as source, ZipFile(bad,"w",ZIP_DEFLATED) as dst:
    for name in source.namelist():
        dst.writestr(name,b"\x89PNG\r\n\x1a\ninvalid" if name.startswith("ppt/media/") else source.read(name))

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    p=browser.new_page(viewport={"width":1280,"height":880})
    p.on("pageerror",lambda e: print(e))
    p.goto("http://127.0.0.1:4173/")
    def load(data):
        p.locator("#file").set_input_files({"name":"energy-demo.pptx","mimeType":"application/octet-stream","buffer":data})
        expect(p.locator("#slide")).to_have_attribute("data-page","1")
    def shot(name):
        p.evaluate("document.fonts.ready")
        p.screenshot(path=out/(name+".png"),full_page=True)
        print(name,p.locator("#status").inner_text())
    load(sample)
    expect(p.locator("#slide")).to_contain_text("地域の電力を")
    # CT-103: exercise page-number focus and return the controls to their
    # unfocused state before the first full-viewport comparison.
    page_number = p.locator("#page")
    page_number.focus()
    expect(page_number).to_be_focused()
    expect(page_number).to_have_value("1")
    # Wait for a focused frame to paint before blurring it.
    p.evaluate("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
    page_number.blur()
    expect(page_number).not_to_be_focused()
    shot("01-cover")
    p.locator("#next").click()
    expect(p.locator("#slide")).to_have_attribute("data-page","2")
    expect(p.locator("#slide")).to_contain_text("42 MW")
    shot("02-chart")
    p.locator("#next").click()
    expect(p.locator("#slide")).to_have_attribute("data-page","3")
    expect(p.locator("#slide image")).to_have_count(1)
    shot("03-image")
    load(bad.getvalue())
    p.locator("#prev").click()
    expect(p.locator("#status")).to_contain_text("InvalidImage")
    expect(p.locator("#slide")).to_have_attribute("data-page","1")
    shot("04-failure")

    # CT-29: a valid JPEG and a PNG with valid dimensions but no image data.
    from PIL import Image
    jpeg=BytesIO()
    Image.new("RGB",(90,90),"blue").save(jpeg,format="JPEG")
    s.shapes.add_picture(jpeg,Inches(1),Inches(6),width=Inches(.5))
    pair=BytesIO()
    doc.save(pair)
    load(pair.getvalue())
    p.locator("#prev").click()
    expect(p.locator("#slide image")).to_have_count(2)
    for error in ["InvalidImage","LimitExceeded"]:
        broken=BytesIO()
        with ZipFile(pair) as source, ZipFile(broken,"w",ZIP_DEFLATED) as dst:
            for name in source.namelist():
                part=source.read(name)
                if name.startswith("ppt/media/") and name.endswith(".png"):
                    part=part[:33]
                    if error=="LimitExceeded":
                        part=part[:16]+(100000).to_bytes(4,"big")+part[20:]
                dst.writestr(name,part)
        load(broken.getvalue())
        before=p.locator("#slide svg").element_handle()
        p.locator("#prev").click()
        expect(p.locator("#status")).to_contain_text(error)
        assert before.evaluate("el=>el===document.querySelector('#slide svg')")
        print("OK CT-29 PNG + JPEG, previous SVG retained",error)
    browser.close()
