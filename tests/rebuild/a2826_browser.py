"""A28-26. Check axis labels and all ten marks in the browser independently."""
import os
import json
import subprocess
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread

from playwright.sync_api import sync_playwright

from a23 import CandidateHandler, ROOT, vertical, digest, WASM
from a2826 import control, q, vectors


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
    doc = control()
    raw = q.package(doc)
    status = page.evaluate('d=>reader.openDisplay(new Uint8Array(d),1,1)', list(raw))
    assert status == 'ok', (status, page.evaluate('reader.snapshot()'))
    svg = page.locator('#page > svg')
    groups = svg.locator('g[data-chart=line]')
    assert groups.count() == 2
    assert set(map(str, range(0, 5001, 1000))) <= set(svg.locator('text').all_text_contents())
    for i, expected in enumerate(vectors(doc)):
        markers = groups.nth(i).locator('circle')
        assert markers.count() == 5
        for j,(label,v) in enumerate(expected):
            assert label in svg.locator('text').all_text_contents()
            marker = markers.nth(j)
            assert marker.get_attribute('fill') == ['#FF7AB6','#7CE0C3'][i]
            assert abs(float(marker.get_attribute('cx')) - (72+(j+0.5)*507.2/5)) < 0.01
            assert abs(float(marker.get_attribute('cy')) - (367.2-v*323.2/5000)) < 0.01
    assert not errors
    page.evaluate('document.fonts.ready')
    png = svg.screenshot(path=ROOT/'target/a2826.png')
    fonts = sorted(subprocess.check_output(['fc-list', ':', 'family', 'style']).splitlines())
    report = dict(browser=browser.version, wasm=digest(WASM.read_bytes()), input=digest(raw),
                  fonts=digest(b'\n'.join(fonts)+b'\n'), viewport=[1280,800], dpr=1, png=digest(png))
    (ROOT/'target/a2826.json').write_text(json.dumps(report))
    before = svg.evaluate('s=>s.outerHTML')
    original = q.package(control(False, slides=2))
    assert page.evaluate('d=>reader.openDisplay(new Uint8Array(d),2,1)', list(original)) != 'ok'
    assert not svg.count()
    for position in (1, 2):
        assert page.evaluate('([d,i])=>reader.openCompatible(new Uint8Array(d),3,i)',
                             [list(original), position]) == 'ok'
        notice = page.locator('[data-pptx-compatibility]')
        assert notice.is_visible() and '折れ線' in notice.inner_text()
        assert page.evaluate('reader.snapshot().compatibility') == dict(
            rules=['P-LINE-PROFILE-01/1.0'], sourceSha256=digest(original))
        if position == 1:
            assert svg.evaluate('s=>s.outerHTML') == before
            page.screenshot(path=ROOT/'target/a2826-notice.png')
        else:
            assert svg.count() == 1 and not groups.count()
    # Alter only the Worker payload, retaining a positive control for the same frame.
    results = page.evaluate("""async data => {
        let variant;
        window.Worker = class extends Worker {
            constructor(...args) {
                super(...args);
                this.addEventListener("message", ({data}) => {
                    if (!data.source?.startsWith("{")) return;
                    const section = JSON.parse(data.source);
                    const frame = section.items.find(item => item.chart?.[0] === "ppt-line");
                    const c = frame.chart;
                    frame.rect[2] = 500;
                    if (variant === "legend") c[8] = "W".repeat(64);
                    if (variant === "category") c[13] = "W".repeat(64);
                    if (variant === "ticks") { c[3] = 2e11; c[5] = 1e12; }
                    if (variant === "crowded") { c[3] = 200; frame.rect[3] = 160; }
                    data.source = JSON.stringify(section);
                });
            }
        };
        const out = {};
        for (variant of ["fit", "legend", "category", "ticks", "crowded"]) {
            const previous = document.querySelector("#page > svg");
            const result = await reader.openDisplay(new Uint8Array(data), 1, 1);
            out[variant] = [result, Array.from(document.querySelectorAll("#page > svg")).filter(svg => svg !== previous).length];
        }
        return out;
    }""", list(raw))
    assert not errors
    assert results == {'fit': ['ok', 1],
                       **{k: ['viewer:invalid', 0] for k in ('legend', 'category', 'ticks', 'crowded')}}, results
    print('A28-26',browser.version,'2 lines 10 points')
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
