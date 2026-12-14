"""Run after npm run build and npm run preview. Requires Playwright."""
import os
from playwright.sync_api import sync_playwright, expect

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 360, "height": 720})
    page.goto("http://127.0.0.1:4173/")
    expect(page.locator("output")).to_have_text("接続成功　41 → 42")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    print("Chromium", browser.version, page.locator("output").inner_text())
    page.route("**/miruplex.wasm", lambda route: route.fulfill(status=404))
    page.reload()
    expect(page.locator("output")).to_contain_text("接続失敗　Error: HTTP 404")
    print(page.locator("output").inner_text())
    browser.close()
