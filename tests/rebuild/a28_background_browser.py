"""CT-367. A PNG background must fill only its own slide."""
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
from tempfile import mkdtemp
from threading import Thread
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright
from a23 import CandidateHandler, ROOT, WASM, font_identity, digest, vertical
from a28_background import sample, q, MEDIA


def inspect(browser, server):
    folder = ROOT/'target/bg28'
    folder.mkdir(exist_ok=True)
    out = Path(mkdtemp(prefix='screens-', dir=folder))
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    page = browser.new_page(viewport={'width':1440,'height':900}, device_scale_factor=1,
                            service_workers='block')
    errors = []

    def route(r):
        if r.request.url not in allowed or r.request.method != 'GET':
            errors.append('unexpected request')
            return r.abort()
        r.continue_()

    page.context.route('**/*',route)
    page.on('pageerror',lambda _:errors.append('page error'))
    page.goto(origin+'/#reader')
    page.wait_for_function('!!window.reader')
    doc = sample()
    raw = q.package(doc)
    svg = page.locator('#page > svg')
    report = dict(font=font_identity(), browser=browser.version, input=digest(raw), wasm=digest(WASM.read_bytes()))
    for i, pos in enumerate((2,1,2)):
        state = page.evaluate('([d,n])=>reader.openCompatible(new Uint8Array(d),1,n)', [list(raw),pos])
        assert state == 'ok', state
        shot = page.evaluate('reader.snapshot()')
        assert shot['position'] == pos and shot['load'] == 'compatible'
        data = svg.screenshot(path=out/f'{i}.png')
        report[str(i)] = digest(data)
        image = Image.open(BytesIO(data)).convert('RGB')
        assert image.size == (1280,720), image.size
        if pos == 2:
            for x, color in [(0,(255,0,0)), (640,(0,0,255))]:
                assert image.crop((x,0,x+640,720)).getcolors() == [(640*720,color)]
        else:
            assert svg.locator('text').count() > 0
    assert report['0'] == report['2']
    doc[MEDIA] = doc[MEDIA][:-1]
    state = page.evaluate('d=>reader.openCompatible(new Uint8Array(d),2,2)', list(q.package(doc)))
    assert state != 'ok' and not svg.count() and not errors
    (out/'report.json').write_text(json.dumps(report,indent=2))
    print('CT-367',out.relative_to(ROOT))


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
