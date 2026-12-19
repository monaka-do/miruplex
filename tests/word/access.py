"""W4 keyboard and accessibility tree checks against the built Word site."""
from functools import partial
from http.server import ThreadingHTTPServer
import os
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from check import OUT, SITE, Quiet, docx, sample


def wide_table():
    body = ('<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
            '<w:r><w:t>地域の活動報告と今後の予定</w:t></w:r></w:p>'
            f'<w:p><w:r><w:t>{"a" * 120}</w:t></w:r></w:p><w:tbl>')
    for name, flag in (("項目", ""), ("実績", ' w:val="0"'), ("計画", ' w:val="1"')):
        body += f"<w:tr><w:trPr><w:tblHeader{flag}/></w:trPr>"
        for i in range(1, 10):
            body += f"<w:tc><w:p><w:r><w:t>{name}{i}</w:t></w:r></w:p></w:tc>"
        body += "</w:tr>"
    return docx(body + "</w:tbl>")


def exercise(page, origin, name):
    page.goto(origin)
    page.on("filechooser", lambda _: None)  # Keep interception enabled across both openings.
    picker = page.locator("input")
    status = page.get_by_role("status")
    expect(status).to_have_attribute("aria-atomic", "true")
    page.keyboard.press("Tab")

    def select(blob, result):
        expect(picker).to_be_focused()
        with page.expect_file_chooser(timeout=4000) as chooser:
            page.keyboard.press("Enter")
        chooser.value.set_files(dict(name="test.docx", mimeType="application/octet-stream", buffer=blob))
        expect(status).to_contain_text(result)

    select(wide_table(), "簡易表示")
    expect(page.get_by_role("heading", level=1)).to_have_text("地域の活動報告と今後の予定")
    expect(page.get_by_role("columnheader")).to_have_count(9)
    expect(page.locator("th[scope=col]")).to_have_count(9)
    expect(page.get_by_role("cell")).to_have_count(18)
    assert page.evaluate("""() => {
        const blocks = [...document.querySelectorAll("header, #help, output, article > *")];
        return document.documentElement.scrollWidth <= innerWidth &&
          blocks.every((el, i) => el.scrollHeight <= el.clientHeight &&
            (el.matches("section") || el.scrollWidth <= el.clientWidth) &&
            (!i || blocks[i-1].getBoundingClientRect().bottom <= el.getBoundingClientRect().top));
    }""")
    page.keyboard.press("Tab")
    section = page.get_by_role("region", name="本文3番目の表")
    expect(section).to_be_focused()
    page.screenshot(path=OUT / f"access-{name}.png", full_page=True)
    assert section.evaluate("s => s.scrollWidth > s.clientWidth && s.scrollLeft === 0")
    for _ in range(24):
        page.keyboard.press("ArrowRight")
    expect(page.get_by_role("cell", name="計画9")).to_be_in_viewport(ratio=0.95)
    page.keyboard.press("Shift+Tab")
    select(sample(), "簡易表示")
    expect(page.get_by_role("cell")).to_have_count(9)
    expect(page.get_by_role("columnheader")).to_have_count(0)
    # Two real keyboard openings above exercise selection and reselection.
    # Avoid Chromium's repeated file dialog suppression for the status checks.
    for blob, result in ((docx("<w:p><w:r><w:drawing/></w:r></w:p>"), "部分表示"),
                         (b"invalid", "開けません")):
        picker.set_input_files(dict(name="test.docx", mimeType="application/octet-stream", buffer=blob))
        expect(status).to_contain_text(result)
    expect(page.locator("article")).to_be_hidden()
    print("W4", name, "passed")


def check():
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(SITE))) as http, sync_playwright() as pw:
        Thread(target=http.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        # Model the CSS viewport and pixel density of a 1100x880 desktop at 200%.
        for width, height, scale in ((390, 880, 1), (1100, 880, 1), (550, 440, 2)):
            page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=scale)
            exercise(page, f"http://127.0.0.1:{http.server_port}/", width)
            page.close()
        browser.close()
        http.shutdown()


if __name__ == "__main__":
    check()
