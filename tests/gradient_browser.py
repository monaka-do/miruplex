"""CT-70..72. Generate a real slide, open via the public file input and sample pixels."""
from io import BytesIO
import os
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls
from pptx.util import Pt

OUT = Path(__file__).resolve().parents[1] / "target/evidence/screenshots"
OUT.mkdir(parents=True, exist_ok=True)
deck = Presentation()
px = lambda n: int(n*9525)
deck.slide_width, deck.slide_height = px(1200), px(675)
slide = deck.slides.add_slide(deck.slide_layouts[6])

def gradient(colors, kind="lin", angle=0, fixed=False):
    stops = ""
    for i, value in enumerate(colors):
        color = value if value.startswith("<") else f'<a:srgbClr val="{value}"/>'
        stops += f'<a:gs pos="{i*100000//(len(colors)-1)}">{color}</a:gs>'
    axis = (f'<a:lin ang="{angle*60000}" scaled="0"/>' if kind=="lin" else
            f'<a:path path="{kind}"><a:fillToRect l="50000" t="50000" r="50000" b="50000"/></a:path>')
    return parse_xml(f'<a:gradFill {nsdecls("a")} rotWithShape="{int(not fixed)}"><a:gsLst>{stops}</a:gsLst>{axis}</a:gradFill>')

def label(x,y,text,size,bold=True):
    box=slide.shapes.add_textbox(px(x),px(y),px(1000),px(size*1.6))
    frame=box.text_frame
    frame.margin_left=frame.margin_top=0
    run=frame.paragraphs[0].add_run()
    run.text=text
    run.font.size=Pt(size*.75)
    run.font.bold=bold
    run.font.color.rgb=RGBColor.from_string("152945")

slide.background.fill.solid()
bg=slide._element.cSld.bg.bgPr
bg.replace(bg[0],gradient(["FCFDFF","DAE9FF","F5E5FA"],angle=25))
label(62,34,"Gradient fills",40)
label(914,51,"MIRUPLEX    /    PPTX",18)
examples=[
    ("01    Linear   /   3 stops",gradient(["1831A5","00B8CD","B4FAC3"])),
    ("02    Radial",gradient(["FFFED3","FF9466","B01C65"],"circle")),
    ("03    Rectangular",gradient(["DDFFFC","19C0A6","003B5C"],"rect")),
    ("04    Alpha   /   100% to 0%",gradient(["763BD4",'<a:srgbClr val="763BD4"><a:alpha val="0"/></a:srgbClr>'])),
    ("05    Theme   /   luminance + saturation",gradient([
        '<a:schemeClr val="accent1"><a:lumMod val="40000"/></a:schemeClr>',
        '<a:schemeClr val="accent1"><a:satMod val="170000"/></a:schemeClr>',
        '<a:schemeClr val="accent1"><a:lumMod val="35000"/><a:lumOff val="65000"/></a:schemeClr>'])),
    ("06    Rotation   /   fixed axis",gradient(["EE3E67","FF905D","FFE071"],fixed=True))]
for i,(title,fill) in enumerate(examples):
    x,y=62+366*(i%3),116+265*(i//3)
    shape=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,px(x),px(y),px(344),px(186))
    shape.fill.solid()
    prop=shape._element.spPr
    prop.replace(prop.find("{*}solidFill"),fill)
    shape.line.fill.background()
    if i==5:
        shape.rotation=7
        shape.left+=px(18)
        shape.top+=px(20)
        shape.width=px(308)
        shape.height=px(146)
    label(x,y+209,title,16)
# Second slide exercises the template style matrix, including phClr.
slide=deck.slides.add_slide(deck.slide_layouts[6])
slide.background.fill.solid()
bg=slide._element.cSld.bg
bg.replace(bg.bgPr,parse_xml(f'<p:bgRef {nsdecls("p","a")} idx="1002"><a:schemeClr val="accent1"/></p:bgRef>'))
shape=slide.shapes.add_shape(MSO_SHAPE.OVAL,px(400),px(137),px(400),px(400))
ref=shape._element.find(".//{*}fillRef")
ref.set("idx","2")
ref[0].set("val","accent2")
shape.line.fill.background()
stream=BytesIO()
deck.save(stream)
(OUT/"gradients.pptx").write_bytes(stream.getvalue())

def render(page, name):
    page.locator("#file").set_input_files(dict(name="gradients.pptx",
        mimeType="application/octet-stream",buffer=stream.getvalue()))
    svg=page.locator("#slide svg")
    expect(svg).to_be_visible()
    page.evaluate("document.fonts.ready")
    png=svg.screenshot(path=OUT/f"gradient-{name}.png")
    return Image.open(BytesIO(png)).convert("RGB")

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page=browser.new_page(viewport={"width":1440,"height":1100},device_scale_factor=1)
    page.goto("http://127.0.0.1:4173/")
    img=render(page,"after")
    svg=page.locator("#slide svg")
    expect(svg.locator("linearGradient")).to_have_count(9)
    expect(svg.locator("radialGradient")).to_have_count(1)
    expect(svg.locator("pattern")).to_have_count(1)
    def pixel(x,y):
        return img.getpixel((round(x*img.width/1200),round(y*img.height/675)))
    def near(x,y,color,tolerance=10):
        actual=pixel(x,y)
        assert max(abs(a-b) for a,b in zip(actual,bytes.fromhex(color)))<=tolerance,(x,y,actual,color)
    near(65,209,"1831A5")
    near(234,209,"00B8CD")
    near(403,209,"B4FAC3")
    near(600,209,"FFFED3")
    near(431,119,"B01C65",15)
    near(966,209,"DDFFFC",18)
    near(966,120,"003B5C",18)
    near(800,209,"003B5C",18)
    # The shared diagonal cannot be lighter than the adjacent sector.
    for x in range(810,940):
        y=116+(x-794)*186/344
        assert max(pixel(x,y+j)[0]-pixel(x,y+6)[0] for j in (-1,0,1))<8
    near(65,474,"763BD4")
    # CT-112. The midpoint over the pale background and inherited shadow
    # retains the purple hue. A black transparent stop produced #7D739E.
    near(234,474,"9B81D3",12)
    assert max(abs(a-b) for a,b in zip(pixel(403,474),pixel(410,474)))<10
    assert pixel(430,474)[0]+120 < pixel(767,474)[0]
    assert abs(pixel(870,440)[1]-pixel(870,500)[1])<4
    assert pixel(870,474)[1]+65 < pixel(1060,474)[1]
    assert pixel(15,15)[0]-pixel(680,15)[0]>15
    page.evaluate("""async () => {
      const {validateSvg}=await import('/view.js');
      const parse=body=>new DOMParser().parseFromString('<svg xmlns="http://www.w3.org/2000/svg">'+body+'</svg>',"image/svg+xml");
      const g='<linearGradient id="mpg1"><stop offset="0" stop-color="#112233"/></linearGradient>';
      const fill='<rect fill="url(#mpg1)"/>';
      for(const body of [fill,'<rect fill="url(https://example.org/a)"/>',
        '<defs>'+g+g+'</defs>', '<defs><pattern id="mpg1"><path fill="url(#mpg1)"/></pattern></defs>',
        '<defs>'+g.replace('id=', 'href="#mpg2" id=')+'</defs>','<stop offset="0"/>']) {
        let rejected=false;
        try {validateSvg(parse(body))} catch(e){rejected=e.message==="InvalidSVG"}
        if(!rejected) throw Error("unsafe paint");
      }
      const ids=[1,2].map(()=>{const d=parse('<defs>'+g+'</defs>'+fill);validateSvg(d);
        const id=d.querySelector("linearGradient").id;
        if(d.querySelector("rect").getAttribute("fill")!=="url(#"+id+")") throw Error("reference");
        return id});
      if(ids[0]===ids[1]) throw Error("collision");
    }""")
    page.locator("#next").click()
    expect(page.locator("#slide")).to_have_attribute("data-page","2")
    expect(svg.locator("defs > linearGradient, defs > radialGradient")).to_have_count(2)
    expect(svg.locator("ellipse[fill^='url']")).to_have_count(1)
    expect(svg.locator("rect[fill^='url']")).to_have_count(1)
    assert len(set(svg.locator("stop").evaluate_all("els=>els.map(e=>e.getAttribute('stop-color'))")))>=4
    print(browser.version,img.size)
    browser.close()
