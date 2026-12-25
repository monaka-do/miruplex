"""A28-24. Check inert Web links with the product worker."""
import os
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread

from playwright.sync_api import sync_playwright

from a23 import CandidateHandler, ROOT, vertical, digest
from a2824 import q, fixture, RULE as WEB


def inspect(browser, server):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    page = browser.new_page(viewport={'width': 1280, 'height': 800}, device_scale_factor=1,
                            service_workers='block')
    errors = []

    def route(r):
        if r.request.url not in allowed or r.request.method != 'GET':
            errors.append('unexpected request')
            return r.abort()
        r.continue_()

    page.context.route('**/*', route)
    page.on('pageerror', lambda _: errors.append('page error'))
    page.goto(origin+'/#reader')
    page.wait_for_function('!!window.reader')
    svg = page.locator('#page > svg')
    notice = page.locator('[data-pptx-compatibility]')
    def load_pair(raw, serial, compatible=False):
        method = 'openCompatible' if compatible else 'openDisplay'
        return page.evaluate('([raw,id,method])=>reader[method](new Uint8Array(raw),id,1)',
                             [list(raw),serial,method])
    from a289 import duplicate, replace_second, SLIDE
    doc = replace_second(duplicate(), b'')
    edge = fixture()['_rels/s1.xml.rels'].split(b'<Relationship Id="web"')[1].split(b'/>')[0]
    path = 'ppt/slides/_rels/slide1.xml.rels'
    doc[path] = doc[path].replace(b'</Relationships>', b'<Relationship Id="web"'+edge+b'/></Relationships>')
    doc[SLIDE] = doc[SLIDE].replace(b'</a:rPr>', b'<a:hlinkClick r:id="web"/></a:rPr>')
    inert = q.package(doc)
    assert load_pair(inert, 201) != 'ok' and not svg.count()
    status = load_pair(inert, 202, True)
    assert status == 'ok', (status,page.evaluate('reader.snapshot()'))
    assert page.evaluate('reader.snapshot().compatibility') == dict(
        rules=[WEB], sourceSha256=digest(inert))
    assert notice.is_visible() and '外部Webリンクを無効化' in notice.inner_text()
    assert svg.count() == 1 and not svg.locator('a,[href],[onclick]').count()
    svg.click()
    assert len(page.context.pages) == 1 and page.url == origin+'/#reader'
    for leaked in ['PRIVATE_PATH', 'example.invalid']:
        assert leaked not in page.content() and leaked not in str(page.evaluate('reader.snapshot()'))
    page.screenshot(path=ROOT/'target/web-off.png')
    assert load_pair(q.package(fixture(role='image')), 203, True) != 'ok'
    assert not svg.count() and not notice.count()
    assert load_pair(q.package(fixture()), 204, True) == 'ok'
    assert notice.is_visible() and '外部Webリンクを無効化' in notice.inner_text()
    assert not svg.locator('a,[href],[onclick]').count()
    assert not errors
if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    with ThreadingHTTPServer(('127.0.0.1',0),partial(CandidateHandler, directory=str(vertical.SITE))) as server, sync_playwright() as api:
        server.served = []
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            ci = os.environ.get('GITHUB_ACTIONS') == 'true'
            browser = api.chromium.launch(args=['--no-sandbox'], executable_path=(
                None if ci else os.environ.get('CHROME_BIN','/usr/bin/chromium')))
            inspect(browser,server)
            browser.close()
        finally:
            server.shutdown()
