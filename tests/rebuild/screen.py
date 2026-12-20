"""R3 synthetic Reader acceptance. Frozen controls are independent of the renderer."""
from base64 import b64encode
from collections import Counter
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from importlib.metadata import version
from io import BytesIO
import json
import os
from threading import Thread

from PIL import Image
from playwright.sync_api import sync_playwright

from candidate_browser import CandidateHandler, R0_FONT, ROOT, WASM, browser_font, font_identity, vertical
from load import COMPACT, EARLY, ensure, fixed_controls, pack

REPORT = ROOT / 'target/rc3/screen.json'
SHOTS = REPORT.parent / 'screen'
SOURCE = {'w': 'word/document.xml', 's': 'xl/worksheets/sheet1.xml', 'p': 'ppt/slides/slide1.xml'}
EXPECTED = {
    'row1/cell1': ('word', 1, 1, 1), 'row1/cell2': ('word', 1, 2, 1),
    'Sheet1/D7': ('excel', 7, 4, 0), 'Sheet1/A8': ('excel', 8, 1, 0),
    'Sheet1/C7': ('excel', 7, 3, 0), 'slide1/shape2': ('pptx', 0, 0, 0),
}

# One completed operation. Wait one extra animation frame to include presentation
# of the new SVG. These timings exclude test transport, setup and screenshots.
OPEN = """async ([encoded,id])=>{
    const bytes=Uint8Array.from(atob(encoded), c=>c.charCodeAt(0));
    const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
    const before=reader.snapshot().generation;
    const previous=document.querySelector('#page > svg');
    const start=performance.now();
    const result=await reader.open(bytes,id,1);
    await frame(); await frame();
    const ms=performance.now()-start;
    const svg=document.querySelector('#page > svg');
    return {result,before,ms,state:reader.snapshot(),changed:svg!==previous,
            text:svg?.textContent,box:svg?[svg.getBoundingClientRect().width,svg.getBoundingClientRect().height]:null};
}"""

OBSERVE = """()=>{
    const host=document.getElementById('page'), sel=getSelection();
    const bounds=r=>[r.x,r.y,r.width,r.height];
    const box=node=>bounds(node.getBoundingClientRect());
    const selected=node=>{
        sel.removeAllRanges();sel.selectAllChildren(node);
        const value=sel.toString();sel.removeAllRanges();return value;
    };
    const rows=Array.from(host.querySelectorAll('svg>svg'),g=>{
        const t=g.querySelector('text'),r=g.querySelector('rect');
        const style=t?getComputedStyle(t):null;
        const letters=t?Array.from(t.textContent,(_,i)=>{
            const extent=t.getExtentOfChar(i),m=t.getScreenCTM();
            const a=new DOMPoint(extent.x,extent.y).matrixTransform(m);
            const b=new DOMPoint(extent.x+extent.width,extent.y+extent.height).matrixTransform(m);
            return [a.x,a.y,b.x,b.y];
        }):[];
        return {kind:g.dataset.kind,order:+g.dataset.order,row:+g.dataset.row||0,
                col:+g.dataset.column||0,span:+g.dataset.span||0,box:box(r),frame:box(g),
                fill:r.getAttribute('fill'),text:t?.textContent??'',selection:t?selected(t):'',
                font:style?.fontFamily,size:style?.fontSize,glyph:t?box(t):null,letters};
    });
    return {rows,selection:selected(host),text:host.textContent,children:host.childElementCount,
            page:box(host.firstElementChild),state:reader.snapshot()};
}"""


def open_document(page, server, encoded, ident, expected):
    before = len(server.served)
    result = page.evaluate(OPEN, [encoded, ident])
    state = result['state']
    ensure(result['result'] == 'ok' and result['changed'] and result['box'] == [960, 720]
           and result['text'] == expected and state['documentId'] == ident
           and state['position'] == state['requested'] == 1 and state['load'] == 'strict'
           and state['committed'] == state['generation'] > result['before']
           and state['history'] > 0 and state['executions'] == state['releases'] == len(server.served)
           and state['peak'] <= state['budget'] and 0 < state['lastWasmBytes'] <= 64 << 20
           and state['live'] == state['queue'] == 0 and 0 < state['reserved'] <= state['budget'],
           ('reader did not commit', ident, result['result'], state))
    ensure(len(server.served) == before + 1, 'expected one fresh WASM response per request')
    return state, result['ms']


def near(actual, expected):
    return len(actual) == len(expected) and all(abs(a-b) <= .5 for a, b in zip(actual, expected))


def measured(item, logical, text, box, order, image):
    x,y,w,h = item['box']
    title = logical == 'slide1/shape2'
    bg = (204, 0, 0) if title else (255, 255, 255)
    structure = (item['order'] == order and near(item['box'], box) and near(item['frame'], box))
    correct = (item['kind'],item['row'],item['col'],item['span']) == EXPECTED[logical]
    corners = [(round(x+2), round(y+2)), (round(x+w-3), round(y+h-3))]
    appearance = (item['fill'] == ('#CC0000' if title else 'none')
                  and all(image.getpixel(p) == bg for p in corners))
    if title:
        appearance &= all(image.getpixel(p) == bg for p in [(110,60),(450,120),(470,52),(105,139)])
        appearance &= all(image.getpixel(p) == (255,255,255)
                          for p in [(95,60),(110,47),(480,60),(110,144)])
    if not text:
        ensure(correct and structure and appearance and not item['text'] and not item['glyph']
               and image.crop((161,145,239,167)).getcolors(1) == [(78*22,bg)], 'empty C7')
        return None
    gx,gy,gw,gh = item['glyph']
    contained = x <= gx < gx+gw <= x+w and y <= gy < gy+gh <= y+h
    ink = []
    for left,top,right,bottom in item['letters']:
        region = image.crop((round(left), round(top), round(right), round(bottom)))
        # Black on white, white on red. Check ink for every character independently.
        lo,hi = region.getextrema()[1]
        ink.append(hi if title else 255-lo)
    displayed = (correct and contained and item['text'] == text and len(ink) == len(text)
                 and min(ink) > 64)
    structure &= item['selection'] == text
    appearance &= (item['font'].strip('"') == 'Liberation Sans' and item['size'] == '16px')
    return dict(id=logical, order=order, ink=ink, D=displayed, S=displayed and structure,
                V=displayed and appearance, Q=displayed and structure and appearance)


def counts(scores):
    n = len(scores)
    result = {k:sum(r[k] for r in scores) for k in 'DSVQ'}
    d = result['D']
    return dict(N=n, **result, E=100*d/n if n else None, F=100*result['Q']/d if d else None,
                excluded=n-d, unchecked=0, extra=0, duplicates=0, forbidden=0)


def inspect(page, session, key, kind, control, state):
    obs = page.evaluate(OBSERVE)
    obs['ax'] = vertical.a11y(session)
    wanted = control['display']
    texts = [row[1] for row in wanted]
    ensure(obs['state'] == state and obs['children'] == 1 and obs['ax'] == texts
           and obs['page'] == [0,0,960,720] and obs['text'] == ''.join(texts)
           and ''.join(obs['selection'].split()) == obs['text'], (key,'AX/selection/state'))
    if kind == 's':
        wanted = [['Sheet1/C7', '', [160,144,80,24]], *wanted]
    ensure(len(obs['rows']) == len(wanted), (key,'missing or duplicate items'))
    png = page.screenshot()
    filename = key.replace('/', '-') + '.png'
    (SHOTS/filename).write_bytes(png)
    image = Image.open(BytesIO(png)).convert('RGB')
    ensure(image.size == (1280,880), 'viewport')
    scores = []
    for order,(row,(logical,text,box)) in enumerate(zip(obs['rows'],wanted)):
        score = measured(row, logical, text, box, order, image)
        if score is not None:
            scores.append(score)
    ensure(len(scores) == len(texts) and all(s['Q'] for s in scores), (key,scores))
    part = SOURCE[kind]
    return dict(sha256=control['sha256'], profile=control['profile'], part=part,
                partSha256=control['retained'][part], png=filename, pngSha256=sha256(png).hexdigest(),
                observed=obs, elements=scores, metrics=counts(scores))


def timed(page, server, encoded, ident, text):
    # First = new document ID. Repeat = same ID and position. The harness page
    # and browser stay open. Each request creates a fresh Worker and instance.
    durations = {'first':[], 'repeat':[]}
    for i in range(30):
        for turn,bucket in enumerate(durations.values(),1):
            state, duration = open_document(page, server, encoded, ident+i, text)
            ensure(state['history'] == turn, 'history not reset or stale')
            bucket.append(duration)
    result = {}
    for name,values in durations.items():
        p95 = sorted(values)[28]
        ensure(len(values) == 30 and 0 < min(values) <= p95 <= 1000 and max(values) <= 10000,
               ('timing ms', ident, name, p95, max(values)))
        result[name] = dict(ms=values, p95=p95)
    return result


def exercise(browser, server, report):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin + path:path for path in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    errors, calls = [], Counter()
    page = browser.new_page(viewport=dict(width=1280,height=880), device_scale_factor=1,
                            service_workers='block')

    def route(r):
        if r.request.url not in allowed or r.request.method != 'GET':
            errors.append('unapproved request')
            return r.abort()
        calls[allowed[r.request.url]] += 1
        r.continue_()

    page.context.route('**/*', route)
    page.on('pageerror', lambda _: errors.append('script failure'))
    page.on('websocket', lambda _: errors.append('websocket'))
    page.goto(origin + "/#reader")
    ensure(page.evaluate("typeof window.viewer === 'undefined'"), "legacy page active")
    page.wait_for_function('!!window.reader', timeout=5000)
    ensure(page.evaluate('[devicePixelRatio,visualViewport.scale,scrollX,scrollY]') ==
           [1,1,0,0], 'zoom')
    session = page.context.new_cdp_session(page)
    report['platformFont'] = browser_font(page, session)
    samples, controls = fixed_controls()
    for index,(key,kind) in enumerate((EARLY | COMPACT).items(), 1):
        control = controls[key]
        blob = b64encode(pack(samples[key])).decode()
        text = ''.join(row[1] for row in control['display'])
        state, _ = open_document(page, server, blob, index, text)
        report['documents'][key] = inspect(page, session, key, kind, control, state)
        if key in EARLY:
            report['timing'][key] = timed(page, server, blob, 100*index, text)
    for group,keys,n in [('early',EARLY,5),('compact',COMPACT,10)]:
        scores = [r for k in keys for r in report['documents'][k]['elements']]
        report[group] = counts(scores)
        ensure(report[group]['Q'] == n, group)
    reset = page.evaluate('()=>{reader.clear();return reader.snapshot()}')
    ensure(reset['live'] == reset['reserved'] == reset['queue'] == 0, 'uncleared Reader')
    page.close()
    ensure(not errors and len(server.served) == 189 and set(server.served) == {report['wasm']},
           (errors, 'unexpected WASM response', len(server.served)))
    report['requests'] = dict(responses=len(server.served), blocked=len(errors), paths=calls)


def main():
    REPORT.unlink(missing_ok=True)
    SHOTS.mkdir(parents=True,exist_ok=True)
    ci = os.environ.get('GITHUB_ACTIONS') == 'true'
    report = dict(environment='playwright-ci' if ci else 'R0', playwright=version('playwright'),
                  wasm=sha256(WASM.read_bytes()).hexdigest(), font=font_identity(),
                  documents={}, timing={})
    ensure(report['playwright'] == '1.53.0' if ci else report['font']['sha256'] == R0_FONT,
           'unapproved environment')
    handler = partial(CandidateHandler, directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as api:
        server.served = []
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            browser = api.chromium.launch(args=['--no-sandbox'], executable_path=(
                None if ci else os.environ.get('CHROME_BIN', '/usr/bin/chromium')))
            report['browser'] = browser.version
            ensure(browser.version == ('138.0.7204.23' if ci else '156.0.8078.79'), browser.version)
            exercise(browser, server, report)
            browser.close()
        finally:
            server.shutdown()
            thread.join()
    ensure(sha256(WASM.read_bytes()).hexdigest() == report['wasm'], 'WASM changed')
    REPORT.write_text(json.dumps(report, indent=2) + '\n')
    print('R3 Reader: 9 documents, 5 early and 10 compact elements, 180 timing samples')


if __name__ == '__main__':
    main()
