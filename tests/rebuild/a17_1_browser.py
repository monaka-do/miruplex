"""A17-1: compare Reader output and catch private-data leaks on loopback."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
import os
import sys
from threading import Thread

from playwright.sync_api import sync_playwright

from a17_1 import AUTHOR, BODY, ROOT, check, digest, fixture, pack, rejected
from candidate_browser import CandidateHandler, WASM, font_identity, vertical


def inspect(browser, server, before):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin + p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    out = ROOT/'target/a171'/('before' if before else 'candidate')
    out.mkdir(parents=True, exist_ok=True)
    report = dict(browser=browser.version, wasm=digest(WASM.read_bytes()), font=font_identity())
    log, errors = [], []
    page = browser.new_page(viewport={'width': 1280, 'height': 880},
                            device_scale_factor=1, service_workers='block')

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
    seq = 0
    markers = [AUTHOR, BODY]

    def render(name, data, accept):
        nonlocal seq
        seq += 1
        status = page.evaluate('([d,i])=>reader.openSection(new Uint8Array(d),i,1)', [list(data),seq])
        visible = page.locator('#page')
        tree = json.dumps(session.send('Accessibility.getFullAXTree'))
        check(not any(marker in page.content()+tree+str(log) for marker in markers), name)
        check(not errors and page.evaluate('typeof globalThis.a171==="undefined"'), name)
        report[name] = {'sha256':digest(data), 'status':status}
        if not accept:
            stopped = {'package:invalid', 'package:forbidden',
                       'structure:invalid', 'structure:unsupported'}
            if before:
                stopped = {'package:unsupported', 'structure:unsupported'}
            elif name == 'external':
                stopped = {'package:forbidden'}
            elif name in {'visible', 'visible-element'}:
                stopped = {'structure:unsupported'}
            check(status in stopped and not visible.locator('svg').count(), (name,status))
            return
        check(status=='ok', (name,status))
        cells = visible.locator('svg[data-order]').evaluate_all('''nodes=>nodes.map(box=>{
            const text=box.querySelector('text');
            const bg=box.querySelector('rect');
            const attr=k=>Number(box.getAttribute(k));
            const r=text.getBoundingClientRect();
            return [attr('x'),attr('y'),attr('width'),attr('height'),text.textContent,
                    text.getAttribute('fill'),bg.getAttribute('fill'),bg.getAttribute('stroke'),
                    r.width>0 && r.height>0];
        })''')
        expected = [[0,0,80,24,'7','#000000','none',None,True],
                    [160,48,80,24,'9','#000000','none',None,True]]
        check(cells==expected[:int(name[-1])], ('visible cells',name))
        png = visible.screenshot(path=out/(name+'.png'))
        report[name]['png'] = digest(png)
        return visible.inner_html(), png

    for n in (1,2):
        base = render(f'base{n}', pack(fixture(n,False)), True)
        values = page.locator('#page text').all_text_contents()
        check(values==['7','9'][:n], ('control',n,len(values)))
        notes = render(f'notes{n}', pack(fixture(n)), not before)
        if not before:
            check(base==notes, ('DOM or PNG difference',n))
        if n == 1 and not before:
            from a22 import COMMENTS, FONT, VML, edit, private_parts
            markers.extend([FONT, '_x0000_s1025'])
            rich = edit(private_parts(), COMMENTS, 'Tahoma', FONT)
            rich = edit(rich, COMMENTS, '<author></author>', f'<author>{AUTHOR}</author>')
            rich = edit(rich, COMMENTS, '</r></text>', f'</r><r><t>{BODY}</t></r></text>')
            check(base == render('rich1', pack(rich), True), 'A22 private note changed DOM or PNG')
            render('rich-visible', pack(edit(rich, VML, 'visibility:hidden', 'visibility:visible')), False)
            render('rich-event', pack(edit(rich, VML, '<div ', '<div onclick="globalThis.a171=1" ')), False)
    for name,data in rejected():
        render(name,data,False)
    check(server.served and set(server.served)=={report['wasm']}, 'worker module')
    page.close()
    check(not errors and not any(m in str(log) for m in markers), 'late leak')
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(f'A17-1: {seq} Reader checks, no leaks, execution or external requests')


if __name__ == '__main__':
    handler = partial(CandidateHandler, directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0), handler) as server, sync_playwright() as api:
        server.served = []
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            ci = os.environ.get('GITHUB_ACTIONS') == 'true'
            browser = api.chromium.launch(args=['--no-sandbox'], executable_path=(
                None if ci else os.environ.get('CHROME_BIN','/usr/bin/chromium')))
            inspect(browser,server,'--baseline' in sys.argv)
            browser.close()
        finally:
            server.shutdown()
