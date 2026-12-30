"""Synthetic rich Transitional decks. No user files and no original-score inputs."""
import json
import re
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image

import a18_1 as n
from a28_png_text import box, para
from images import rejections

q = n.q
TOKEN = 'MASKED_TEXT'
FIFTH = n.slide(5)
PIC = (b'<p:pic><p:nvPicPr><p:cNvPr id="61" name="tile" descr="MASKED_ALT"/>'
       b'<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
       b'<p:blipFill><a:blip r:embed="img"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
       b'<p:spPr><a:xfrm><a:off x="6858000" y="3810000"/><a:ext cx="914400" cy="914400"/>'
       b'</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
TILES = {key: next(src)[1:3] for src in [rejections()] for key in ['cmyk', 'png16']}
REASONS = {'cmyk': 'unsupported-cmyk-jpeg', 'png16': 'unsupported-png16'}


def tile(width=32, height=32):
    stream = BytesIO()
    Image.new('RGB', (width, height), (8, 64, 128)).save(stream, 'PNG')
    return 'png', stream.getvalue()


def insert(doc, pos, data, key):
    ext, buf = data
    name = f'{key}.{ext}'
    doc['ppt/media/'+name] = buf
    owner = n.slide(pos)
    doc[owner] = doc[owner].replace(b'</p:spTree>', PIC+b'</p:spTree>')
    rel = n.rels(owner)
    edge = n.edge('img', 'image', '../media/'+name)
    doc[rel] = doc[rel].replace(b'</Relationships>', edge.encode()+b'</Relationships>')


def deck(data=None):
    d = n.deck(1, False)
    for part in (q.L, q.M):
        d[part] = re.sub(rb'<p:sp>.*?</p:sp>', b'', d[part], flags=re.S)
    s, r = d[n.slide(1)], d[n.rels(n.slide(1))]
    d = n.add(d, n.CT, '</Types>', '<Default Extension="png" ContentType="image/png"/>')
    for i in range(1, 7):
        if i > 1:
            d = n.add(d, q.P, '</p:sldIdLst>', f'<p:sldId id="{255+i}" r:id="s{i}"/>')
            d = n.add(d, n.rels(q.P), '</Relationships>', n.edge(f's{i}', 'slide', f'slides/slide{i}.xml'))
            d = n.add(d, n.CT, '</Types>', f'<Override PartName="/{n.slide(i)}" ContentType="{n.MIME}slide+xml"/>')
        item = b'' if i == 6 else box(para(TOKEN if i == 5 else f'Page{i}', '000000'))
        d[n.slide(i)] = re.sub(rb'<p:sp>.*?</p:spTree>', item+b'</p:spTree>', s, flags=re.S)
        d[n.rels(n.slide(i))] = r
    insert(d, 5, tile() if data is None else data, 'tile')
    return d


def read(binary, d, *args):
    return q.run_cli(binary, q.package(d), *args)


def baseline(binary):
    for key, data in [('normal', None), *TILES.items()]:
        d = deck(data)
        result = read(binary, d, '--display')
        print(key, sha256(q.package(d)).hexdigest(), result.get('status'), len(result.get('pages', [])))
        if key == 'normal':
            assert len(result.get('pages', [])) == 6 and result['pages'][5]['items'] == [], str(result)[:350]
        else:
            assert result['status'] == REASONS[key] and not result.get('pages'), str(result)[:350]


def damaged():
    d = deck(TILES['png16'])
    part = 'ppt/media/tile.png'
    xml = d[FIFTH]
    rel = n.rels(FIFTH)
    yield 'duplicate-placement', {**d, FIFTH: xml.replace(PIC, PIC+PIC.replace(b'id="61"', b'id="71"'))}
    both = d.copy()
    insert(both, 3, TILES['png16'], 'tile')
    yield 'shared', both
    two = d.copy()
    insert(two, 3, TILES['cmyk'], 'two')
    yield 'two', two
    yield 'hidden', {**d, FIFTH: xml.replace(b'<p:sld ', b'<p:sld show="0" ')}
    yield 'missing', {**d, FIFTH: xml.replace(b'r:embed="img"', b'r:embed="lost"')}
    yield 'external', {**d, rel: d[rel].replace(b'Target="../media/tile.png"',
                                               b'TargetMode="External" Target="https://example.invalid/img"')}
    link = n.edge('other', 'image', '../media/tile.png')
    yield 'layout', n.add(d, n.rels(q.L), '</Relationships>', link)
    yield 'bad-crc', {**d, part: d[part][:-1]+bytes([d[part][-1] ^ 1])}
    yield 'bad-eoi', deck(('jpeg', TILES['cmyk'][1][:-1]))
    yield 'trailing', {**d, part: d[part]+b'x'}
    late = d.copy()
    insert(late, 6, ('png', tile()[1][:-1]), 'zzz')
    yield 'late', late
    yield 'unused', {**d, 'ppt/media/zzz.png': tile()[1][:-1]}
    yield 'd11', deck(tile(1025, 1024))
    oversize = d.copy()
    insert(oversize, 6, tile(4097, 1), 'zzz')
    yield 'd11-after', oversize
    yield 'cumulative', cumulative(True)


def cumulative(over=False):
    d = deck(TILES['png16'])
    for i in range(1, 5):
        insert(d, i, tile(1024, 1024 if i < 4 else 1023), f'tile{i}')
    if over:
        insert(d, 6, tile(1, 1), 'over')
    return d


def native(normal, trial):
    control = deck()
    ref = read(normal, control, '--display')
    assert ref == read(trial, control, '--display')
    assert read(normal, control) == read(trial, control)
    for pos, entry in enumerate(ref['pages'], 1):
        assert entry['position'] == pos and entry['size'] == [960,720]
        texts = [it['text'] for it in entry['items'] if it.get('text')]
        assert texts == ([] if pos == 6 else [TOKEN if pos == 5 else f'Page{pos}'])
    for key, data in TILES.items():
        d = deck(data)
        strict = read(normal, d)
        assert not strict.get('pages') and read(trial, d) == strict
        assert read(normal, d, '--display')['status'] == REASONS[key]
        out = read(trial, d, '--display')
        assert len(out.get('pages', [])) == 6 and 'MASKED_' not in json.dumps(out), key
        for i, (entry, original) in enumerate(zip(out['pages'], ref['pages'], strict=True), 1):
            assert entry.pop('isolation') == dict(page=5,total=6,reason=key)
            if i == 5:
                assert entry['items'] == [] and entry['position'] == 5
            else:
                assert entry == original, (key, i)
    assert len(read(trial, deck(tile(1024,1024)), '--display')['pages']) == 6
    exact = read(trial, cumulative(), '--display')
    assert exact['pages'][4]['isolation'] == dict(page=5,total=6,reason='png16')
    for name, d in damaged():
        before = read(normal, d, '--display')
        after = read(trial, d, '--display')
        print(name, before.get('stage'), before.get('status'), after.get('stage'), after.get('status'))
        assert not before.get('pages') and before == after, name
        if name in ('d11','d11-after','cumulative'):
            assert after['status'] == 'limit'
        if name in ('bad-crc','bad-eoi','trailing','late','unused'):
            assert after['status'] == 'invalid'
    print('native isolation OK')


def browser(site):
    import os
    from functools import partial
    from http.server import ThreadingHTTPServer
    from threading import Thread
    from playwright.sync_api import sync_playwright
    from candidate_browser import CandidateHandler, font_identity
    handler = partial(CandidateHandler, directory=str(site))
    with ThreadingHTTPServer(('127.0.0.1',0), handler) as server, sync_playwright() as api:
        server.served = []
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            client = api.chromium.launch(args=['--no-sandbox'],
                                        executable_path=os.environ.get('CHROME_BIN','/usr/bin/chromium'))
            print(client.version, font_identity(), flush=True)
            inspect(client, server, site.parent)
            client.close()
            assert set(server.served) == {sha256((site/'wasm.wasm').read_bytes()).hexdigest()}
        finally:
            server.shutdown()


def inspect(client, server, out):
    from base64 import b64encode

    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    page = client.new_page(viewport=dict(width=1200, height=1000), device_scale_factor=1,
                           service_workers='block')
    errors = []

    def allow(req):
        if req.request.url not in allowed or req.request.method != 'GET':
            errors.append('unexpected request')
            return req.abort()
        req.continue_()

    page.context.route('**/*', allow)
    page.on('pageerror', lambda _: errors.append('page error'))
    page.goto(origin+'/#reader')
    page.wait_for_function('!!window.reader')
    page.evaluate("""()=>{
        window.host=document.querySelector('#page');
        host.style.height='auto';
        window.bytes=b=>Uint8Array.from(atob(b),c=>c.charCodeAt(0));
        window.leaks=0;
        new MutationObserver(records=>{
          for(const r of records) for(const n of r.addedNodes) {
            if((n.outerHTML || n.textContent).includes('MASKED_')) leaks++;
          }
        }).observe(host,{childList:true,subtree:true});
    }""")
    svg = page.locator('#page > svg')
    notice = page.get_by_role('status')

    def encode(d):
        return b64encode(q.package(d)).decode()

    def show(b, doc, pos):
        result, state = page.evaluate("""async ([b,id,i])=>[
            await reader.openDisplay(bytes(b),id,i),reader.snapshot()
        ]""", [b,doc,pos])
        assert not state['live'] and not state['queue'] and state['executions']==state['releases']
        return result, state

    def cleared():
        state = page.evaluate('()=>{reader.clear();return reader.snapshot()}')
        assert not state['reserved'] and not state['live'] and not state['queue']
        assert not page.locator('#page').inner_html()

    control = encode(deck())
    reference = {}
    for pos in range(1,7):
        result, state = show(control, 1, pos)
        assert result == 'ok' and state['position'] == pos and state['display']['status']=='complete', (pos,result)
        assert not notice.count() and svg.is_visible()
        if pos == 5:
            assert TOKEN in svg.text_content() and state['display']['displayedImages']==1
        else:
            assert svg.text_content() == (f'Page{pos}' if pos < 5 else '')
            reference[pos] = svg.screenshot()
    cleared()
    page.evaluate('leaks=0')
    for doc, (key, data) in enumerate(TILES.items(), 2):
        b = encode(deck(data))
        label = 'CMYK JPEG' if key == 'cmyk' else '16bit PNG'
        for idx, pos in enumerate((1,2,3,4,5,6,5,4,5,6), 1):
            result, state = show(b, doc, pos)
            assert result == 'ok' and state['position']==pos and state['documentId']==doc and state['history']==idx, (key,pos,result)
            assert state['display']['status']=='partial' and state['display']['displayedImages']==0
            assert notice.is_visible() and all(s in notice.inner_text() for s in ('部分表示','5/6',label))
            assert 'MASKED_' not in page.content() and not page.evaluate('leaks')
            if pos == 5:
                assert not svg.is_visible() and not svg.text_content() and not svg.locator('[data-order]').count()
            else:
                assert svg.is_visible() and svg.screenshot()==reference[pos], (key,pos)
            if idx <= 6 and pos in (4,5,6):
                page.locator('#page').screenshot(path=out/f'{key}-{pos}.png')
        before = page.locator('#page').inner_html()
        assert page.evaluate("""async b=>{
            const promise=reader.openDisplay(bytes(b),reader.snapshot().documentId,5);
            reader.cancel();return await promise;
        }""", b)=='cancelled'
        assert page.locator('#page').inner_html()==before
        newer = page.evaluate("""async ([b,c])=>{
            const old=reader.openDisplay(bytes(b),reader.snapshot().documentId,5);
            const current=reader.openDisplay(bytes(c),50,1);
            return [await old,await current,reader.snapshot()];
        }""", [b,control])
        assert newer[:2]==['cancelled','ok'] and newer[2]['history']==1
        assert not notice.count() and svg.screenshot()==reference[1] and not page.evaluate('leaks')
        cleared()
    for doc,(name,d) in enumerate(damaged(), 100):
        result,state = show(encode(d),doc,1)
        assert result!='ok' and not result.startswith(('worker:','viewer:')), (name,result)
        assert not state['history'] and not state['reserved'] and not page.locator('#page').inner_html()
    # Reuse A5's existing display controls without its benchmark.
    import a5
    for kind, index, order in [('word',1,1), ('word',3,29), ('word',2,32),
                               ('excel',1,1), ('pptx',1,2)]:
        for i in (0, index):
            result, state = show(b64encode(a5.mixed(kind,i)).decode(), 200, 2)
            assert result == 'ok', (kind,i,result)
            frames = [dict(order=order,reason='unsupported-png16')] if i else []
            assert state['display'] == dict(status='partial' if i else 'complete',
                displayedImages=(3 if kind=='word' else 2)-len(frames), faithfulImages=None,frames=frames)
            assert notice.count() == len(frames)
            cleared()
    print('A5 regression: 5 complete + 5 partial')
    assert not errors and not page.evaluate('leaks')
    print('browser 6 complete, 2 x 10 partial, cancel/switch/clear, negatives', doc-99)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    {'baseline': baseline, 'native': native, 'browser': browser}[sys.argv[1]](*(Path(p) for p in sys.argv[2:]))
