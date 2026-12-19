"""CT-139, CT-146. Combined effects, projected planes and WordArt on a synthetic slide."""
from io import BytesIO
import os
from pathlib import Path

from lxml import etree as xml
from PIL import Image
from playwright.sync_api import expect, sync_playwright
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt


def add(parent, tag, **attrs):
    return xml.SubElement(parent, qn("a:" + tag), **attrs)


def fixture():
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(12), Inches(6)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    destination = deck.slides.add_slide(deck.slide_layouts[6])
    for i in range(6):
        obj = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
            Inches(.55 + i % 3 * 4), Inches(.55 + i // 3 * 3), Inches(2.9), Inches(1.65))
        props = obj._element.spPr
        obj.line.fill.background()
        effects = add(props, "effectLst")
        if i >= 3:
            obj.fill.background()
            obj.text = ["Wave", "Inflate", "Arch"][i - 3]
            obj.text_frame.paragraphs[0].runs[0].font.size = Pt(32)
            obj.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string("234983")
            body = obj._element.find(".//" + qn("a:bodyPr"))
            add(body, "prstTxWarp", prst=["textWave1", "textInflate", "textArchUp"][i - 3])
            if i == 3:
                run = obj._element.find(".//" + qn("a:rPr"))
                effects = add(run, "effectLst")
            else:
                continue
        else:
            obj.fill.solid()
            obj.fill.fore_color.rgb = RGBColor.from_string("336CAB")
        if i in (0, 1, 3):
            add(add(effects, "glow", rad="152400"), "srgbClr", val="FFBF00")
        if i == 0:
            obj.click_action.target_slide = destination
            add(effects, "reflection", stA="60000", endPos="40000", endA="300", sy="-100000")
        if i in (1, 3):
            add(add(effects, "outerShdw", dist="95250", dir="2700000", blurRad="63500"),
                "srgbClr", val="221133")
        if i == 1:
            scene = add(props, "scene3d")
            cam = add(scene, "camera", prst="perspectiveFront")
            add(cam, "rot", lat="1200000", lon="19800000", rev="0")
            add(scene, "lightRig", rig="threePt", dir="t")
            solid = add(props, "sp3d", extrusionH="200000", contourW="12700")
            add(solid, "bevelT")
            add(add(solid, "contourClr"), "srgbClr", val="FFBF00")
        if i == 2:
            add(effects, "softEdge", rad="190500")
    tile = destination.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(1), Inches(1), Inches(3), Inches(2))
    scene = add(tile._element.spPr, "scene3d")
    add(scene, "camera", prst="orthographicFront")
    add(scene, "lightRig", rig="threePt", dir="t")
    add(add(tile._element.spPr, "sp3d", prstMaterial="metal"), "bevelT")
    output = BytesIO()
    deck.save(output)
    return output.getvalue()


def main():
    out = Path(__file__).resolve().parents[1] / "target/effects"
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        page.goto("http://127.0.0.1:4173/")
        page.locator("#file").set_input_files(dict(name="effects.pptx",
            mimeType="application/octet-stream", buffer=fixture()))
        svg = page.locator("#slide svg")
        expect(svg).to_be_visible()
        svg.screenshot(path=out / "effects.png")
        image = Image.open(out / "effects.png").convert("RGB")

        def pixel(x, y):
            return image.getpixel((round(x*image.width/12), round(y*image.height/6)))

        r, g, b = pixel(.5, 1.3)
        assert r > g > b and b < 160, (r, g, b)  # yellow halo
        assert pixel(2, 2.4)[2] > pixel(2, 2.4)[0] + 20
        assert pixel(2, 3) == (255, 255, 255)
        assert pixel(8.58, 1.3)[0] > pixel(9, 1.3)[0] + 80
        expect(svg.locator("mask")).to_have_count(1)
        expect(svg.locator("linearGradient stop[offset='0.6'][stop-opacity='0.003']")).to_have_count(1)
        expect(svg.locator("filter:has(feMorphology):has(feDropShadow)")).to_have_count(2)
        expect(svg.locator("filter:has(feOffset):has(feMorphology):has(feDropShadow)")).to_have_count(1)
        depth = svg.locator("g[data-depth]")
        assert depth.evaluate("""g=>{
          const [x,y,w]=g.dataset.depth.split(',').map(Number);
          const m=g.transform.baseVal.consolidate().matrix;
          return x<0&&y<0&&w===8&&Math.abs(m.b+Math.sin(Math.PI/9)/2)<.0001
        }""")
        expect(depth.locator("rect[stroke='#FFBF00']")).to_have_count(1)
        for warp, label in [(4, "Wave"), (5, "Inflate"), (1, "Arch")]:
            group = svg.locator(f"g[data-warp='{warp}']")
            expect(group).to_have_text(label)
            heights = group.locator("text").evaluate_all("els=>els.map(e=>e.getBoundingClientRect().height)")
            assert len(heights) == len(label)
            if warp == 5:
                assert heights[len(label)//2] > heights[0] * 1.3
        assert page.evaluate("""async()=>{
          const {validateSvg}=await import('/view.js');
          return ['3,4,0,0,0,1;3,5,0,0,0,1','5,0,0,0,0,1,0,2,0,0','1,1,0,0,0,url(x)'].every(v=>{
            const doc=new DOMParser().parseFromString(
              `<svg xmlns="http://www.w3.org/2000/svg"><rect data-effect="${v}"/></svg>`, 'image/svg+xml');
            try {validateSvg(doc)} catch(e) {return e.message==='InvalidSVG'}
            return false
          })
        }""")
        # CT-146. The reflected shape is inside the clickable group. Test the
        # visibly blue reflection sampled above, not just its invisible tail.
        button = svg.get_by_role("link")
        mirror = button.locator('rect[mask]')
        expect(mirror).to_have_attribute("aria-hidden", "true")
        pos = svg.bounding_box()
        x, y = pos["x"] + pos["width"] * 2/12, pos["y"] + pos["height"] * 2.4/6
        assert mirror.evaluate("""(copy,[x,y])=>{
            const hit=document.elementFromPoint(x,y);
            return hit && !copy.contains(hit) && !hit.closest('[data-slide]');
        }""", [x, y])
        page.mouse.click(x, y)
        expect(page.locator("#slide")).to_have_attribute("data-page", "1")
        # The group bounding box includes its mirror, so click the actual face.
        button.locator("rect[data-effect]").click()
        expect(page.locator("#slide")).to_have_attribute("data-page", "2")
        expect(svg.locator("linearGradient stop[stop-opacity='0.88']")).to_have_count(1)
        svg.screenshot(path=out / "metal.png")
        browser.close()
    print("CT-139 combined effects, bevel, projection and 3 WordArt envelopes passed")


if __name__ == "__main__":
    main()
