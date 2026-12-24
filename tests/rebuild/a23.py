"""A23. Compare the four synthetic slides against XML, never score Office from DOM."""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import os
import subprocess
import sys
from tempfile import mkdtemp
from threading import Thread

from PIL import Image
from playwright.sync_api import sync_playwright

from candidate_browser import CandidateHandler, ROOT, WASM, font_identity, vertical

from xml.etree import ElementTree as ET
from audit_stops import inputs, pinned, unpack
from a19 import A21_DECK
from a23_pdf import PDF, mobile, shadow_control


def digest(data):
    return sha256(data).hexdigest()


def inspect(browser, server):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    folder = ROOT/'target/a23'
    folder.mkdir(parents=True, exist_ok=True)
    out = mkdtemp(prefix='screens-', dir=folder)
    out = ROOT/out
    report = dict(browser=browser.version, wasm=digest(WASM.read_bytes()), font=font_identity(),
                  viewport=[1200, 800], dpr=1,
                  fonts=digest(b'\n'.join(sorted(subprocess.check_output(['fc-list', ':', 'family', 'style']).splitlines()))+b'\n'))
    page = browser.new_page(viewport={'width':1200, 'height':800}, device_scale_factor=1, service_workers='block')
    errors = []

    def route(r):
        if r.request.url not in allowed or r.request.method != 'GET':
            errors.append('unexpected request')
            return r.abort()
        r.continue_()

    page.context.route('**/*', route)
    page.on('pageerror', lambda _:errors.append('page error'))
    page.goto(origin+'/#reader')
    page.wait_for_function('!!window.reader')
    raw = pinned(inputs())[A21_DECK]
    page.evaluate('d=>{window.source=new Uint8Array(d)}', list(raw))
    strict = page.evaluate('reader.openDisplay(source.slice(),1,1)')
    assert strict != 'ok' and not page.locator('#page svg').count(), strict
    assert page.evaluate("typeof reader.openCompatible === 'function'"), strict
    from a23_shapes import check_presets
    check_presets(page)
    assert strict == 'package:invalid'
    parts = unpack(raw)
    report.update(input=digest(raw), strict=strict, screens={}, reference=None, mobilePDF=PDF)
    svg = page.locator('#page > svg')
    warning = page.locator('[data-pptx-compatibility]')
    for visit in ('initial', 'repeat'):
        for number in range(1, 5):
            status = page.evaluate('n=>reader.openCompatible(source.slice(),1,n)', number)
            shot = page.evaluate('reader.snapshot()')
            assert status == 'ok', (number, status, shot)
            assert shot['load'] == 'compatible' and shot['position'] == number
            assert shot['compatibility'] == dict(sourceSha256=A21_DECK,
                rules=['P-MASTER-OVERRIDE-01/1.0', 'P-NOTES-ORDER-01/1.0'])
            assert warning.is_visible() and all(t in warning.inner_text()
                for t in ('スライドマスター','ノートマスター','原本は変更していません'))
            assert svg.count() == 1 and svg.get_attribute('viewBox') == '0 0 960 720'
            page.evaluate('document.fonts.ready')
            name = f'{visit}-{number}'
            expected = mapping(parts, number)
            rows = observe(svg)
            compare(rows, expected)
            if number==3:
                assert rows[14]['breaks'] == [10,4]
                assert len(rows[14]['widths'])==2 and max(rows[14]['widths'])<=240.000001
            base = svg.screenshot(path=out/(name+'.png'))
            if number == 2:
                check_endpoints(parts, rows)
                from a23_boundary import check_mobile_tips
                with Image.open(out/(name+".png")) as image:
                    check_mobile_tips(image)
            record = dict(png=digest(base), items=rows)
            if visit == 'initial':
                record["mobile"] = mobile(svg,number,rows)
                controls(svg, expected, number)
                record['pixelCounts'] = visibility(svg, base, len(rows))
                assert svg.screenshot(path=out/f'restored-{number}.png') == base
                if number == 1:
                    report['notice'] = digest(page.screenshot(path=out/'notice.png'))
            else:
                record["mobile"] = mobile(svg,number,rows)
                prior = report['screens'][f'initial-{number}']
                assert prior["mobile"] == record["mobile"]
                assert prior['png'] == record['png'] and prior['items'] == rows
            report['screens'][name] = record
    assert page.evaluate('reader.openDisplay(source.slice(),2,1)') == strict
    assert not warning.count() and not svg.count()
    from a23_boundary import check_boundary, check_arrowheads
    from a23_shapes import check_wrapping, check_clipping
    from a23_text import check_autofit
    check_boundary(page)
    check_arrowheads(page)
    check_wrapping(page)
    check_clipping(page, out)
    check_autofit(page, out)
    shadow_control(page)
    assert not errors and set(server.served) == {report['wasm']}
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print('A23 synthetic screens',out.relative_to(ROOT))


def mapping(parts, number):
    root = ET.fromstring(parts[f'ppt/slides/slide{number}.xml'])
    rows = []
    for node in root.findall('{*}cSld/{*}spTree/{*}sp'):
        kind = node.find('{*}spPr/{*}prstGeom').get('prst')
        if node.find('{*}nvSpPr/{*}cNvSpPr').get('txBox') in ('1', 'true'):
            kind = 'textBox'
        text = ''.join(t.text or '' for t in node.iterfind('.//{*}t'))
        assert int(node.find('{*}nvSpPr/{*}cNvPr').get('id')) == len(rows)+2
        rows.append((kind, text))
    assert len(rows) == [5,17,17,25][number-1]
    assert sum(bool(t) for _,t in rows) == [2,9,10,13][number-1]
    return rows


def observe(svg):
    return svg.locator('svg[data-order]').evaluate_all("""nodes=>nodes.map(n=>{
        const texts=[...n.querySelectorAll('text')];
        const body=n.querySelector('[data-part="body"]');
        const arrow=n.querySelector('[data-part="arrow"]');
        const p=(path,where)=>{const {x,y}=path.getPointAtLength(where);return [x,y]};
        return {shadow:n.getAttribute('filter'),contour:body?.getAttribute('d'),opacity:body?.getAttribute('fill-opacity'),
            dash:body?.getAttribute('stroke-dasharray'),stroke:body?.getAttribute('stroke-width'),
            start:body&&p(body,0),end:body&&p(body,body.getTotalLength()),tip:arrow&&p(arrow,0),
            head:arrow&&[0,1].map(i=>p(arrow,Math.hypot(12,6)+12*i)),
            rule:body?.getAttribute('fill-rule'), order:+n.dataset.order, kind:n.dataset.preset,
            body:n.querySelector('[data-part="body"]')?.tagName??null,
            text:texts.map(t=>t.textContent).join(''),
            breaks:texts.map(t=>Array.from(t.textContent).length),
            widths:texts.map(t=>t.getComputedTextLength()),
            scales:texts.map(t=>t.getScreenCTM()).map(m=>Math.hypot(m.a,m.b)),
            lengths:texts.map(t=>t.getAttribute('textLength'))};
    })""")


def compare(rows, expected):
    assert len(rows) == len(expected)
    for i, (row, (kind, text)) in enumerate(zip(rows, expected)):
        assert row['order'] == i and row['kind'] == kind, i
        assert row['text'] == text, i
        if text:
            assert all(abs(scale-1)<1e-6 for scale in row['scales']), i
            assert all(v is None for v in row['lengths']), (i, row['lengths'])
            assert all(w>0 for w in row['widths'])
        else:
            assert row['body'] == 'path', i
            path = row['contour']
            if kind == 'donut':
                assert path.count('M')==2 and path.count('a')==4 and row['rule']=='evenodd'
            if kind == 'ellipse':
                assert path.count('a')==2
            if kind == 'heart':
                assert 'C' in path and float(row['opacity'])==0.6
            if len(rows)==17 and kind=='ellipse' and expected[9][0]=='line':
                assert float(row['opacity'])==1 and 'rgba(0,0,0,0.25)' in row['shadow']
            if kind == 'line':
                dx,dy = (b-a for a,b in zip(row['start'],row['end']))
                assert [(dx>0)-(dx<0),(dy>0)-(dy<0)] == [[0,-1],[1,0],[0,1],[-1,0]][i-9]
                assert row['stroke']=='4' and row['dash']==('16 12' if i==12 else None)


def check_endpoints(parts, rows):
    # Local SVG coordinates. XML fixes the endpoints, the mobile PDF fixes
    # the shaft overlap and the two corners of the triangular head.
    shapes = ET.fromstring(parts['ppt/slides/slide2.xml']).findall('{*}cSld/{*}spTree/{*}sp')
    for shape, row in zip(shapes[9:13], rows[9:13], strict=True):
        xf = shape.find('{*}spPr/{*}xfrm')
        extent = xf.find('{*}ext')
        w, h = (int(extent.get(k))/9525 for k in ('cx','cy'))
        x = w if xf.get('flipH') == '1' else 0
        y = h if xf.get('flipV') == '1' else 0
        tx, ty = w-x, h-y
        dx, dy = (tx-x)/(w+h), (ty-y)/(w+h)
        def point(actual, u, v):
            assert abs(actual[0]-u)<0.001 and abs(actual[1]-v)<0.001, (actual,u,v)
        point(row['start'], x, y)
        point(row['tip'], tx, ty)
        point(row['end'], tx-10*dx, ty-10*dy)
        for corner, offset in zip(row['head'], (6,-6), strict=True):
            point(corner, tx-12*dx+offset*dy, ty-12*dy-offset*dx)


def controls(svg, expected, number):
    if number != 3:
        return
    for mutation in (
        """const t=s.querySelector('[data-order="14"] text');
           t.setAttribute('textLength','100');t.setAttribute('lengthAdjust','spacingAndGlyphs')""",
        """s.querySelector('[data-preset="heart"] path').setAttribute('d','M0 0H60V60H0Z')""",
        "s.querySelector('[data-order=\"14\"] text').setAttribute('transform','scale(0.5 1)')",
        "s.querySelector('[data-part=body]').replaceWith(document.createElementNS(s.namespaceURI,'rect'))",
        "s.append(s.querySelector('[data-order]'))",
    ):
        svg.evaluate("s=>{window.backup=s.cloneNode(true);"+mutation+"}")
        try:
            compare(observe(svg), expected)
        except AssertionError:
            pass
        else:
            raise AssertionError('undetected mutation')
        finally:
            svg.evaluate("s=>{s.replaceChildren(...backup.childNodes);delete window.backup}")


def visibility(svg, base, count):
    from io import BytesIO
    from PIL import ImageChops
    image = Image.open(BytesIO(base)).convert('RGB')
    assert image.size == (960,720)
    counts = []
    for i in range(count):
        node = svg.locator(f'[data-order="{i}"]')
        node.evaluate("n=>{n.style.visibility='hidden';n.ownerSVGElement.replaceWith(n.ownerSVGElement)}")
        hidden = Image.open(BytesIO(svg.screenshot())).convert('RGB')
        node.evaluate("n=>{n.style.removeProperty('visibility');n.ownerSVGElement.replaceWith(n.ownerSVGElement)}")
        colors = ImageChops.difference(image,hidden)
        r,g,b = colors.split()
        pixels = 960*720 - ImageChops.lighter(ImageChops.lighter(r,g),b).histogram()[0]
        assert pixels, i
        counts.append(pixels)
    return counts


if __name__ == '__main__':
    if not __debug__:
        sys.exit('A23 requires assertions')
    handler = partial(CandidateHandler,directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server,sync_playwright() as api:
        server.served = []
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            ci = os.environ.get('GITHUB_ACTIONS') == 'true'
            browser = api.chromium.launch(args=['--no-sandbox'], executable_path=(
                None if ci else os.environ.get('CHROME_BIN','/usr/bin/chromium')))
            inspect(browser,server)
            browser.close()
        finally:
            server.shutdown()
