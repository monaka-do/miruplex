"""Run the reviewed isolated Viewer controls against this build, over loopback."""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'evidence/rebuild-next'), str(ROOT / 'evidence/heritage')]
import browser as vertical
import display as inheritance
import verify as engine

from verify import ensure

REPORT = vertical.OUT / 'candidate-browser.json'
WASM = vertical.SITE / 'wasm.wasm'
R0_FONT = 'bade59d822652f76e6941aa87b40a87c13d1cc70db98ededb5011127efafd1d3'


class CandidateHandler(vertical.Static):
    """Hash the actual bytes sent to the Worker, independently of site metadata."""
    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def copyfile(self, source, outputfile):
        if self.path != '/wasm.wasm':
            return super().copyfile(source, outputfile)
        data = source.read()
        self.server.served.append(sha256(data).hexdigest())
        outputfile.write(data)


def font_identity():
    record = subprocess.check_output(
        ['fc-match', '-f', '%{family}\n%{style}\n%{file}', 'Liberation Sans'], text=True)
    family, style, name = record.splitlines()
    ensure((family, style) == ('Liberation Sans', 'Regular'), 'fontconfig substitution')
    return dict(family=family, style=style, file=Path(name).name,
                sha256=sha256(Path(name).read_bytes()).hexdigest())


def browser_font(page, session):
    # CSS.supports and document.fonts.check can both succeed on a fallback.
    page.evaluate("""async () => {
        const probe = document.createElement('span');
        probe.id = 'probe';
        probe.style.font = '16px "Liberation Sans"';
        probe.textContent = 'LRTITLE09';
        document.body.append(probe);
        await document.fonts.ready;
        probe.getBoundingClientRect();
    }""")
    session.send('DOM.enable')
    session.send('CSS.enable')
    root = session.send('DOM.getDocument')['root']['nodeId']
    node = session.send('DOM.querySelector', {'nodeId': root, 'selector': '#probe'})
    fonts = session.send('CSS.getPlatformFontsForNode', node)['fonts']
    # CT-221: Chromium may append its font backend to the family name.
    ensure(len(fonts) == 1
           and fonts[0]['familyName'] in ('Liberation Sans', 'Liberation Sans (Fontations)')
           and fonts[0].get('postScriptName') == 'LiberationSans'
           and fonts[0]['glyphCount'] > 0 and not fonts[0]['isCustomFont'], fonts)
    page.evaluate("document.getElementById('probe').remove()")
    session.send('CSS.disable')
    session.send('DOM.disable')
    return fonts[0]


def run_group(browser, server, group, report):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin + p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    errors = []
    first = len(server.served)
    page = browser.new_page(viewport={'width': 1280, 'height': 880},
                            device_scale_factor=1, service_workers='block')

    def route(r):
        if r.request.url not in allowed or r.request.method != 'GET':
            errors.append('unexpected request')
            return r.abort()
        r.continue_()

    page.context.route('**/*', route)
    page.on('pageerror', lambda exc: errors.append(str(exc)[:100]))
    page.goto(origin)
    ensure(page.evaluate("typeof window.reader === 'undefined'"), "document page active")
    page.wait_for_function('!!window.viewer', timeout=5000)
    ensure(page.evaluate('[devicePixelRatio,visualViewport.scale,scrollX,scrollY]') ==
           [1, 1, 0, 0], 'zoom')
    session = page.context.new_cdp_session(page)
    font = browser_font(page, session)
    if group == 'vertical':
        blob = vertical.run(page, session)
        vertical.adversarial(page, blob)
        path = vertical.OUT / 'browser.json'
        counts = (34, 18)
    else:
        inheritance.run(page)
        path = inheritance.OUT / 'display.json'
        counts = (70, 44)
    page.close()
    ensure(not errors, errors)
    observed = json.loads(path.read_text())
    actual = len(observed), sum(row['status'] == 'ok' for row in observed.values())
    ensure(actual == counts, (group, actual))
    bodies = server.served[first:]
    ensure(set(bodies) == {report['wasm']}, 'missing or wrong Worker WASM response')
    report['groups'][group] = dict(total=actual[0], displayed=actual[1], font=font,
                                   responses=len(bodies), sha256=sha256(path.read_bytes()).hexdigest())


def main():
    REPORT.unlink(missing_ok=True)
    ensure(Path(engine.__file__).resolve() == ROOT / 'tools/rebuild/verify.py', 'wrong verify')
    vertical.SHOTS.mkdir(parents=True, exist_ok=True)
    inheritance.SCREENS.mkdir(parents=True, exist_ok=True)
    ci = os.environ.get('GITHUB_ACTIONS') == 'true'
    report = dict(environment='playwright-ci' if ci else 'R0', playwright=version('playwright'),
                  wasm=sha256(WASM.read_bytes()).hexdigest(), font=font_identity(), groups={})
    if ci:
        ensure(report['playwright'] == '1.53.0', report['playwright'])
    else:
        ensure(report['font']['sha256'] == R0_FONT, 'R0 font changed')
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
            for group in ('vertical', 'inheritance'):
                run_group(browser, server, group, report)
            browser.close()
        finally:
            server.shutdown()
            thread.join()
    ensure(sha256(WASM.read_bytes()).hexdigest() == report['wasm'], 'WASM changed during test')
    REPORT.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
