"""A18-1. Compare every slide and test disclosure in DOM, search, AX and console."""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import os
import sys
from pathlib import Path
from tempfile import mkdtemp
from threading import Thread

from playwright.sync_api import sync_playwright

from a18_1 import ROOT, TEXTS, TOKEN, deck, invalid, q
from candidate_browser import CandidateHandler, WASM, font_identity, vertical


def inspect(browser, server, before):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin + p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    base = ROOT/'target/a18-1'
    base.mkdir(parents=True, exist_ok=True)
    out = Path(mkdtemp(prefix='baseline-' if before else 'candidate-', dir=base))
    print(out.relative_to(ROOT))
    report = dict(browser=browser.version, wasm=sha256(WASM.read_bytes()).hexdigest(),
                  font=font_identity(), screens={})
    page = browser.new_page(viewport={'width': 1200, 'height': 800},
                            device_scale_factor=1, service_workers='block')
    log, errors = [], []

    def route(r):
        if r.request.url not in allowed or r.request.method != 'GET':
            errors.append('unexpected request')
            return r.abort()
        r.continue_()

    page.context.route('**/*', route)
    page.context.on('console', lambda msg: log.append(msg.text))
    page.on('pageerror', lambda _: errors.append('page error'))
    page.goto(origin+'/#reader')
    page.wait_for_function('!!window.reader')
    session = page.context.new_cdp_session(page)

    def render(name, doc, number, expect):
        data = q.package(doc)
        seq = len(report['screens']) + 1
        status = page.evaluate('([d,i,n])=>reader.openSection(new Uint8Array(d),i,n)',
                               [list(data), seq, number])
        visible = page.locator('#page')
        tree = json.dumps(session.send('Accessibility.getFullAXTree'))
        if (TOKEN in page.content()+tree+str(log) or errors
                or page.evaluate('word => window.find(word)', TOKEN)):
            raise ValueError(name+' private output or request')
        record = {'sha256': sha256(data).hexdigest(), 'status': status}
        report['screens'][name] = record
        if not expect:
            stops = {'package:invalid', 'structure:invalid', 'structure:unsupported'}
            if before:
                stops = {'package:unsupported'}
            elif name == 'external':
                stops = {'package:forbidden'}
            if status not in stops or visible.locator('svg').count():
                raise ValueError((name, status))
            return
        if status != 'ok':
            raise ValueError((name, status))
        rows = visible.locator('text').evaluate_all('''nodes=>nodes.map(t=>{
            const {x,y,width,height}=t.getBoundingClientRect();
            return [t.textContent,x,y,width,height,getComputedStyle(t).fill]})''')
        if [r[0] for r in rows] != TEXTS[number-1] or any(
                min(x, y) < 0 or min(w, h) <= 0 or x+w > 960 or y+h > 720 for _, x, y, w, h, _ in rows):
            raise ValueError(name+' visible content')
        png = page.screenshot(path=out/(name+'.png'))
        record.update(rows=rows, png=sha256(png).hexdigest())
        return rows, png

    for count in (1, 2):
        for n in range(1, count+1):
            key = f'{count}-{n}'
            ref = render('ref-'+key, deck(count, False), n, True)
            notes = render('notes-'+key, deck(count, True), n, not before)
            if not before and ref != notes:
                raise ValueError('geometry or pixels differ '+key)
    if not before:
        for name, doc in invalid():
            render(name, doc, 1, False)
    page.close()
    if errors or TOKEN in str(log) or set(server.served) != {report['wasm']}:
        raise ValueError('late leak or unexpected request')
    (out/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print('A18-1: baseline 3 references, notes stopped' if before else
          f"A18-1: {len(report['screens'])} screens, E 6/6 F 6/6, no leaks or external requests")


if __name__ == '__main__':
    handler = partial(CandidateHandler, directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as api:
        server.served = []
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            ci = os.environ.get('GITHUB_ACTIONS') == 'true'
            browser = api.chromium.launch(args=['--no-sandbox'], executable_path=(
                None if ci else os.environ.get('CHROME_BIN', '/usr/bin/chromium')))
            inspect(browser, server, '--baseline' in sys.argv)
            browser.close()
        finally:
            server.shutdown()
