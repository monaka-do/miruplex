"""Local-only regression. Pass the original PPTX and then the PowerPoint resave."""
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
site = root / "target/pages"
csp = (site / "_headers").read_text().split("Content-Security-Policy: ")[1].splitlines()[0]


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Content-Security-Policy", csp)
        super().end_headers()


with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(site))) as server, sync_playwright() as pw:
    Thread(target=server.serve_forever, daemon=True).start()
    browser=pw.chromium.launch(executable_path=os.getenv('CHROME_BIN'))
    page=browser.new_page(viewport={'width':1440,'height':1050})
    page.on('pageerror',lambda err:print(str(err)[:120]))
    page.on('console',lambda m:print(m.text[:120]) if m.type=='error' else None)
    page.goto(f'http://127.0.0.1:{server.server_port}/')
    slide=page.locator("#slide")
    expect(slide).to_have_attribute("data-page","1")
    for path, count, allowed in [
        (Path(sys.argv[1]), 34, {24,25,27,29,30}),
        (Path(sys.argv[2]), 53, set()),
    ]:
        page.locator("#file").set_input_files(path)
        expect(page.locator("output")).to_have_text(path.name)
        expect(page.locator("#count")).to_have_text(str(count))
        failed = set()
        for i in range(1, count + 1):
            page.locator("#page").fill(str(i))
            page.locator("#page").press("Enter")
            page.wait_for_function("""n=>document.querySelector('#slide').dataset.page===n ||
                document.querySelector('#status').textContent.startsWith(n+'枚目の表示失敗')""", arg=str(i))
            if slide.get_attribute("data-page") != str(i):
                failed.add(i)
                continue
            if count == 53 and i == 33:
                expect(slide.locator("ellipse")).to_have_count(24)
                assert slide.locator("path").count() >= 60
                expect(slide).to_contain_text("福岡")
            if count == 53 and i == 34:
                expect(slide.locator("path[stroke='#dddde6']")).to_have_count(36)
                expect(slide).to_contain_text("x7")
                expect(slide).to_contain_text("A   40")
                assert slide.locator("path").count() >= 60
            if count == 53 and i == 42:
                for name in ["Mali  4", "Cameroon  3", "Niger  5", "Uganda  4",
                             "Eritrea  5", "Kenya  6", "Côte d'Ivoire  7", "Benin  5",
                             "Morocco  4", "Rwanda  5", "100%", "Powered by Bing"]:
                    expect(slide).to_contain_text(name)
                expect(slide.locator("path[stroke-width='0.45']")).to_have_count(58)
                expect(slide.locator("line[stroke='#cf5147']")).to_have_count(1)
            if count == 53 and i == 43:
                for color in ("#c00000", "#00b050", "#7030a0"):
                    assert slide.locator(f'path[fill="{color}"]').count() >= 2
                assert slide.locator("path[d*='C']").count() > 0
            if count == 53 and i == 44:
                expect(slide.locator("image")).to_have_count(1)
                assert slide.locator("path[opacity]").count() > 0
                expect(slide).to_contain_text("Microsoft Excel Worksheet")
            if i == 16:
                assert slide.locator("path").count() >= 3
            if i == 17:
                assert slide.locator("ellipse").count() >= 12
            if count == 53 and i in (50, 52):
                expect(slide.locator("image")).to_have_count(1 if i == 50 else 2)
            if count == 53 and i in (27, 37, 39, 40, 41, 49):
                labels = {
                    27: ("A1", "B1", "C1", "D1"),
                    37: ("バブル", "株価"),
                    39: ("Waterfall", "Chart Title"),
                    40: ("Best", "Worst", "First", "Sixth"),
                    41: ("Thing 4", "BoxWhisker"),
                    49: ("2026/12/16", "フッターのテキスト", "49"),
                }
                for label in labels[i]:
                    expect(slide).to_contain_text(label)
            if count == 53 and i == 18:
                expect(slide.get_by_text("SVG", exact=True)).to_be_visible()
                expect(slide.locator("ellipse[fill='#7030a0']")).to_be_visible()
            if count == 53 and i in (25, 26):
                expect(slide.get_by_text("Second para" if i == 25 else "ParentA", exact=True)).to_be_visible()
                assert slide.locator("path[stroke-width]").evaluate_all("""paths=>paths.some(p=>
                    p.getAttribute('stroke') !== 'none' && p.getCTM().a*p.getAttribute('stroke-width') > 0.5)""")
        print(count, sorted(failed))
        assert not failed - allowed
    browser.close()
