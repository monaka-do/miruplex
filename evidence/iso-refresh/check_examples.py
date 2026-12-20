"""Supplementary business examples. Only the three synthetic documents from examples.py."""
from pathlib import Path
import sys
import os
import json
from hashlib import sha256
from threading import Thread
from functools import partial
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect

D = Path(__file__).resolve().parent
ROOT = D.parents[1]
sys.path.insert(0, str(ROOT / 'tests/ooxml'))
from preview import ASSETS, COOKIE, Handler, SITE

OUT = ROOT / "target/iso-refresh/examples"
files = {'docx': 'plan.docx', 'xlsx': 'tracker.xlsx', 'pptx': 'meeting.pptx'}


def test(browser, url, width, stage):
    results = []
    ctx = browser.new_context(viewport=dict(width=width, height=1900), service_workers='block')
    ctx.add_cookies([dict(name=COOKIE[0], value=COOKIE[1], url=url, httpOnly=True, sameSite='Strict')])
    errors = []

    def guard(route):
        if route.request.method == 'GET' and route.request.url in {url + a for a in ASSETS}:
            return route.continue_()
        errors.append('network')
        route.abort()

    ctx.route('**/*', guard)
    page = ctx.new_page()
    page.on('pageerror', lambda _: errors.append('script'))
    assert page.goto(url).status == 200
    root = page.locator('#preview')
    for ext, name in files.items():
        blob = (OUT/name).read_bytes()
        page.locator('#file').set_input_files(dict(name=name, buffer=blob, mimeType='application/octet-stream'))
        expected = 'ready' if stage == 'green' else 'error'
        expect(page.locator('#status')).to_have_attribute('data-state', expected, timeout=15000)
        if stage == 'red':
            assert not root.text_content()
        elif ext == 'docx':
            expect(root.locator('.word-page')).to_have_count(2)
            expect(root.locator('.word-page').nth(1)).to_contain_text('付録　初日の担当表')
            expect(root.locator('p').nth(1)).to_have_css('text-align','center')
            expect(root.locator('p').nth(4)).to_have_css('text-indent', '21.3333px')
        elif ext == 'xlsx':
            page.locator('#range').fill('A1:F8')
            page.locator('#apply').click()
            expect(page.locator('#status')).to_have_attribute('data-state', 'ready')
            rows = root.locator('tbody tr')
            expect(rows).to_have_count(8)
            assert [rows.nth(k).locator('td').nth(3).text_content() for k in range(2,7)] == [
                'TRUE','TRUE','FALSE','FALSE','TRUE']
            expect(rows.nth(2).locator('td').last).to_have_css('font-style', 'italic')
            expect(rows.nth(7)).to_contain_text('18')
        else:
            labels = root.locator('.slide-label')
            expect(labels).to_have_count(12)
            assert '継続可否を判断' in labels.all_text_contents()
            assert not any('図形 ' in v and not '個' in v for v in root.locator('p').all_text_contents())
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert root.evaluate('e=>e.scrollHeight<=e.clientHeight+1')
        page.screenshot(path=OUT/f"{stage}-{ext}-{width}.png", full_page=True)
        results.append([ext, width, expected, sha256(blob).hexdigest()])
    assert not errors
    ctx.close()
    return results


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
    report = dict(browser=browser.version)
    for stage, site in [('red', OUT.parent/'before'), ('green', SITE)]:
        hashes = {f.name:sha256(f.read_bytes()).hexdigest() for f in site.iterdir() if f.is_file()}
        assert hashes == json.loads((D/stage/'result.json').read_text())['assets']
        with ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(site))) as srv:
            Thread(target=srv.serve_forever,daemon=True).start()
            url=f'http://127.0.0.1:{srv.server_port}/'
            report[stage]=[test(browser,url,width,stage) for width in [390,1100]]
            srv.shutdown()
        print(stage, 'checked', 6, flush=True)
    browser.close()
    (OUT/'examples.json').write_text(json.dumps(report,indent=2))
