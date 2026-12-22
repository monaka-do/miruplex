"""Exercise the public bundle with the same CSP as Pages, without private files."""
from functools import partial
from io import BytesIO
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.util import Pt
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
import re
from pathlib import Path
from tempfile import mkdtemp
from threading import Thread
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
site = root / "target/pages"
# H3 checks the entire input tree. Timing and memory readings vary per run.
captures = root/"target/evidence"
captures.mkdir(parents=True, exist_ok=True)
out = (Path(mkdtemp(prefix="demo-", dir=captures))
       if os.environ.get("MIRUPLEX_WORK_DEMO_SHOTS") == "1" else captures/"demo")
out.mkdir(parents=True, exist_ok=True)
headers = dict(line.strip().split(": ", 1)
               for line in (site / "_headers").read_text().split("/miruplex.wasm")[0].splitlines()
               if line.startswith("  "))
mib = re.compile(r"^\d+\.\d{2} MiB$")


# CT-107: a cached pre-isolation worker has the same body but no COEP.
# Header-only deployments need a fresh URL all the way from the HTML entry.
def check_asset_urls():
    html = (site / "index.html").read_text()
    revision = re.search(r'demo\.js(\?v=[0-9a-f]{16})"', html).group(1)
    assets = {p.name for p in site.iterdir() if p.suffix in {".js", ".wasm", ".css"}}
    visited = set()

    def visit(name):
        if name in visited:
            return
        visited.add(name)
        if name.endswith((".html", ".js")):
            source = (site / name).read_text()
            for url in re.findall(r"""["'](\./[^"']+)["']""", source):
                ref = urlsplit(url).path[2:]
                if ref in assets:
                    assert url == "./" + ref + revision, url
                    visit(ref)

    visit("index.html")
    assert visited == assets | {"index.html"}, visited
    return revision


revision = check_asset_urls()


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        for name, value in headers.items():
            if self.path == "/probe.worker.js" and name == "Cross-Origin-Embedder-Policy":
                continue
            self.send_header(name, value)
        super().end_headers()


def check_measurement_states(page):
    # CT-106. Control the order of completion, including a late failure.
    page.evaluate("""() => {
        window.pending = [];
        performance.measureUserAgentSpecificMemory = () => new Promise((resolve, reject) =>
            pending.push({resolve, reject}));
    }""")
    measure, result = page.locator("#measure"), page.locator("#app-memory")
    measure.click()
    expect(measure).to_be_disabled()
    expect(result).to_have_text("計測中…")
    page.locator("#next").click()
    expect(page.locator("#slide")).to_have_attribute("data-page", "2")
    expect(result).to_have_text("未計測")
    measure.click()
    page.evaluate("pending[0].resolve({bytes: 1048576})")
    expect(result).to_have_text("計測中…")
    expect(measure).to_be_disabled()
    page.evaluate("pending[1].resolve({bytes: 2621440})")
    expect(result).to_have_text("2.50 MiB")
    measure.click()
    page.locator("#sample").click()
    expect(page.locator("#slide")).to_have_attribute("data-page", "1")
    measure.click()
    page.evaluate("pending[3].resolve({bytes: 4194304})")
    expect(result).to_have_text("4.00 MiB")
    page.evaluate("pending[2].reject(new Error('late'))")
    expect(result).to_have_text("4.00 MiB")
    measure.click()
    page.evaluate("pending[4].reject(new Error('measurement failed'))")
    expect(result).to_have_text("計測失敗")
    expect(measure).to_be_enabled()
    measure.click()
    page.evaluate("pending[5].resolve({bytes: 5242880})")
    expect(result).to_have_text("5.00 MiB")


def check_viewport(page):
    # CT-151. The demo fits 720 CSS pixels in the hero and over 1024 expanded.
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    image = Image.new("RGB", (2048, 1152), "#102B4A")
    draw = ImageDraw.Draw(image)
    for n in range(1, 17):
        draw.rectangle((120*n-48, 1024-52*n, 120*n+48, 1024), fill="#60C9C0")
    png, data = BytesIO(), BytesIO()
    image.save(png, "PNG")
    slide.shapes.add_picture(png, 0, 0, deck.slide_width, deck.slide_height)
    deck.slides.add_slide(deck.slide_layouts[6])
    deck.save(data)
    page.evaluate("""() => {
        window.revoked = [];
        const revoke = URL.revokeObjectURL.bind(URL);
        URL.revokeObjectURL = url => { revoked.push(url); revoke(url); };
        document.querySelector('#panel').requestFullscreen = async () => { throw Error(); };
    }""")
    page.locator("#file").set_input_files(dict(
        name="viewport.pptx", mimeType="application/octet-stream", buffer=data.getvalue()))
    host = page.locator("#slide")
    picture = host.locator("image")

    def check_image(width, old=None):
        if old:
            expect(picture).not_to_have_attribute("href", old)
            assert page.evaluate("url => revoked.includes(url)", old)
        expect(host).to_have_attribute("data-page", "1")
        actual = picture.evaluate("""async node => {
            const image = new Image();
            image.src = node.getAttribute('href');
            await image.decode();
            return image.naturalWidth;
        }""")
        assert actual == width, (actual, width)
        return picture.get_attribute("href")

    normal = check_image(1024)
    page.locator("#full").click()
    expanded = check_image(2048, normal)
    page.screenshot(path=out/"viewport-expanded.png")
    page.keyboard.press("Escape")
    restored = check_image(1024, expanded)
    page.locator("#full").click()
    page.locator("#next").click()
    expect(host).to_have_attribute("data-page", "2")
    assert page.evaluate("url => revoked.includes(url)", restored)
    expect(picture).to_have_count(0)


with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(site))) as server, sync_playwright() as pw:
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    # Recreate the old URL on an isolated page and check that its worker fails.
    stale = browser.new_page()
    old_engine = (site / "engine.js").read_text().replace("probe.worker.js"+revision, "probe.worker.js")
    stale.route("**/engine.js"+revision, lambda route: route.fulfill(
        content_type="application/javascript", body=old_engine))
    stale.goto(url)
    expect(stale.locator("output")).to_contain_text("EngineStopped")
    stale.close()

    for width, height, name in [(1440, 960, "desktop"), (390, 844, "mobile")]:
        page = browser.new_page(viewport={"width":width,"height":height})
        errors, requests = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: requests.append((r.method, r.url)))
        page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
        page.on("console",lambda m: errors.append(m.text[:160]) if m.type=="error" else None)
        if name == "mobile":
            page.add_init_script("Object.defineProperty(performance, 'measureUserAgentSpecificMemory', {value: undefined})")
        page.goto(url)
        assert page.evaluate("crossOriginIsolated")
        slide = page.locator("#slide")
        expect(slide).to_have_attribute("data-page", "1")
        expect(slide).to_contain_text("北アルプスの朝")
        assert ("GET", url+"probe.worker.js"+revision) in requests, requests
        expect(page.locator("#elapsed")).to_contain_text("ms")
        for field in ("memory", "wasm", "images"):
            expect(page.locator("#"+field)).to_have_text(mib)
        assert float(page.locator("#wasm").inner_text().split()[0]) > 0
        result, measure = page.locator("#app-memory"), page.locator("#measure")
        if name == "desktop":
            expect(result).to_have_text("未計測")
            measure.click()
            # Real Chromium measurement may wait until the next garbage collection.
            expect(result).to_have_text(mib, timeout=35000)
            assert float(result.inner_text().split()[0]) > 0
            expect(measure).to_be_enabled()
        else:
            expect(result).to_have_text("計測非対応")
            expect(measure).to_be_hidden()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=out/f"{name}.png",full_page=True)
        page.locator("#next").click()
        expect(slide).to_have_attribute("data-page", "2")
        expect(result).to_have_text("未計測" if name == "desktop" else "計測非対応")
        page.keyboard.press("ArrowRight")
        expect(slide).to_have_attribute("data-page","3")
        page.locator("#full").click()
        page.locator("#panel:fullscreen, #panel.expanded").wait_for()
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
        assert all(m=="GET" and u in {url+n+revision for n in ("probe.worker.js","budget.js","miruplex.wasm")} for m,u in requests),requests
        if name == "desktop":
            requests.clear()
            check_measurement_states(page)
            assert all(m=="GET" and u.startswith(url) for m,u in requests),requests
            check_viewport(page)
        assert not errors,errors
        page.close()
    browser.close()
    server.shutdown()
