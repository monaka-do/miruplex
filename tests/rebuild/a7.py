"""A7. Test the original by digest, and one oversized rotation on a synthetic copy."""
from base64 import b64encode
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
import os
from pathlib import Path
import re
from threading import Thread
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

from playwright.sync_api import sync_playwright
from candidate_browser import CandidateHandler, ROOT, vertical, ensure
from load_summary import directory_inputs

DIGEST = "a214c5e35e1ab9f9518924e6daa04431065276c23b822bac120d468e5b84dc1a"


def oversized(data):
    # Only called on the pinned synthetic archive, never on an arbitrary upload.
    out = BytesIO()
    with ZipFile(BytesIO(data)) as src, ZipFile(out, 'w', ZIP_DEFLATED) as dst:
        styles = ET.fromstring(src.read('xl/styles.xml')).find('{*}cellXfs')
        rotated = {i for i, xf in enumerate(styles) if len(xf) and xf[0].get('textRotation') == '45'}
        sheet = ET.fromstring(src.read('xl/worksheets/sheet1.xml'))
        index, = [int(c[0].text) for c in sheet.iter() if c.get('t') == 's' and int(c.get('s', 0)) in rotated]
        for name in src.namelist():
            raw = src.read(name)
            if name == 'xl/sharedStrings.xml':
                entry = list(re.finditer(b'<si>.*?</si>', raw, re.S))[index]
                raw = raw[:entry.start()] + b'<si><t>' + b'Z' * 200 + b'</t></si>' + raw[entry.end():]
            dst.writestr(name, raw)
    return out.getvalue()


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
            page = browser.new_page(viewport=dict(width=2200, height=960), device_scale_factor=1,
                                    service_workers='block')
            page.context.route('**/*', route)
            for event in ('websocket', 'popup', 'pageerror'):
                page.on(event, lambda *_: errors.append('unexpected event'))
            page.goto(base+'/#reader')
            page.wait_for_function("typeof reader?.openSection==='function'")
            for doc_id, raw in enumerate((oversized(data), data), 1):
                state = page.evaluate("""async ([s,id])=>{
                    const bytes=Uint8Array.from(atob(s),c=>c.charCodeAt(0));
                    const result=await reader.openSection(bytes,id,1);
                    await document.fonts.ready;
                    const {load,live,queue}=reader.snapshot();
                    return [result,load,live,queue];
                }""", [b64encode(raw).decode(), doc_id])
                if doc_id == 1:
                    ensure(state == ['viewer:invalid', 'strict', 0, 0] and not page.locator('#page > svg').count(),
                           'rotation must not shrink to illegibility')
                else:
                    ensure(state == ['ok', 'strict', 0, 0], 'original read or display failed')
            selectors = ['[data-kind=excel]', 'text', 'path[stroke-dasharray]', 'text[writing-mode]',
                         'text[transform*="rotate(-45)"]', 'path[stroke="#000000"]']
            counts = [page.locator('#page '+key).count() for key in selectors]
            ensure(counts == [520, 139, 27, 3, 1, 1], 'unexpected drawing counts')
            page.locator('#page > svg').screenshot(path=output/'sheet.png')
            ensure(not errors and len(server.served) == 2, 'unexpected network activity')
            print('A7 strict displayed', DIGEST, counts, browser.version)
        server.shutdown()


if __name__ == '__main__':
    import sys
    run(Path(sys.argv[1]))
