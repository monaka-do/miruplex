"""A28-28. Synthetic direct text, isolated trial only. No original scores."""
import json
import os
import re
import struct
import zlib
import tempfile
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import Thread
from xml.etree import ElementTree as ET

from PIL import Image
from playwright.sync_api import sync_playwright

import a28_layers as layers
from a28_background import BG
from a28_layers import MEDIA, ROOT, CandidateHandler, n, q, digest, font_identity

MODE = ['--compatible']
WHITE = 'FFFFFF'
BLACK = '000000'


def para(text, color=WHITE, mark='', extra=''):
    props = '<a:buNone/>'
    margin = 0
    if mark:
        margin = 342900
        props = f'<a:buSzPct val="100%"/><a:buChar char="{mark}"/>'
    if mark or text == 'Title':
        props = '<a:spcAft><a:spcPts val="600"/></a:spcAft>' + props

    def run(value, rgb):
        return (f'<a:r><a:rPr lang="en-US" sz="1800"><a:solidFill><a:srgbClr val="{rgb}"/>'
                f'</a:solidFill></a:rPr><a:t>{value}</a:t></a:r>')

    return (f'<a:p><a:pPr marL="{margin}" indent="{-margin}">{props}</a:pPr>'
            + run(text, color) + (run(extra, 'FFCC00') if extra else '') + '</a:p>')


def box(body, ident=42, y=60):
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{ident}" name="Test"/>'
            '<p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr>'
            f'<a:xfrm><a:off x="762000" y="{y*9525}"/><a:ext cx="5715000" cy="1714500"/>'
            '</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/>'
            '</p:spPr><p:txBody><a:bodyPr wrap="square" anchor="ctr"/><a:lstStyle/>'
            + body + '</p:txBody></p:sp>').encode()


def sample(shapes, base=BLACK):
    doc = layers.layered(shapes)
    image = Image.new('RGB', (1920,1080), 'black' if base in ('split','runs','colors') else '#'+base)
    if base == 'split':
        image.paste('white', (0,0,300,1080))
    if base in ('runs', 'colors'):
        for i in range(33000 if base == 'runs' else 4097):
            x, y = 2*(i%960), 2*(i//960)
            value = i%2 if base == 'runs' else i
            image.paste((value & 255,value >> 8,0),(x,y,x+2,y+2))
    data = BytesIO()
    image.save(data, format='PNG')
    # Match the reviewed two-IDAT profile without changing the compressed stream.
    raw = data.getvalue()
    body = raw[41:-16]
    assert raw[37:41] == b'IDAT' and len(body) == int.from_bytes(raw[33:37], 'big')

    def chunk(payload):
        return struct.pack('>I', len(payload))+b'IDAT'+payload+struct.pack('>I', zlib.crc32(b'IDAT'+payload))

    doc[MEDIA] = raw[:33]+chunk(body[:100])+chunk(body[100:])+raw[-12:]
    assert Image.open(BytesIO(doc[MEDIA])).tobytes() == image.tobytes()
    return doc


def many(uniform):
    body = para('A')
    for i in range(1,10):
        run = para(chr(65+i), WHITE if uniform or i%2 == 0 else 'FFCC00')
        body = body.replace('</a:p>',run[run.index('<a:r>'):])
    return box(body)


def cases():
    single = box(para('Sample text'))
    rows = box(para('First')+para('Second'))
    bullets = box(para('First', mark='•')+para('Second', mark='•'))
    tri = box(para('Title')+para('First', mark='▸')+para('Second', mark='▸'))
    return [
        (single, BLACK), (box(para('Black', BLACK)), WHITE), (rows, BLACK),
        (box(para('Blue', extra='Gold')+para('Next')), BLACK), (bullets, BLACK),
        (tri, BLACK), (box(para('Title')+para('End', mark='▸')), BLACK),
        (rows+box(para('Other'), 43, 290), BLACK), (single, 'split'), (single, WHITE),
        (many(False), BLACK), (many(True), BLACK),
    ]


def expected(doc):
    # Only the generated 18pt, vertically centered profile. 600 hundredths
    # of a point after a paragraph = 8px, and 342900 EMU hanging = 36px.
    tree = ET.fromstring(doc[layers.PIC])
    for sp in tree.findall('.//{*}spTree/{*}sp'):
        off = sp.find('{*}spPr/{*}xfrm/{*}off')
        x, y = [int(off.get(k))/9525 for k in ('x', 'y')]
        ps = sp.findall('{*}txBody/{*}p')
        gaps = [8 if p.find('.//{*}spcPts') is not None else 0 for p in ps]
        y += (180 - 30*len(ps) - sum(gaps[:-1]))/2
        for p, gap in zip(ps, gaps):
            runs = [(r.find('{*}t').text, r.find('.//{*}srgbClr').get('val'))
                    for r in p.findall('{*}r')]
            mark = p.find('.//{*}buChar')
            if mark is not None:
                yield [(mark.get('char'), runs[0][1])], [x+9.6, y, 36, 30]
            left = 0 if len(ps) == 1 else 9.6 + (36 if mark is not None else 0)
            yield runs, [x+left, y, 600-left-(9.6 if len(ps)>1 else 0), 30]
            y += 30+gap


def origins(doc):
    # Byte offsets in the generated XML, including non-ASCII marker attributes.
    owner = list(doc).index(layers.PIC)+1
    xml = doc[layers.PIC]
    for shape in re.finditer(rb'<p:sp>.*?</p:sp>', xml):
        for para in re.compile(rb'<a:p>.*?</a:p>').finditer(xml, shape.start(), shape.end()):
            offsets = [m.start() for m in re.compile(b'<a:t>').finditer(xml, para.start(), para.end())]
            mark = xml.find(b'char="', para.start(), para.end())
            if mark >= 0:
                yield owner, shape.start(), [mark]
            yield owner, shape.start(), offsets


def native(binary):
    normal = n.OFFICE
    try:
        for i, case in enumerate(cases(), 1):
            doc = sample(*case)
            n.OFFICE = normal
            assert n.read(doc, MODE)['status'] == 'limit'
            n.OFFICE = binary
            assert n.read(doc, [])['status'] == 'limit'
            result = n.read(doc, MODE)
            assert result.get('load') == 'compatible', i
            bg, *items = result['pages'][1]['items']
            assert bg['image'] == list(doc).index(MEDIA)+1 and bg['rect'] == [0,0,960,540]
            for item, (runs, rect), (owner, parent, offsets) in zip(
                    items, expected(doc), origins(doc), strict=True):
                assert item['sources'][0] == owner
                assert item['origin']['element'] == [owner,parent,True]
                assert item['origin']['text'] == [owner,offsets[0],True]
                assert item['text'] == ''.join(s for s,_ in runs)
                assert item['ink'] == runs[0][1] and item['px'] == 24
                assert item['rect'] == rect and item['fill'] is None
                if i == 12:
                    assert not item.get('runs')
                elif len(runs)>1:
                    for j, offset in enumerate(offsets):
                        assert item['origin'][f'text{j}'] == [owner,offset,True]
                    assert item['runs'][4::6] == [rgb for _,rgb in runs]
                    assert item['runs'][::6] == [sum(len(s) for s,_ in runs[:j+1]) for j in range(len(runs))]
        text = cases()[0][0]
        bad = [text.replace(b'<p:cNvPr ', b'<p:cNvPr hidden="1" '),
               text.replace(b'<a:xfrm>', b'<a:xfrm rot="5400000">'),
               text.replace(b'<a:noFill/>', b'<a:noFill/><a:ln><a:solidFill><a:srgbClr val="000000"/></a:solidFill></a:ln>'),
               text.replace(b'</p:spPr>', b'<a:effectLst/></p:spPr>'),
               layers.shape(ident=44)+text, text+layers.shape(ident=44),
               text+box(para('Over'), 43), text+b'<p:pic/>',
               text.replace(b'Sample text', b' '), text.replace(b'txBox="1"', b'txBox="0"')]
        docs = [sample(v) for v in bad]
        doc = sample(text)
        pic = layers.PIC
        docs.append({**doc, pic:doc[pic].replace(b'<p:sld ', b'<p:sld show="0" ')})
        raw = doc[MEDIA]
        docs += [{**doc,MEDIA:b} for b in (raw[:-1],raw+b'x',raw[:-1]+bytes([raw[-1]^1]),
                                           raw+bytes(524289-len(raw)))]
        reasons = ['unsupported']*7 + ['limit','invalid','unsupported','unsupported'] + ['invalid']*3 + ['limit']
        for i, (value, reason) in enumerate(zip(docs,reasons,strict=True)):
            result = n.read(value, MODE)
            assert 'pages' not in result, i
            assert (result['stage'],result['status']) == ('Structure',reason), i
        # Removing the plane must restore the white-on-default rejection.
        for ink in (WHITE,BLACK):
            plain = sample(box(para('Sample',ink)))
            plain[pic] = plain[pic].replace(BG,b'')
            plain[n.rels(pic)] = plain[n.rels(n.slide(1))]
            del plain[MEDIA]
            result = n.read(plain,MODE)
            if ink == WHITE:
                assert result['status'] == 'unsupported' and result['stage'] == 'Layout' and result['pages'] == []
            else:
                assert result['status'] == 'strict' and 'pages' in result
        assert 'pages' in n.read(doc, MODE)
        print('native 12 + strict/product controls, negative', len(docs), flush=True)
    finally:
        n.OFFICE = normal


def inspect(browser, server, out):
    from PIL import ImageChops
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    page = browser.new_page(viewport={'width':1440,'height':900}, device_scale_factor=1,
                            service_workers='block')
    errors = []

    def route(r):
        if r.request.url not in allowed or r.request.method != 'GET':
            errors.append('unexpected request')
            return r.abort()
        r.continue_()

    page.context.route('**/*',route)
    page.on('pageerror',lambda _:errors.append('page error'))
    page.goto(origin+'/#reader')
    page.wait_for_function('!!window.reader')
    svg = page.locator('#page > svg')
    report = dict(font=font_identity(), browser=browser.version)
    for i, case in enumerate(cases(),1):
        doc = sample(*case)
        raw = q.package(doc)
        state = page.evaluate('([d,id])=>reader.openCompatible(new Uint8Array(d),id,2)', [list(raw),i])
        assert state == 'ok', (i,state)
        assert not svg.locator('image,foreignObject,script,a,[href]').count()
        assert svg.locator('[data-order="0"] g[role=img] path').count() > 0
        boxes = svg.locator('[data-preset="textBox"]')
        actual = boxes.evaluate_all("""els=>els.map(e=>[
            +e.dataset.order, ['x','y','width','height'].map(k=>+e.getAttribute(k)),
            Array.from(e.querySelectorAll('text'),t=>t.textContent).join(''),
            Array.from(e.querySelectorAll('tspan').length ? e.querySelectorAll('tspan') :
                e.querySelectorAll('text'),t=>getComputedStyle(t).fill)])""")
        data = svg.screenshot(path=out/f'N{i:02}.png')
        image = Image.open(BytesIO(data)).convert('RGB')
        assert image.size == (960,540)
        bg = Image.new('RGB',image.size,'white' if case[1] == WHITE else 'black')
        if case[1] == 'split':
            bg.paste('white',(0,0,150,540))
        delta = ImageChops.difference(image,bg)
        counts = []
        for index, (row, (runs, rect)) in enumerate(zip(actual,expected(doc), strict=True),1):
            assert row[:3] == [index,rect,''.join(s for s,_ in runs)], (i,row,rect)
            colors = [tuple(bytes.fromhex(rgb)) for _,rgb in runs]
            assert row[3] == [f'rgb{rgb}' for rgb in (colors[:1] if i == 12 else colors)], (i,row)
            x,y,w,h = rect
            area = (int(x),int(y),int(x+w),int(y+h))
            changed = delta.crop(area)
            count = sum(pixel != (0,0,0) for pixel in changed.getdata())
            counts.append(count)
            if i == 10:
                assert count == 0
            else:
                assert count > 0 and all(c in set(image.crop(area).getdata()) for c in colors), (i,row)
                left,top,right,bottom = changed.getbbox()
                assert top > 0 and bottom < h and right < w, (i,row,changed.getbbox())
            delta.paste('black',area)
        assert not delta.getbbox()
        if i == 1:
            reference = image
        if i == 9:
            assert image.crop((150,0,960,540)).tobytes() == reference.crop((150,0,960,540)).tobytes()
            assert image.crop((0,0,150,540)).getextrema() == ((255,255),)*3
            assert 0 < counts[0] < report['1']['changed'][0]
        report[str(i)] = dict(input=digest(raw), png=digest(data), changed=counts)
        if i == 10:
            # Diagnostic only, after the untouched screenshot. Reveal the
            # same text node against black without rebuilding any glyphs.
            svg.locator('[data-order="0"] g[role=img] path').evaluate_all(
                "ps=>ps.forEach(p=>p.setAttribute('fill','#000000'))")
            probe = svg.screenshot(path=out/'contrast.png')
            assert Image.open(BytesIO(probe)).convert('RGB').tobytes() == reference.tobytes()
            report['contrast'] = digest(probe)
    for serial, base in enumerate(('runs','colors',BLACK),13):
        raw = q.package(sample(cases()[0][0],base))
        state = page.evaluate('([d,id])=>reader.openCompatible(new Uint8Array(d),id,2)', [list(raw),serial])
        assert state == ('ok' if base == BLACK else 'drawing:limit'), (base,state)
        assert svg.count() == int(base == BLACK)
        report[base] = dict(input=digest(raw), status=state)
    assert not errors
    page.close()
    return report


def browser_test(site, out):
    handler = partial(CandidateHandler,directory=str(site))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as api:
        server.served = []
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser = api.chromium.launch(args=['--no-sandbox'],
                      executable_path=os.environ.get('CHROME_BIN','/usr/bin/chromium'))
            report = inspect(browser,server,out)
            browser.close()
            report['wasm'] = digest((site/'wasm.wasm').read_bytes())
            assert set(server.served) == {report['wasm']}
            (out/'report.json').write_text(json.dumps(report,indent=2))
        finally:
            server.shutdown()


def build(folder):
    """Flip only the text switch in an isolated source copy."""
    import shutil
    import subprocess
    repo = folder/'copy'
    shutil.copytree(ROOT/'src/rebuild', repo)
    path = repo/'src/package/office/background.rs'
    code = path.read_text()
    anchor = 'const TEXT_TRIAL: bool = false;'
    assert code.count(anchor) == 1 and 'const LAYER_TRIAL: bool = false;' in code
    path.write_text(code.replace(anchor, 'const TEXT_TRIAL: bool = true;'))
    target = folder/'build'
    args = ['cargo','build','--offline','--locked','--manifest-path',repo/'Cargo.toml',
            '--target-dir',target,'--quiet','--example']
    subprocess.run(args+['office'], check=True, env=dict(os.environ,CARGO_PROFILE_DEV_DEBUG='0'))
    subprocess.run(args+['wasm','--release','--target','wasm32-unknown-unknown'], check=True,
                   env=dict(os.environ,RUSTFLAGS='-C link-arg=--max-memory=67108864'))
    site = folder/'site'
    subprocess.run(['node_modules/.bin/tsc','--target','es2022','--module','es2022','--strict',
                    '--lib','es2022,dom','--outDir',site,'web/rebuild/view.ts','web/rebuild/worker.ts'],check=True)
    shutil.copy(layers.vertical.SITE/'index.html',site)
    shutil.copy(target/'wasm32-unknown-unknown/release/examples/wasm.wasm',site)
    return target/'debug/examples/office', site


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    out = Path(tempfile.mkdtemp(prefix='png-text-', dir=ROOT/'target'))
    print(out, flush=True)
    binary, site = build(out)
    native(binary)
    browser_test(site, out)
