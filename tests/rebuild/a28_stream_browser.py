"""A28. Compare every displayed pixel to the independently decoded 2:1 PNG."""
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
from a28_stream import large, q, MEDIA
from a2828_png import decode_fixed


def inspect(browser, server):
    folder = ROOT/'target/a28-stream'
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
    doc = large()
    # The pinned reference uses the independent, row-bounded host decoder.
    expected = decode_fixed()
    assert digest(expected) == '88f7971361f87f66a720b303d9a04d723f6d76f36a097fc9d22e1f9caad053aa'
    Image.frombytes('RGBA', (960,540), expected).save(out/'expected.png')
    raw = q.package(doc)
    svg = page.locator('#page > svg')
    report = dict(font=font_identity(), browser=browser.version, input=digest(raw), wasm=digest(WASM.read_bytes()))
    report['reference_rgba'] = digest(expected)

    def open_page(payload, serial, position, mode='openCompatible'):
        return page.evaluate('([d,id,n,m])=>reader[m](new Uint8Array(d),id,n)',
                             [list(payload), serial, position, mode])

    assert open_page(raw, 1, 2, 'openDisplay') != 'ok' and not svg.count()
    for i, pos in enumerate((2,1,2)):
        state = open_page(raw, 2, pos)
        assert state == 'ok', state
        shot = page.evaluate('reader.snapshot()')
        assert shot['position'] == pos and shot['documentId'] == 2
        assert shot["load"] == "compatible" and shot["compatibility"]["rules"] == ["P-PNG-STREAM-01/1.0"]
        assert svg.count() == 1 and not svg.locator('image,foreignObject,script,a,[href]').count()
        data = svg.screenshot(path=out/f'{i}.png')
        image = Image.open(BytesIO(data)).convert('RGBA')
        assert image.size == (960,540), image.size
        pixels = image.tobytes()
        report[str(i)] = dict(page=pos, screenshot=digest(data), rgba=digest(pixels))
        if pos == 2:
            assert pixels == expected, report[str(i)]
        else:
            assert image.getcolors(1) == [(960*540,(255,255,255,255))]
    assert report['0'] == report['2']
    # New document failure must not retain the previous background.
    damaged = {**doc, MEDIA:doc[MEDIA][:-1]+bytes([doc[MEDIA][-1]^1])}
    assert open_page(q.package(damaged), 3, 2) != 'ok'
    assert not svg.count() and not errors, errors
    (out/'report.json').write_text(json.dumps(report,indent=2))
    print('A28 stream',out.relative_to(ROOT))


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
