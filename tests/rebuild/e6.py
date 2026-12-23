"""Check L1 separation, documented boundaries and signed zero in the built Reader."""
from base64 import b64encode
from functools import partial
from http.server import ThreadingHTTPServer
import os
import re
from threading import Thread
import unittest

from playwright.sync_api import sync_playwright

from candidate_browser import CandidateHandler, ROOT, vertical
from load import DOCUMENT, WORKSHEET, change, ensure, fixed_controls, pack


class Contracts(unittest.TestCase):
    def test_l1(self):
        xml = (ROOT/'src/rebuild/src/xml.rs').read_text()
        self.assertIsNone(re.search(r'wordml|wordprocessingDrawing|unused_word_ignorable|markup-compatibility', xml))

    def test_exports(self):
        wasm = (ROOT/'src/rebuild/examples/wasm.rs').read_text()
        exports = re.findall(r'pub extern "C" fn (\w+)\(', wasm)
        doc = (ROOT/'docs/rebuild/vertical.md').read_text()
        line = next(s for s in doc.splitlines() if '試験用 WASM 境界' in s)
        self.assertTrue(exports)
        self.assertCountEqual(exports, re.findall(r'`(mp_\w+)`', line))
        self.assertIn(f'エクスポート{len(exports)}個', line)

    def test_zip(self):
        doc = (ROOT/'docs/rebuild/vertical.md').read_text()
        # A11 (docs/rebuild/a11.md): only office overrides the 48-entry
        # comparison budget. The cumulative charge can stop it before 512.
        limits = {
            'unpack': ('1 MiB', '12', '256 KiB', '768 KiB'),
            'load': ('1 MiB', '48', '512 KiB', '2 MiB'),
            'office': ('16 MiB', '512', '2 MiB', '24 MiB'),
        }
        rows = [tuple(cell.strip() for cell in line.strip('|').split('|'))
                for line in doc.splitlines() if re.match(r'^\|\s*(unpack|load|office)\s*\|', line)]
        self.assertCountEqual(rows, [(route, *values) for route, values in limits.items()])

        src = ROOT/'src/rebuild/src'
        package = (src/'package.rs').read_text()
        archive = (src/'package/archive.rs').read_text()
        office = (src/'package/office.rs').read_text()
        self.assertIn('entries: ENTRIES,', package.partition('fn unpack(')[2].partition('\n}')[0])
        self.assertIn('unpack_with(bytes, EXPANDED)', archive.partition('fn load(')[2].partition('\n}')[0])
        for route, source, pattern in (
                ('unpack', package, r'^const ENTRIES: usize = (\d+);'),
                ('load', archive, r'const EXPANDED: Budget = Budget \{[^{}]*entries: (\d+),'),
                ('office', office, r'unpack_record\(\s*bytes,\s*Budget \{[^{}]*entries: (\d+),')):
            self.assertEqual(re.findall(pattern, source, re.MULTILINE), [limits[route][1]], route)


def exercise(browser, server):
    page = browser.new_page(viewport=dict(width=960, height=720), service_workers='block')
    origin = f'http://127.0.0.1:{server.server_port}'
    page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
    page.goto(origin+'/#reader')
    samples, _ = fixed_controls()
    out = ROOT/'target/e6'
    out.mkdir(exist_ok=True)
    request_id = 0

    def read(files):
        nonlocal request_id
        request_id += 1
        return page.evaluate("""async ([data,id]) =>
            reader.open(Uint8Array.from(atob(data), c=>c.charCodeAt(0)),id,1)""",
            [b64encode(pack(files)).decode(), request_id])

    for profile in ('Strict', 'Transitional'):
        word = samples[profile+'/w/implicit']
        for span in (b'0', b'-1'):
            files = change(word, DOCUMENT, b'<w:tcPr>',
                           b'<w:tcPr><w:gridSpan w:val="'+span+b'"/>')
            result = read(files)
            ensure(result == 'meaning:invalid' and not page.locator('#page').inner_html(),
                   (profile, span, result))
        base = samples[profile+'/s/implicit']
        for i, value in enumerate((b'0', b'-0')):
            files = base if not i else change(base, WORKSHEET, b'<v>0</v>', b'<v>'+value+b'</v>')
            result = read(files)
            ensure(result == 'ok', (profile, result))
            texts = page.locator('#page text').all_text_contents()
            if i:
                page.locator('#page').screenshot(path=out/(profile+'.png'))
            ensure([t for t in texts if t] == ['0', '9'], (profile, value, texts))
    print('Word and Excel: 2 profiles x 4 inputs, Chromium', browser.version)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Contracts)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise SystemExit(1)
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
