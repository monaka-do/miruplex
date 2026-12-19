"""CT-137/144. Render a synthetic deck with explicit table style colors."""
from io import BytesIO
import os
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as ET
from playwright.sync_api import expect, sync_playwright
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor
from pptx.util import Pt

out = Path(__file__).resolve().parents[1] / "target/quality"
out.mkdir(parents=True, exist_ok=True)
ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
deck = Presentation()
deck.slide_width, deck.slide_height = Pt(720), Pt(340)
slide = deck.slides.add_slide(deck.slide_layouts[6])
table = slide.shapes.add_table(3, 2, Pt(40), Pt(50), Pt(640), Pt(240)).table
table.first_row = True
style = table._tbl.tblPr.find(f"{{{ns}}}tableStyleId").text
for i, text in enumerate(["項目", "内容", "標準色", "明示色", "背景", "明るさ"]):
    cell = table.cell(i//2, i%2)
    cell.text = text
    if i == 3:
        p = cell.text_frame.paragraphs[0]
        p.runs[0].font.color.rgb = RGBColor.from_string("A61133")
        p.add_run().text = "　本文色"
    if i == 5:
        cell.margin_left = Pt(35)
        cell._tc.get_or_add_tcPr().append(ET.fromstring(f"""
          <a:gradFill xmlns:a="{ns}"><a:gsLst>
          <a:gs pos="0"><a:srgbClr val="FFFFA0"/></a:gs>
          <a:gs pos="100000"><a:srgbClr val="EF7623"/></a:gs>
          </a:gsLst><a:lin ang="5400000" scaled="1"/></a:gradFill>"""))

slide = deck.slides.add_slide(deck.slide_layouts[6])
for i in range(19):
    shape = slide.shapes.add_shape(MSO_SHAPE.ISOSCELES_TRIANGLE, Pt(20+35*i), Pt(45), Pt(26), Pt(60))
    shape._element.spPr.append(ET.fromstring(f"""
      <a:effectLst xmlns:a="{ns}"><a:glow rad="38100">
      <a:srgbClr val="C93366"/></a:glow></a:effectLst>"""))
shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(70), Pt(140), Pt(580), Pt(150))
shape.text = "代替色"
shape._element.spPr.append(ET.fromstring(f"""
  <a:pattFill xmlns:a="{ns}" prst="unknownPattern">
  <a:fgClr><a:srgbClr val="CC3333"/></a:fgClr>
  <a:bgClr><a:srgbClr val="425589"/></a:bgClr></a:pattFill>"""))
slide = deck.slides.add_slide(deck.slide_layouts[6])
star = slide.shapes.add_shape(MSO_SHAPE.STAR_5_POINT, Pt(60), Pt(70), Pt(120), Pt(120))
star._element.xpath("./p:style/a:effectRef")[0].set("idx", "0")
raw, deck_bytes = BytesIO(), BytesIO()
deck.save(raw)
with ZipFile(raw) as src, ZipFile(deck_bytes, "w", ZIP_DEFLATED) as dest:
    for path in src.namelist():
        data = src.read(path)
        if path == "ppt/tableStyles.xml":
            data = f"""<a:tblStyleLst xmlns:a="{ns}" def="{style}"><a:tblStyle styleId="{style}">
            <a:wholeTbl><a:tcTxStyle><a:fontRef idx="minor"><a:prstClr val="black"/></a:fontRef>
            <a:srgbClr val="153351"/></a:tcTxStyle></a:wholeTbl>
            <a:firstRow><a:tcTxStyle><a:schemeClr val="lt1"/></a:tcTxStyle></a:firstRow>
            </a:tblStyle></a:tblStyleLst>""".encode()
        dest.writestr(path, data)

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1280, "height": 1100})
    page.goto("http://127.0.0.1:4173/")
    page.locator("#file").set_input_files(dict(name="quality.pptx",
        mimeType="application/octet-stream", buffer=deck_bytes.getvalue()))
    svg = page.locator("#slide svg")
    expect(svg).to_contain_text("明るさ")
    text = svg.locator("text").evaluate_all("els=>els.map(e=>[e.textContent,e.getAttribute('fill'),+e.getAttribute('x')])")
    assert [row[1].upper() for row in text] == ["#FFFFFF"]*2 + ["#153351", "#A61133"] + ["#153351"]*3, text
    assert text[-1][2] > text[3][2]+30
    expect(svg.locator("rect[fill^='url']")).to_have_count(1)
    svg.screenshot(path=out/"table.png")
    page.locator("#next").click()
    expect(page.locator("#slide")).to_have_attribute("data-page", "2")
    page.locator("details summary").click()
    expect(page.locator("#status")).to_contain_text("部分表示")
    detail = page.locator("#detail")
    expect(detail).to_contain_text("光彩")
    expect(detail).to_contain_text("ほか")
    expect(detail).to_contain_text("未対応の模様を背景色で表示")
    expect(detail).not_to_contain_text("unknownPattern")
    expect(detail.locator("*")).to_have_count(0)
    page.screenshot(path=out/"quality.png", full_page=True)
    page.locator("#next").click()
    expect(page.locator("#slide")).to_have_attribute("data-page", "3")
    expect(page.locator("#status")).to_have_text("プレビュー")
    expect(detail).not_to_contain_text("光彩")
    # Broken tableStyles should affect only the slide that consumes it.
    broken = BytesIO()
    with ZipFile(deck_bytes) as src, ZipFile(broken, "w", ZIP_DEFLATED) as dest:
        for path in src.namelist():
            if path != "ppt/tableStyles.xml":
                dest.writestr(path, src.read(path))
    page.locator("#file").set_input_files(dict(name="missing-style.pptx",
        mimeType="application/octet-stream", buffer=broken.getvalue()))
    expect(detail).to_contain_text("BrokenRequiredPart")
    expect(page.locator("#deck")).to_be_visible()
    page.locator("#next").click()
    expect(page.locator("#slide")).to_have_attribute("data-page", "2")
    expect(detail).to_contain_text("光彩")
    browser.close()
