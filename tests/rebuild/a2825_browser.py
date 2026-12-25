"""A28-25. Check JPEG with the product worker."""
import os
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread

from playwright.sync_api import sync_playwright

from a23 import CandidateHandler, ROOT, vertical, digest
from a2825 import q, sample, KEY, PATH, Image, BytesIO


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
    raw=q.package(sample())
    assert load_pair(raw, 201) != 'ok' and not svg.count()
    status = load_pair(raw, 202, True)
    assert status == 'ok', (status,page.evaluate('reader.snapshot()'))
    assert page.evaluate('reader.snapshot().compatibility') == dict(
        rules=[KEY], sourceSha256=digest(raw))
    assert notice.is_visible() and 'image/jpg' in notice.inner_text()
    assert svg.count() == 1
    color=Image.open(BytesIO(svg.screenshot())).convert('RGB').getpixel((120,90))
    assert all(abs(a-b)<=3 for a,b in zip(color,(15,45,90))),color
    page.screenshot(path=ROOT/'target/a2825/screens/alias.png')
    for i,doc in enumerate([{**sample(),PATH:b'fake'},sample(count=4)],203):
        assert load_pair(q.package(doc), i, True) != 'ok'
        assert not svg.count() and not notice.count()
    from a2825 import combined
    both = q.package(combined())
    assert load_pair(both, 205, True) == 'ok'
    assert page.evaluate('reader.snapshot().compatibility') == dict(
        rules=['P-WEB-OFF-01/1.0', KEY], sourceSha256=digest(both))
    assert all(m in notice.inner_text() for m in ('外部Webリンクを無効化', 'image/jpg'))
    assert 'PRIVATE_PATH' not in page.content() and not svg.locator('a,[href],[onclick]').count()
    from a2825 import with_table
    table = q.package(with_table())
    assert load_pair(table, 206) != 'ok' and not svg.count()
    assert load_pair(table, 207, True) == 'ok'
    assert page.evaluate('reader.snapshot().compatibility') == dict(
        rules=[KEY], sourceSha256=digest(table))
    assert svg.locator('text').count() == 9 and svg.locator('[data-order]').count() == 10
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
