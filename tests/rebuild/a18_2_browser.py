"""A18-2. Compare inherited deck colors/insets with explicit controls on the same Chromium."""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import os
import subprocess
import sys
from tempfile import mkdtemp
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

from a18_2 import BASE, OTHER, TEXTS, decks, q, theme
from candidate_browser import CandidateHandler, ROOT, WASM, vertical

OUT = ROOT / 'target/a18-2'


def reference(key, number):
    # A fixed master color and explicit slide margins need neither override
    # choice nor cascaded margin resolution to match.
    if key.startswith('map-'):
        slot = 'accent2' if number == 1 and key == 'map-layout' else 'accent1'
        return q.edit(theme(), q.M, 'tx1="dk1"', f'tx1="{slot}"')
    first, other = {'inset-master': (30, 30), 'inset-layout': (20, 20),
                    'inset-slide': (10, 20)}[key]
    doc = BASE
    for path, px in [(q.S, first), (OTHER, other)]:
        doc = q.edit(doc, path, '<a:bodyPr/>', f'<a:bodyPr lIns="{px * 9525}"/>')
    return doc


def screen(out, page, data, sequence, number, name):
    result = page.evaluate('''([d,i,n])=>reader.openSection(new Uint8Array(d),i,n)''',
                           [list(data), sequence, number])
    if result != 'ok':
        raise ValueError((name, result))
    rows = page.evaluate("""()=>Array.from(document.querySelectorAll('#page text'), t=>{
        const {x,y,width,height}=t.getBoundingClientRect();
        return [t.textContent,x,y,width,height,getComputedStyle(t).fill]})""")
    if [r[0] for r in rows] != TEXTS[number-1] or any(
            min(x, y) < 0 or min(w, h) <= 0 or x+w > 960 or y+h > 720 for _, x, y, w, h, _ in rows):
        raise ValueError(name + ' content or containment')
    png = page.screenshot(path=out/(name+'.png'))
    return {'input': sha256(data).hexdigest(), 'rows': rows, 'png': sha256(png).hexdigest()}


def main(reference_only):
    OUT.mkdir(parents=True, exist_ok=True)
    out = Path(mkdtemp(prefix='screens-', dir=OUT))
    print(out.relative_to(ROOT))
    fonts = subprocess.check_output(['fc-list', ':', 'family', 'style']).splitlines()
    report = dict(wasm=sha256(WASM.read_bytes()).hexdigest(),
                  fonts=sha256(b'\n'.join(sorted(fonts)) + b'\n').hexdigest(), screens={})
    handler = partial(CandidateHandler, directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as api:
        server.served = []
        origin = f'http://127.0.0.1:{server.server_port}'
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = api.chromium.launch(args=['--no-sandbox'], executable_path=(
                None if os.getenv('GITHUB_ACTIONS') == 'true' else os.getenv('CHROME_BIN', '/usr/bin/chromium')))
            report['browser'] = browser.version
            page = browser.new_page(viewport={'width': 1200, 'height': 800}, device_scale_factor=1)
            page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
            page.goto(origin+'/#reader')
            page.wait_for_function('!!window.reader')
            seq = 0
            for key, doc in decks():
                for number in (1, 2):
                    seq += 1
                    name = f'{key}-{number}'
                    ref = screen(out, page, q.package(reference(key, number)), seq, number, name+'-ref')
                    report['screens'][name+'-ref'] = ref
                    if not reference_only:
                        seq += 1
                        actual = screen(out, page, q.package(doc), seq, number, name)
                        report['screens'][name] = actual
                        if ref['rows'] != actual['rows'] or ref['png'] != actual['png']:
                            raise ValueError(name + ' geometry or pixels differ')
            browser.close()
            if set(server.served) != {report['wasm']}:
                raise ValueError('unexpected WASM')
        finally:
            server.shutdown()
    path = out / ('reference.json' if reference_only else 'report.json')
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print('A18-2: 12 reference screens' if reference_only else 'A18-2: 12 pairs, E 24/24, F 24/24')


if __name__ == '__main__':
    main(sys.argv[1:] == ['--reference'])
