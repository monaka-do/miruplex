"""Compare rendered A1 against preformatted literal controls in the same Chromium."""
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import subprocess
import sys
from tempfile import mkdtemp
from threading import Thread
from pathlib import Path

from playwright.sync_api import sync_playwright
from a17_3 import ROOT, display_cases, package, small_font, style


class Local(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def digest(data):
    return sha256(data).hexdigest()


def literal(name, expected):
    left = name.startswith('indent')
    alignment = 'left' if left else 'right'
    prefix = '   ' if name.endswith('-1') else ''
    cell = f'<c r="A1" t="inlineStr"><is><t xml:space="preserve">{prefix}{expected}</t></is></c>'
    styles = style(align=f'<alignment horizontal="{alignment}"/>')
    if 'small' in name:
        styles = styles.replace('val="11"', 'val="8"')
    return package(styles=styles, cell=cell)


def capture(page, out, name, data, number):
    status = page.evaluate('async ([d,i])=>reader.openSection(new Uint8Array(d),i,1)', [list(data), number])
    page.evaluate('document.fonts.ready')
    rows = page.evaluate("""()=>Array.from(document.querySelectorAll('#page text'), t=>{
        const {x,y,width,height}=t.getBoundingClientRect();
        const p=t.getStartPositionOfChar(t.textContent.search(/\\S/));
        const css=getComputedStyle(t);
        const ctx=document.createElement("canvas").getContext("2d");
        ctx.font=css.fontSize+" "+css.fontFamily;
        return {text:t.textContent, x:p.x, y:p.y, rect:[x,y,width,height], spaces:ctx.measureText("   ").width};
    })""")
    assert len(rows) == 1, (name, status, rows)
    image = page.screenshot(path=out/(name+'.png'))
    print(name, rows[0], digest(image)[:10])
    return dict(input=digest(data), row=rows[0], screen=digest(image))


def run(reference_only):
    site = ROOT/'target/rebuild-next/site'
    folder = ROOT/'target/a17-3'
    folder.mkdir(parents=True, exist_ok=True)
    out = Path(mkdtemp(prefix='references-' if reference_only else 'screen-', dir=folder))
    print(out.relative_to(ROOT))
    report = dict(wasm=digest((site/'wasm.wasm').read_bytes()),
                  fonts=digest(subprocess.check_output(['fc-list'])))
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(Local, directory=str(site))) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        origin = 'http://127.0.0.1:' + str(server.server_port)
        try:
            with sync_playwright() as api:
                ci = os.environ.get('GITHUB_ACTIONS') == 'true'
                browser = api.chromium.launch(args=['--no-sandbox'], executable_path=(
                    None if ci else os.environ.get('CHROME_BIN', '/usr/bin/chromium')))
                report['browser'] = browser.version
                page = browser.new_page(viewport={'width':1200,'height':800}, device_scale_factor=1)
                page.route('**/*', lambda r:r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
                page.goto(origin+'/#reader')
                page.wait_for_function('!!window.reader')
                for i, (key, data, text) in enumerate(display_cases(), 1):
                    ref = key + '-ref'
                    report[ref] = capture(page, out, ref, literal(key, text), 2*i)
                    if reference_only:
                        continue
                    report[key] = capture(page, out, key, data, 2*i+1)
                    row, control = report[key]['row'], report[ref]['row']
                    assert row['text'] == text == control['text'].lstrip()
                    assert abs(row['x'] - control['x']) <= 1 and row['y'] == control['y']
                    assert report[key]['screen'] == report[ref]['screen'], key
                if not reference_only:
                    for prefix in ('indent-', 'indent-small-'):
                        zero, one = report[prefix+'0']['row'], report[prefix+'1']['row']
                        if prefix == 'indent-':
                            assert one['rect'][1:] == zero['rect'][1:]
                        assert abs(one['x'] - zero['x'] - zero['spaces']) <= 1
                        assert all(abs(a-b) < 0.01 for a,b in zip(one['rect'][1:], zero['rect'][1:]))
                    key = 'indent-mixed-1'
                    data = package(styles=small_font(1, mixed=True))
                    report[key] = capture(page, out, key, data, 2*i+2)
                    mixed = report[key]['row']
                    regular = report['indent-0-ref']['row']
                    assert mixed['text'] == regular['text'] == '1234'
                    assert abs(mixed['x'] - report['indent-small-1-ref']['row']['x']) <= 1
                    assert all(abs(a-b) < 0.01 for a,b in zip(mixed['rect'][1:], regular['rect'][1:]))
                browser.close()
        finally:
            server.shutdown()
    (out/'report.json').write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    if not __debug__:
        sys.exit('A17-3 requires assertions')
    run('--reference' in sys.argv)
