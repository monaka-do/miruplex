"""CT-361. Exact visible paint order and disjoint surfaces on a single slide."""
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
from a23 import CandidateHandler, ROOT, WASM, digest, vertical
from a2827 import expected, pair, q, SLIDE, n


def inspect(browser, server):
    folder = ROOT/'target/a2827'
    folder.mkdir(exist_ok=True)
    out = Path(mkdtemp(prefix='screens-', dir=folder))
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    page = browser.new_page(viewport={'width':1024,'height':1280}, device_scale_factor=1,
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
    items=n.read(pair('table'),[])['pages'][0]['items']
    for item in items:
        del item['origin'],item['sources']
    assert page.evaluate("""async items=>{
        const {validateSection} = await import('./view.js');
        const section = {position:1,kind:'pptx',size:[793.92,1122.24],items};
        const check=s=>validateSection(JSON.stringify(s),1);
        check(section);
        for (const edit of [i=>delete i.cellBorder, i=>i.cellBorderEmu=1,
            i=>i.cellBorderEmu=6351, i=>i.cellBorderEmu="6350"]) {
            const s=structuredClone(section);
            edit(s.items[0]);
            try {check(s)} catch {continue}
            return false;
        }
        return true;
    }""",items)
    svg = page.locator('#page > svg')
    report = dict(chromium=browser.version, viewport=[1024,1280], dpr=1, wasm=digest(WASM.read_bytes()))
    shots = {}
    boxes = list(expected())
    for serial, mode in enumerate(('photo','table','both','reverse'),1):
        raw = q.package(pair(mode))
        state = page.evaluate('([d,id])=>reader.openDisplay(new Uint8Array(d),id,1)',[list(raw),serial])
        assert state=='ok', (state,mode)
        page.evaluate('document.fonts.ready')
        assert not svg.locator('[textLength]').count()
        actual = svg.locator('[data-order]').evaluate_all("""els=>els.map(e=>
            ['x','y','width','height'].map(k=>Number(e.getAttribute(k))))""")
        rows = {'photo':boxes[:1],'table':boxes[1:],'both':boxes,'reverse':boxes[1:]+boxes[:1]}[mode]
        for row,(box,_) in zip(actual,rows,strict=True):
            assert all(abs(x-y)<.01 for x,y in zip(row,box,strict=True))
        if mode != 'photo':
            assert svg.locator('text').count()==9
            widths = svg.locator('rect[stroke="#B8AFA0"]').evaluate_all(
                "nodes=>nodes.map(n=>Number(n.getAttribute('stroke-width')))")
            assert widths == [6350/9525]*9
        png = svg.screenshot(path=out/f'{mode}.png')
        shots[mode] = Image.open(BytesIO(png)).convert('RGB')
        report[mode] = dict(input=digest(raw),png=digest(png))
    a = shots['both']
    assert a.getpixel((20,20)) == (11,55,99)
    assert a.getpixel((313,445)) == (89,168,120)
    assert a.tobytes()==shots['reverse'].tobytes()
    for mode,region in [('photo',(0,0,794,596)),('table',(0,757,794,922))]:
        assert a.crop(region).tobytes()==shots[mode].crop(region).tobytes()
    damaged=q.edit(pair(),SLIDE,'id="41"','id="2"')
    assert page.evaluate('d=>reader.openDisplay(new Uint8Array(d),5,1)',list(q.package(damaged)))!='ok'
    assert not svg.count() and not errors
    (out/'report.json').write_text(json.dumps(report,indent=2))
    print('A28-27',out.relative_to(ROOT))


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
