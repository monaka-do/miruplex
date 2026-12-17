"""Exercise the public bundle with the same CSP as Pages, without private files."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
site = root / "target/pages"
out = root / "evidence/demo"
out.mkdir(parents=True, exist_ok=True)
csp = (site / "_headers").read_text().split("Content-Security-Policy: ")[1].splitlines()[0]


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Content-Security-Policy", csp)
        super().end_headers()


with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(site))) as server, sync_playwright() as pw:
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    for width, height, name in [(1440, 960, "desktop"), (390, 844, "mobile")]:
        page = browser.new_page(viewport={"width":width,"height":height})
        errors, requests = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: requests.append((r.method, r.url)))
        page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
        page.on("console",lambda m: errors.append(m.text[:160]) if m.type=="error" else None)
        page.goto(url)
        slide = page.locator("#slide")
        expect(slide).to_have_attribute("data-page", "1")
        expect(slide).to_contain_text("北アルプスの朝")
        expect(page.locator("#elapsed")).to_contain_text("ms")
        expect(page.locator("#memory")).to_contain_text("MiB")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=out/f"{name}.png",full_page=True)
        page.locator("#next").click()
        expect(slide).to_have_attribute("data-page", "2")
        page.keyboard.press("ArrowRight")
        expect(slide).to_have_attribute("data-page","3")
        page.locator("#full").click()
        page.wait_for_function("document.fullscreenElement || document.querySelector('.expanded')")
        page.locator("#full").click()
        assert all(m=="GET" and u.startswith(url) for m,u in requests),requests
        requests.clear()
        page.locator("#file").set_input_files(site/"alps.pptx")
        expect(slide).to_have_attribute("data-page","1")
        expect(page.locator("output")).to_have_text("alps.pptx")
        page.evaluate("""()=>{const t=new DataTransfer();t.items.add(new File(['bad'],'wrong.txt'));
            window.dispatchEvent(new DragEvent('drop',{dataTransfer:t}));}""")
        expect(page.locator("#notice")).to_contain_text(".pptx")
        # Opening another document starts a fresh worker; only static engine GETs are expected.
        assert all(m=="GET" and u in {url+n for n in ("probe.worker.js","budget.js","miruplex.wasm")} for m,u in requests),requests
        assert not errors,errors
        page.close()
    browser.close()
    server.shutdown()
