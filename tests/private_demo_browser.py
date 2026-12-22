"""Smoke test the deployed private demo using synthetic files only."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

origin = "http://127.0.0.1:3000"
out = Path(__file__).resolve().parents[1]/"target/evidence/private-demo"
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    for width in (390, 1280):
        page = browser.new_page(viewport={"width": width, "height": 900})
        requests, errors = [], []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("request", lambda req: requests.append((req.method, req.url)))
        page.goto(origin)
        expect(page.locator("#slide svg").first).to_be_visible()
        assert not any("/word/" in url for _, url in requests)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=out/f"slides-{width}.png", full_page=True)
        page.get_by_role("link", name="Word", exact=True).click()
        heading = page.locator("article h1")
        expect(heading).to_have_text("海辺の図書室　春の活動報告")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=out/f"word-{width}.png", full_page=True)
        page.locator("#file").set_input_files(dict(name="bad.docx",mimeType="application/octet-stream",buffer=b"bad"))
        expect(page.locator("output")).to_contain_text("開けません")
        expect(page.locator("article")).to_be_hidden()
        page.locator("#file").set_input_files("target/word/sample.docx")
        expect(heading).to_be_visible()
        page.locator("#drop").evaluate("""node => {
          const dataTransfer = new DataTransfer();
          dataTransfer.items.add(new File(['bad'], 'bad.docx'));
          node.dispatchEvent(new DragEvent('drop', {dataTransfer, bubbles:true, cancelable:true}));
        }""")
        expect(page.locator("article")).to_be_hidden()
        page.locator("#sample").click()
        expect(heading).to_be_visible()
        page.get_by_role("link", name="PowerPoint", exact=True).click()
        expect(page.locator("#slide svg").first).to_be_visible()
        assert all(method == "GET" and url.startswith(origin+"/") for method, url in requests), requests
        assert not errors, errors
        page.close()
    browser.close()
    print("PASS", width, "and 390, PPTX → DOCX → PPTX")
