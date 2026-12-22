"""A10. Strict document projection and browser display on a pinned synthetic Word input."""
from base64 import b64encode
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
import os
from pathlib import Path
import json
import sys
from threading import Thread
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from playwright.sync_api import sync_playwright
from candidate_browser import CandidateHandler, ROOT, vertical, ensure
from load_summary import directory_inputs

DIGEST = "b0b9c633ebbc077a81969257270a51d52ac9cfd26e5971854f4ee1388078bf79"


def run(output):
    output.mkdir(parents=True, exist_ok=False)
    data, = [b for b in directory_inputs(ROOT/'tests/fixtures/office-testset') if sha256(b).hexdigest() == DIGEST]
    handler = partial(CandidateHandler, directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as pw:
        server.served = []
        Thread(target=server.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{server.server_port}'
        allowed = {base+p for p in ('/', '/view.js', '/worker.js', '/wasm.wasm')}
        errors = []

        def route(r):
            if r.request.url in allowed and r.request.method == 'GET':
                return r.continue_()
            errors.append('network')
            return r.abort()

        with pw.chromium.launch(executable_path=os.getenv('CHROME_BIN')) as browser:
            page = browser.new_page(viewport=dict(width=1024, height=1260), device_scale_factor=1,
                                    service_workers='block')
            page.context.route('**/*', route)
            for event in ('websocket', 'popup', 'pageerror'):
                page.on(event, lambda *_: errors.append('unexpected event'))
            page.goto(base+'/#reader')
            page.wait_for_function("typeof reader?.openSection==='function'")
            with ZipFile(BytesIO(data)) as archive:
                doc = ET.fromstring(archive.read('word/document.xml'))
            source = [t.text or '' for t in doc.iterfind('.//{*}t')]
            ensure(len(source) == 35, 'wrong text inventory')
            cdp = page.context.new_cdp_session(page)
            cdp.send('DOM.enable')
            cdp.send('CSS.enable')
            for i, mode in enumerate(('openSection', 'openDisplay'), 1):
                state = page.evaluate("""async ([s,id,mode])=>{
                    const bytes=Uint8Array.from(atob(s),c=>c.charCodeAt(0));
                    const result=await reader[mode](bytes,id,1);
                    await document.fonts.ready;
                    const {load,live,queue,fragments}=reader.snapshot();
                    return [result,load,live,queue,fragments];
                }""", [b64encode(data).decode(), i, mode])
                ensure(state == ['ok', 'strict', 0, 0, 1], str(state))
                target = page.locator('#page > svg')
                result = target.evaluate("""svg=>{
                    const cells = [...svg.querySelectorAll('[data-kind=word]')].filter(n=>+n.dataset.row);
                    const text = [...svg.querySelectorAll('text')];
                    const clipped = text.filter(t=>{
                        const a=t.getBoundingClientRect(), b=t.parentElement.getBoundingClientRect();
                        return a.left < b.left-1 || a.right > b.right+1 ||
                            a.top < b.top-1 || a.bottom > b.bottom+1;
                    }).map(t=>+t.parentElement.dataset.order);
                    return {text:text.map(t=>t.textContent).join(''),clipped,
                        cells:cells.length,merged:cells.filter(n=>n.dataset.rowSpan==='3').length,
                        horizontal:cells.filter(n=>n.dataset.span==='3').length,
                        vertical:svg.querySelectorAll('text[writing-mode=vertical-rl]').length,
                        dotted:svg.querySelectorAll('path[stroke-dasharray]').length,
                        shaded:cells.filter(n=>n.querySelector('rect').getAttribute('fill')!=='none').length};
                }""")
                ensure(result.pop('text') == ''.join(source), 'Word text/order mismatch')
                ensure(result == dict(clipped=[], cells=24, merged=2, horizontal=5,
                                      vertical=2, dotted=2, shaded=13), 'Word cell geometry: '+str(result))
                root = cdp.send('DOM.getDocument')['root']['nodeId']
                node = cdp.send('DOM.querySelector', dict(nodeId=root, selector='#page text'))['nodeId']
                fonts = cdp.send('CSS.getPlatformFontsForNode', dict(nodeId=node))['fonts']
                used = sorted({f['familyName'] for f in fonts if f['glyphCount']})
                ensure(used, 'missing font measurement')
                (output/(mode+'.json')).write_text(json.dumps(dict(**result, fonts=used,
                    browser=browser.version, mode=mode), sort_keys=True)+'\n')
                print(mode, result, browser.version, used)
                target.screenshot(path=output/(mode+'.png'))
            ensure(not errors and server.served, 'unexpected network activity')
        server.shutdown()


if __name__ == '__main__':
    run(Path(sys.argv[1]))
