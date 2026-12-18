"""CT-108..110. Native DrawingML shapes, with the same camera on different materials."""
from io import BytesIO
from math import cos, radians, sin
import os
from pathlib import Path

from lxml import etree as xml
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Inches

# Camera, shape, face, explicit extrusion colour, material.
cases = [
    ("obliqueTopRight", MSO_SHAPE.RECTANGLE, "DF5336", None, "matte"),
    ("obliqueTopRight", MSO_SHAPE.RECTANGLE, "DF5336", None, "metal"),
    ("obliqueBottomLeft", MSO_SHAPE.OVAL, "179B82", None, "plastic"),
    ("obliqueTopLeft", MSO_SHAPE.ROUNDED_RECTANGLE, "4868CE", "DF892C", "matte"),
    ("isometricTopUp", MSO_SHAPE.RECTANGLE, "147D95", None, "matte"),
    ("isometricLeftDown", MSO_SHAPE.RECTANGLE, "865AC9", None, "matte"),
    ("isometricRightUp", MSO_SHAPE.OVAL, "D78D1C", None, "matte"),
    ("orthographicFront", MSO_SHAPE.RECTANGLE, "3161BD", None, "matte"),
]


rotations = [(30, 0, 0), (0, 30, 0), (0, 0, 30), (30, 30, 0),
             (330, 0, 0), (0, 330, 0), (330, 30, 0), (30, 30, 30)]


def fixture():
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(12), Inches(6)
    for i, (camera, kind, fill, side, material) in enumerate(
            cases + [("orthographicFront", *cases[0][1:])] * len(rotations)):
        if i % 8 == 0:
            slide = deck.slides.add_slide(deck.slide_layouts[6])
        shape = slide.shapes.add_shape(kind, Inches(.55 + i%4*3), Inches(.85 + i%8//4*3),
                                       Inches(1.9), Inches(1.3))
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string(fill)
        shape.line.fill.background()
        props = shape._element.spPr
        scene = xml.SubElement(props, qn("a:scene3d"))
        cam = xml.SubElement(scene, qn("a:camera"), prst=camera)
        if i >= 8:
            lat, lon, rev = rotations[i-8]
            xml.SubElement(cam, qn("a:rot"), lat=str(lat*60000), lon=str(lon*60000), rev=str(rev*60000))
        xml.SubElement(scene, qn("a:lightRig"), rig="threePt", dir="t")
        solid = xml.SubElement(props, qn("a:sp3d"), extrusionH=str(Inches(.75)), prstMaterial=material)
        if side:
            xml.SubElement(xml.SubElement(solid, qn("a:extrusionClr")), qn("a:srgbClr"), val=side)
    source = BytesIO()
    deck.save(source)
    return source.getvalue()


def check_presets(svg, path):
    groups = svg.locator("g[data-depth]")
    expect(groups).to_have_count(8)
    assert [g.locator("path").count() for g in groups.all()] == [2, 2, 1, 1, 2, 2, 1, 0]
    # Check actual rendered pixels on both top faces, the elliptical wall,
    # the explicit orange wall and the area beneath the front-only rectangle.
    image = Image.open(path).convert("RGB")
    def pixel(i, x, y):
        return image.getpixel((round((i%4*288+x)*image.width/1152),
                               round((i//4*288+y)*image.height/576)))
    for i in (0, 1):
        r, g, b = pixel(i, 144, 73)
        assert r > 2*g > b and r < pixel(i, 144, 144)[0]
        assert pixel(i, 241, 144)[0] < r
    r, g, b = pixel(2, 144, 216)
    assert g > b > r and g < 155
    r, g, b = pixel(3, 144, 73)
    assert r > g > b
    assert pixel(7, 144, 215) == (255, 255, 255)
    # Each projected isometric axis has length sqrt(2/3), even after roll.
    for i in (4, 5, 6):
        lengths = groups.nth(i).evaluate("""g=>{
          const m=g.transform.baseVal.consolidate().matrix;
          const [x,y]=g.dataset.depth.split(',').map(Number);
          return [[1,0],[0,1],[x/72,y/72]].map(([a,b])=>
            Math.hypot(m.a*a+m.c*b,m.b*a+m.d*b));
        }""")
        assert all(abs(n*n-2/3)<1e-5 for n in lengths), lengths


def check_rotation(svg):
    # Compare a front vertex and its corresponding rear vertex in slide
    # coordinates against direct rotation of the original 3D points.
    groups = svg.locator("g[data-depth]")
    expect(groups).to_have_count(len(rotations))
    for i, angles in enumerate(rotations):
        lat, lon, rev = map(radians, angles)
        points = groups.nth(i).evaluate("""g=>{
          const m=g.transform.baseVal.consolidate().matrix;
          const [dx,dy]=g.dataset.depth.split(',').map(Number), r=g.querySelector('rect');
          return [0,1].map(k=>{
            const p=new DOMPoint(+r.getAttribute('x')+k*dx,+r.getAttribute('y')+k*dy).matrixTransform(m);
            return [p.x,p.y];
          });
        }""")
        for (x, y), z in zip(points, (0, 72)):
            u = -91.2*cos(lon)+z*sin(lon)
            v = -91.2*sin(lat)*sin(lon)-62.4*cos(lat)-z*sin(lat)*cos(lon)
            assert abs(x-(i%4*288+144+u*cos(rev)+v*sin(rev))) < .01, (i,x)
            assert abs(y-(i//4*288+144-u*sin(rev)+v*cos(rev))) < .01, (i,y)


def main():
    output = Path(__file__).resolve().parents[1]/"target/depth"
    output.mkdir(parents=True, exist_ok=True)
    data = fixture()
    (output/"depth.pptx").write_bytes(data)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.goto("http://127.0.0.1:4173/")
        page.locator("#file").set_input_files(dict(name="depth.pptx",
            mimeType="application/octet-stream", buffer=data))
        svg = page.locator("#slide svg")
        expect(svg).to_be_visible()
        svg.screenshot(path=output/"depth.png")
        check_presets(svg, output/"depth.png")
        page.locator("#next").click()
        expect(page.locator("#slide")).to_have_attribute("data-page", "2")
        svg.screenshot(path=output/"rotation.png")
        check_rotation(svg)
        assert page.evaluate("""async()=>{
          const {validateSvg}=await import('/view.js');
          return ['1281.0000','NaN','1e2','0.0000 url(x)'].every(x=>{
            const doc=new DOMParser().parseFromString(
              `<svg xmlns="http://www.w3.org/2000/svg"><g data-depth="${x},1.0000,0.0000,1,-1,1.00000,0,-1"/></svg>`, 'image/svg+xml');
            try {validateSvg(doc)} catch(e) {return e.message==='InvalidSVG'}
            return false;
          })
        }""")
        browser.close()
        print("CT-108..110: 8 presets/materials, 8 rotations and SVG checks passed")


if __name__ == "__main__":
    main()
