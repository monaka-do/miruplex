"""CT-260. Exercise the single-title L3 reader through the built Wasm."""
from base64 import b64encode
from functools import partial
from http.server import ThreadingHTTPServer
import os
from threading import Thread

from playwright.sync_api import sync_playwright

from candidate_browser import CandidateHandler, ROOT, vertical
from load import SLIDE, ensure, fixed_controls, pack

LAYOUT = 'ppt/slideLayouts/slideLayout1.xml'
OPEN = """async ([data,id]) => {
    const result = await reader.open(Uint8Array.from(atob(data), c=>c.charCodeAt(0)),id,1);
    return [result,reader.historyLength,document.querySelector('#page').innerHTML];
}"""


def exercise(browser, server):
    page = browser.new_page(viewport=dict(width=960, height=720), service_workers='block')
    origin = f'http://127.0.0.1:{server.server_port}'
    page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
    page.goto(origin+'/#reader')
    samples, _ = fixed_controls()
    out = ROOT/'target/e1'
    out.mkdir(exist_ok=True)
    for profile in ('Strict', 'Transitional'):
        base = samples[profile+'/p/inherit']
        for number, hidden in enumerate([(), (LAYOUT,), (SLIDE,), (LAYOUT, SLIDE)], 1):
            files = base.copy()
            for path in hidden:
                marker = b'<p:cNvPr id="2"'
                ensure(files[path].count(marker)==1, path)
                files[path] = files[path].replace(marker, marker+b' hidden="1"')
            result, history, html = page.evaluate(OPEN, [b64encode(pack(files)).decode(), number])
            if SLIDE in hidden:
                ensure((result, history, html)==('meaning:suppressed', 0, ''), (profile, hidden, result))
            else:
                ensure(result=='ok' and history==1 and page.locator('#page').inner_text().strip()=='TITLE'
                       and 'GUIDE' not in html, (profile, hidden, result))
                if not hidden:
                    control = html
                else:
                    ensure(html==control, profile)
                    page.locator('#page').screenshot(path=out/(profile+'.png'))
    print('CT-260: 2 profiles x 4 visibility combinations, Chromium', browser.version)


if __name__ == '__main__':
    handler = partial(CandidateHandler, directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as api:
        server.served = []
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with api.chromium.launch(executable_path=os.environ.get('CHROME_BIN')) as browser:
                exercise(browser, server)
        finally:
            server.shutdown()
            thread.join()
