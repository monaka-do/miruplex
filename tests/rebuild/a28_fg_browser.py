"""A28. Diagnostic foreground only. Never count this derivative as original display."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from tempfile import mkdtemp
from threading import Thread
from xml.etree import ElementTree as ET

from playwright.sync_api import sync_playwright
from a23 import CandidateHandler, ROOT, WASM, digest, font_identity, vertical
from a2826 import vectors
import a28_foreground as fg


def derivative():
    raw, = [v for h, v in fg.pinned(fg.inputs()).items() if h.startswith('8042790f')]
    parts = fg.without_images(raw)
    bg = b'<p:bg><p:bgPr><a:solidFill><a:srgbClr val="12141C"/></a:solidFill></p:bgPr></p:bg>'
    for part in (13, 25):
        key = list(parts)[part-1]
        fg.check(parts[key].count(b'<p:spTree>') == 1 and b'<p:bg>' not in parts[key])
        parts[key] = parts[key].replace(b'<p:spTree>', bg + b'<p:spTree>')
    return parts


RULES = [f'P-{name}-01/1.0' for name in
         ('MASTER-OVERRIDE', 'NOTES-ORDER', 'DUP-PPR', 'BULLET-SIZE', 'WEB-OFF', 'LINE-PROFILE')]


def check_chart(svg, parts):
    groups = svg.locator('g[data-chart=line]')
    assert groups.count() == 2
    labels = set(svg.locator('text').all_text_contents())
    assert set(map(str, range(0, 5001, 1000))) <= labels
    for i, series in enumerate(vectors(parts)):
        marks = groups.nth(i).locator('circle')
        assert marks.count() == len(series) == 5
        for j, (label, value) in enumerate(series):
            assert label in labels
            point = marks.nth(j)
            assert point.get_attribute('fill') == ('#FF7AB6', '#7CE0C3')[i]
            assert abs(float(point.get_attribute('cx')) - (72 + (j+.5)*507.2/5)) < .01
            assert abs(float(point.get_attribute('cy')) - (367.2 - 323.2*value/5000)) < .01


def check_slide(svg, parts, pos):
    xml = ET.fromstring(parts[f'ppt/slides/slide{pos}.xml'])
    expected = []
    for paragraph in xml.findall('.//{*}sp/{*}txBody/{*}p'):
        bullet = paragraph.find('{*}pPr/{*}buChar')
        if bullet is not None:
            expected.append(bullet.attrib['char'])
        expected.append(''.join(t.text for t in paragraph.findall('{*}r/{*}t')))
    boxes = svg.locator('[data-preset="textBox"]')
    actual = boxes.evaluate_all('boxes=>boxes.map(b=>Array.from(b.querySelectorAll("text"),t=>t.textContent).join(""))')
    assert actual == expected, (pos, len(actual), len(expected))
    assert svg.get_attribute('viewBox') == '0 0 960 540'
    assert not svg.locator('image,foreignObject,script,a,[href]').count()
    assert boxes.evaluate_all('''els=>els.every(e=> {
        const box=e.getBoundingClientRect();
        return box.width>0 && box.height>0 && e.checkVisibility({opacityProperty:true,visibilityProperty:true}) &&
            Array.from(e.querySelectorAll("text")).every(t=>t.getBBox().width>0);
    })''')
    preset, alpha, colour = {
        1: ('rect', .15, '#FFFFFF'), 2: ('roundRect', 1., '#1E2130'),
        3: ('ellipse', .12, '#7CE0C3'), 4: ('rect', .50, '#000000')
    }[pos]
    shape = svg.locator(f'[data-preset="{preset}"]')
    path = shape.locator('path[data-part="body"]')
    assert path.count() == 1 and path.get_attribute('fill') == colour
    assert abs(float(path.get_attribute('fill-opacity')) - alpha) < 1e-8
    order = int(shape.get_attribute('data-order'))
    label = int(boxes.last.get_attribute('data-order'))
    assert (order > label) == (pos == 3)
    if pos == 2:
        assert actual.count('▸') == 3
        assert boxes.locator('tspan').count() == 9+7+4+2
        assert path.get_attribute('stroke') == '#2E3245'
    if pos == 3:
        assert path.get_attribute('stroke-dasharray')
        check_chart(svg, parts)
    if pos == 4:
        shadow = boxes.first.get_attribute('filter')
        assert shadow and shadow.startswith('drop-shadow(') and 'rgba(255,122,182,0.6)' in shadow
        assert boxes.first.evaluate('e=>getComputedStyle(e).filter !== "none"')
    return len(actual)


def inspect(browser, server):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    page = browser.new_page(viewport={'width':1440, 'height':900}, device_scale_factor=1,
                            service_workers='block')
    errors = []

    def route(r):
        if r.request.url not in allowed or r.request.method != 'GET':
            errors.append('unexpected request')
            return r.abort()
        r.continue_()

    page.context.route('**/*', route)
    page.on('pageerror', lambda _: errors.append('page error'))
    page.goto(origin+'/#reader')
    page.wait_for_function('!!window.reader')
    parts = derivative()
    raw = fg.pack(parts)
    out = Path(mkdtemp(prefix='a28-foreground-', dir=ROOT/'target'))
    report = dict(source='foreground-only', input=digest(raw), browser=browser.version,
                  wasm=digest(WASM.read_bytes()), font=font_identity(), viewport=[1440,900], dpr=1, visits=[])
    svg = page.locator('#page > svg')
    assert page.evaluate('d=>reader.openDisplay(new Uint8Array(d),1,1)', list(raw)) != 'ok'
    assert not svg.count()
    for index, pos in enumerate((1,2,3,4,1)):
        status = page.evaluate('([d,n])=>reader.openCompatible(new Uint8Array(d),2,n)', [list(raw), pos])
        assert status == 'ok', (pos, status)
        shot = page.evaluate('reader.snapshot()')
        assert shot['position'] == pos and shot['documentId'] == 2 and shot['load'] == 'compatible'
        assert shot['compatibility'] == dict(rules=RULES, sourceSha256=digest(raw))
        notice = page.locator('[data-pptx-compatibility]')
        assert notice.is_visible()
        assert all(s in notice.inner_text() for s in ('段落設定', '箇条書き', '折れ線', '外部Webリンク'))
        page.evaluate('document.fonts.ready')
        count = check_slide(svg, parts, pos)
        png = svg.screenshot(path=out/f'{index}.png')
        report['visits'].append(dict(position=pos, textBoxes=count, png=digest(png)))
    assert report['visits'][0] == report['visits'][-1]
    assert not errors
    (out/'report.json').write_text(json.dumps(report, indent=2))
    print('A28 foreground only, 4 slides + revisit', out.relative_to(ROOT))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    with ThreadingHTTPServer(('127.0.0.1',0),partial(CandidateHandler, directory=str(vertical.SITE))) as server, sync_playwright() as api:
        server.served = []
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            ci = os.environ.get('GITHUB_ACTIONS') == 'true'
            browser = api.chromium.launch(args=['--no-sandbox'], executable_path=(
                None if ci else os.environ.get('CHROME_BIN','/usr/bin/chromium')))
            inspect(browser, server)
            browser.close()
        finally:
            server.shutdown()
