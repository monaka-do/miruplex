"""A28-3. Real Reader/Worker, chart marks and provenance from a derived slide."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
from tempfile import mkdtemp
from threading import Thread
from xml.etree import ElementTree as ET

from playwright.sync_api import sync_playwright

from a23 import CandidateHandler, ROOT, WASM, digest, vertical, font_identity
from a28 import control, q, BAR, DONUT


def inspect(browser, server):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    folder = ROOT/'target/a28'
    folder.mkdir(exist_ok=True)
    out = Path(mkdtemp(prefix='plots-', dir=folder))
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
    doc = control()
    raw = q.package(doc)
    status = page.evaluate('d=>reader.openDisplay(new Uint8Array(d),1,1)', list(raw))
    assert status == 'ok', (status, page.evaluate('reader.snapshot()'))
    svg = page.locator('#page > svg')
    assert svg.get_attribute('viewBox') == '0 0 1280 720'
    assert svg.locator('g[data-chart=bar]').count() == 2
    assert svg.locator('g[data-chart=doughnut]').count() == 1
    page.evaluate('document.fonts.ready')
    # Derive expected marks from the two original chart parts, independent of Rust.
    def vectors(part):
        root = ET.fromstring(doc[part])
        for series in root.findall('.//{*}ser'):
            yield [float(v.text) for v in series.findall('{*}val//{*}pt/{*}v')]
    bars = svg.locator('g[data-chart=bar]')
    for i, values in enumerate(vectors(BAR)):
        group = bars.nth(i)
        rects = group.locator(':scope > rect')
        assert rects.count() == 5
        labels = group.locator('text').all_text_contents()
        for j, value in enumerate(values):
            mark = rects.nth(j)
            assert mark.get_attribute('fill') == ('#81A4CD', '#1E2761')[i]
            height = float(mark.get_attribute('height'))
            assert math.isclose(height, (499.2-56-48)*value/30)
            assert math.isclose(height + float(mark.get_attribute('y')), 499.2-56)
            assert str(int(value)) in labels
    ring = svg.locator('g[data-chart=doughnut]')
    marks = ring.locator(':scope > path')
    assert marks.count() == 4
    values, = vectors(DONUT)
    labels = ring.locator('text').all_text_contents()
    for i, value in enumerate(values):
        mark = marks.nth(i)
        assert mark.get_attribute('fill') == ('#1E2761','#3E7CB1','#81A4CD','#F2A541')[i]
        arcs = mark.get_attribute('d').split(' A')
        assert len(arcs) == 3
        assert math.isclose(float(arcs[1].split(',')[0]), 158)
        assert math.isclose(float(arcs[2].split(',')[0]), 158*.55)
        assert f'{round(value*100/sum(values))}%' in labels
    for part in (BAR,DONUT):
        root = ET.fromstring(doc[part])
        for node in root.findall('.//{*}title//{*}t') + root.findall('.//{*}ser/{*}cat//{*}pt/{*}v'):
            assert node.text in svg.locator('text').all_text_contents()
    assert svg.evaluate("""s=>[...s.querySelectorAll('text')].every(t=>{
        const b=t.getBBox(), f=t.ownerSVGElement;
        return b.x>=0 && b.y>=0 && b.x+b.width<=f.width.baseVal.value+0.01 &&
            b.y+b.height<=f.height.baseVal.value+0.01 && b.width>0;
    })""")
    from a28 import n
    native = n.read(doc, [])['pages'][0]['items']
    wire = [{k:v for k,v in item.items() if k not in ('sources','origin')} for item in native]
    assert page.evaluate("""async items=>{
        const {validateSection} = await import('./view.js');
        const check = value => validateSection(JSON.stringify({
            position:1,kind:"pptx",size:[1280,720],items:value}),1);
        check(items);
        for(const [index,value] of [[0,'cache'],[2,'#bad'],[5,''],[5,'M'.repeat(64)],
                [13,1],[14,0],[18,''],[19,''],[20,31]]) {
            const copy=structuredClone(items);copy[0].chart[index]=value;
            try {check(copy)} catch {continue}
            return false;
        }
        return true;
    }""", wire)
    png = svg.screenshot(path=out/'charts.png')
    assert not errors
    report = dict(browser=browser.version, wasm=digest(WASM.read_bytes()), font=font_identity(),
                  viewport=[1280,800], dpr=1, input=digest(raw), png=digest(png))
    (out/'report.json').write_text(json.dumps(report))
    print('A28-3 plots', out.relative_to(ROOT))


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
