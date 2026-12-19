"""CT-133. Omitted shapes are identified without disclosing XML attributes."""
from io import BytesIO
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Pt


deck = Presentation()
deck.slide_width, deck.slide_height = Pt(720), Pt(360)
for count in (2, 19, 0):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    label = slide.shapes.add_textbox(Pt(52), Pt(38), Pt(610), Pt(66))
    label.text = "月間レポート"
    label.text_frame.paragraphs[0].runs[0].font.size = Pt(36)
    for i in range(count):
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(75+i*15), Pt(150), Pt(84), Pt(42))
        shape._element.xpath("./p:spPr/a:prstGeom")[0].set("prst", "unknownGeometry")
        props = shape._element.xpath("./p:nvSpPr/p:cNvPr")[0]
        props.set("name", "<img src='https://invalid.example/private'>")
        if i == count-1 and count == 2:
            props.set("id", "private")
    label = slide.shapes.add_textbox(Pt(52), Pt(103), Pt(610), Pt(62))
    label.text = "営業日数　20日"
    label.text_frame.paragraphs[0].runs[0].font.size = Pt(21)
    if count == 2:
        # With no supported content, page 2 must keep page 1 visible.
        empty = deck.slides.add_slide(deck.slide_layouts[6])
        shape = empty.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(20), Pt(20), Pt(48), Pt(48))
        shape._element.xpath("./p:spPr/a:prstGeom")[0].set("prst", "unknownGeometry")
source = BytesIO()
deck.save(source)
out = Path(__file__).resolve().parents[1] / "target/diagnostics"
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1200, "height": 1100})
    url = "http://127.0.0.1:4173/"
    external = []

    def local_only(route):
        if route.request.url.startswith(url):
            route.continue_()
        else:
            external.append(route.request.url)
            route.abort()

    page.route("**/*", local_only)
    page.goto(url)
    # Older workers may not have supplied a diagnostics field.
    assert page.evaluate("async()=> (await import('/presentation.js')).omissions(undefined)") == []
    page.locator("#file").set_input_files(dict(name="report.pptx", buffer=source.getvalue(),
                                              mimeType="application/octet-stream"))
    status, detail = page.locator("#status"), page.locator("#detail")
    expect(status).to_contain_text("一部の要素を省略")
    expect(page.locator("#slide")).to_contain_text("営業日数")
    page.locator("details summary").click()
    report = detail.text_content()
    assert "スライド　図形　ID 3　左上 (100, 200) px" in report, report
    assert "ID 不明　左上 (120, 200) px" in report, report
    assert "private" not in report and "unknownGeometry" not in report, report
    expect(detail.locator("*")).to_have_count(0)
    page.screenshot(path=out/"diagnostics.png", full_page=True)
    page.locator("#next").click()
    expect(status).to_contain_text("2枚目の表示失敗")
    expect(status).to_contain_text("1枚目を表示中")
    expect(status).to_contain_text("一部の要素を省略")
    expect(page.locator("#slide")).to_have_attribute("data-page", "1")
    expect(detail).to_contain_text("ID 3　左上 (100, 200) px")
    page.locator("#next").click()
    expect(page.locator("#slide")).to_have_attribute("data-page", "3")
    expect(detail).to_contain_text("ほかにも省略した要素があります")
    assert detail.text_content().count("図形　ID ") == 16
    page.locator("#next").click()
    expect(page.locator("#slide")).to_have_attribute("data-page", "4")
    expect(detail).not_to_contain_text("省略")
    expect(status).not_to_contain_text("省略")
    assert not external, external
    browser.close()
