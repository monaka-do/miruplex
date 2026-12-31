"""Isolated A28-28 mixed-plane controls. Never enable the trial in a normal build."""
import json
import os
import shutil
import subprocess
import tempfile
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import Thread

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

import a28_png_text as t
from a28_layers import ROOT, MEDIA, PIC, CandidateHandler, digest, font_identity, n, q, shape

RED = 'FF0000'
SINGLE = t.box(t.para('Sample'))
BULLETS = t.box(t.para('Item', mark='•') + t.para('Next', mark='•'))
TRI = t.box(t.para('Title') + t.para('Other', mark='▸'))
RUNS = t.box(t.para('Blue', extra='Gold') + t.para('Next'))
INSIDE = (0, 0, 700, 400)
OUTSIDE = (720, 0, 200, 400)


def layer(rect=INSIDE, alpha=50000, ident=41):
    return shape(RED, alpha, *rect, ident=ident)


def positives():
    # Fixed input geometry, not read from the output or inferred from screenshots.
    return {
        'separate': (OUTSIDE, SINGLE, t.BLACK),
        'touch': ((680, 0, 200, 400), SINGLE, t.BLACK),
        'inside': (INSIDE, SINGLE, t.BLACK),
        'blue-base': (INSIDE, SINGLE, '0000FF'),
        'bullet': (INSIDE, BULLETS, t.BLACK),
        'triangle': (INSIDE, TRI, t.BLACK),
        'runs': (INSIDE, RUNS, t.BLACK),
        'parents': ((0, 0, 960, 540), SINGLE+t.box(t.para('Other'), 43, 290), t.BLACK),
        'same': (INSIDE, t.box(t.para('Sample', RED)), RED),
        'ink-fill': (INSIDE, t.box(t.para('Sample', RED)), t.BLACK),
    }


def negatives():
    rect = layer()
    shapes = {
        'cross': layer((100,0,700,400))+SINGLE,
        'marker-out': layer((125,0,600,400))+BULLETS,
        'reverse': SINGLE+rect,
        'double': rect+layer(ident=44)+SINGLE,
        'text-cross': rect+SINGLE+t.box(t.para('Other'),43),
        'opacity': layer(alpha=50001)+SINGLE,
        'opaque': layer(alpha=100000)+SINGLE,
        'transparent': layer(alpha=0)+SINGLE,
        'hidden': rect.replace(b'<p:cNvPr ', b'<p:cNvPr hidden="1" ')+SINGLE,
        'line': rect.replace(b'<a:noFill/>',b'<a:solidFill><a:srgbClr val="000000"/></a:solidFill>')+SINGLE,
        'rotate': rect+SINGLE.replace(b'<a:xfrm>', b'<a:xfrm rot="5400000">'),
        'effect': rect+SINGLE.replace(b'</p:spPr>',b'<a:effectLst/></p:spPr>'),
        'other-image': rect+SINGLE+b'<p:pic/>',
        'ellipse': rect.replace(b'prst="rect"',b'prst="ellipse"')+SINGLE,
    }
    for key, xml in shapes.items():
        yield key, t.sample(xml)
    doc = t.sample(rect+SINGLE)
    raw = doc[MEDIA]
    yield 'crc', {**doc, MEDIA:raw[:-1]+bytes([raw[-1]^1])}
    yield 'capacity', {**doc, MEDIA:raw+bytes(524289-len(raw))}


def native(binary, normal):
    old = n.OFFICE
    try:
        for key, (rect, text, base) in positives().items():
            doc = t.sample(layer(rect)+text, base)
            n.OFFICE = normal
            refusal = n.read(doc, t.MODE)
            assert (refusal['stage'],refusal['status']) == ('Structure','limit')
            assert not refusal.get('pages')
            n.OFFICE = binary
            refusal = n.read(doc, [])
            assert (refusal['stage'],refusal['status']) == ('Structure','limit')
            assert not refusal.get('pages')
            result = n.read(doc, t.MODE)
            assert result.get('load') == 'compatible', (key,result.get('stage'),result.get('status'))
            bg, fill, *items = result['pages'][1]['items']
            assert bg['image'] == list(doc).index(MEDIA)+1 and bg['rect'] == [0,0,960,540]
            assert fill['fill'] == RED and fill['preset']['opacity'] == .5
            assert fill['rect'] == list(rect)
            assert fill['origin']['element'] == [list(doc).index(PIC)+1, doc[PIC].index(b'<p:sp>'), True]
            for item,(runs,box),(owner,start,offsets) in zip(items,t.expected(doc),t.origins(doc),strict=True):
                assert item['origin']['element'] == [owner,start,True]
                assert item['origin']['text'] == [owner,offsets[0],True]
                assert item['rect'] == box and item['text'] == ''.join(s for s,_ in runs)
                assert item['ink'] == runs[0][1] and item['px'] == 24 and item['fill'] is None
                if len(runs)>1:
                    assert item['runs'][4::6] == [rgb for _,rgb in runs]
                    assert item['runs'][::6] == [sum(len(v) for v,_ in runs[:j+1]) for j in range(len(runs))]
                    for j, offset in enumerate(offsets):
                        assert item['origin'][f'text{j}'] == [owner,offset,True]
        rejected = {}
        for key,doc in negatives():
            result = n.read(doc,t.MODE)
            pair = (result.get('stage'),result.get('status'))
            reason = {'opaque':'invalid','crc':'invalid','capacity':'limit',
                      'other-image':'limit'}.get(key,'unsupported')
            assert not result.get('pages') and pair == ('Structure', reason), (key,pair)
            rejected[key] = pair
        return rejected
    finally:
        n.OFFICE = old


def build(out):
    repo = out/'copy'
    shutil.copytree(ROOT/'src/rebuild',repo)
    path = repo/'src/package/office/background.rs'
    code = path.read_text()
    switch = 'const MIXED_TRIAL: bool = false;'
    assert code.count(switch) == 1
    for name in ('LAYER_TRIAL','TEXT_TRIAL'):
        assert f'const {name}: bool = false;' in code
    path.write_text(code.replace(switch,'const MIXED_TRIAL: bool = true;'))
    target = out/'trial-build'
    args = ['cargo','build','--locked','--offline','--target-dir',target,'--quiet','--manifest-path']
    def compile_host(src,name):
        host = target if name=='mixed' else out/'normal-build'
        subprocess.run(['cargo','build','--locked','--offline','--target-dir',host,'--quiet',
                        '--manifest-path',src/'Cargo.toml','--example','office'],check=True)
        shutil.copy(host/'debug/examples/office',out/name)
    compile_host(ROOT/'src/rebuild','normal')
    compile_host(repo,'mixed')
    assert digest((out/'normal').read_bytes()) != digest((out/'mixed').read_bytes())
    subprocess.run(args+[repo/'Cargo.toml','--example','wasm','--release','--target','wasm32-unknown-unknown'],
                   env=dict(os.environ,RUSTFLAGS='-C link-arg=--max-memory=67108864'),check=True)
    site = out/'site'
    subprocess.run(['node_modules/.bin/tsc','--target','es2022','--module','es2022','--strict',
                    '--lib','es2022,dom','--outDir',site,'web/rebuild/view.ts','web/rebuild/worker.ts'],check=True)
    shutil.copy(t.layers.vertical.SITE/'index.html',site)
    shutil.copy(target/'wasm32-unknown-unknown/release/examples/wasm.wasm',site)


def extra_controls(out):
    """Check inherited content and real effects on the same valid mixed input."""
    original = n.OFFICE
    n.OFFICE = out/'mixed'
    found = {}
    try:
        doc = t.sample(layer()+SINGLE)
        end = b'</p:spTree>'
        shadow = (b'<a:effectLst><a:outerShdw sx="100000" sy="100000" kx="0" ky="0" algn="bl" '
                  b'rotWithShape="0" blurRad="76200" dist="38100" dir="5400000">'
                  b'<a:srgbClr val="000000"><a:alpha val="15000"/></a:srgbClr>'
                  b'</a:outerShdw></a:effectLst>')
        bad = {'shadow': t.sample(layer()+SINGLE.replace(b'</p:spPr>',shadow+b'</p:spPr>'))}
        for name, owner in [('layout',q.L),('master',q.M)]:
            assert doc[owner].count(end)==1
            bad[name] = {**doc,owner:doc[owner].replace(end,t.box(t.para('Other'),73)+end)}
        for name, value in bad.items():
            result = n.read(value,t.MODE)
            assert not result.get('pages') and (result['stage'],result['status']) == (
                'Structure','unsupported'), (name,result.get('stage'),result.get('status'))
            found[name] = 'Structure.unsupported'
        plain = t.sample(SINGLE)
        plain[PIC] = plain[PIC].replace(t.BG,b'')
        plain[n.rels(PIC)] = plain[n.rels(n.slide(1))]
        del plain[MEDIA]
        result = n.read(plain,t.MODE)
        assert (result['stage'],result['status'],result['pages']) == ('Layout','unsupported',[])
        found['white-on-default'] = 'Layout.unsupported'
        pair = t.sample(layer()+SINGLE+layer(OUTSIDE,ident=45))
        result = n.read(pair,t.MODE)
        assert result.get('load')=='compatible' and len(result['pages'][1]['items'])==4
        found['two-rectangles'] = 'compatible'
    finally:
        n.OFFICE = original
    return found


def view_budgets(page):
    # Direct call bypasses the Worker solely to isolate the second gate.
    assert page.evaluate("""async () => {
        const {imagePaths} = await import('/view.js');
        for (const colors of [false,true]) {
            const width=256, height=colors?16:128;
            const p=new Uint8Array(width*height*3);
            for(let i=0;i<width*height;i++){
                p[3*i]=colors?i:i%2;
                if(colors)p[3*i+1]=i>>8;
            }
            imagePaths([{width,height,alpha:false}],[p]);
            try {
                imagePaths([{width,height,alpha:false},{width:1,height:1,alpha:false}],
                           [p,new Uint8Array(3)]);
                return false;
            } catch(e) {
                if(!(e instanceof RangeError && e.message==='image limit'))throw e;
            }
        }
        return true;
    }""")


def inspect(browser, server, out):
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
    report = dict(font=font_identity(), browser=browser.version, trials={})
    view_budgets(page)
    report["view_limits"] = "both at and above"
    serial = 0

    def show(key,doc,want='ok'):
        nonlocal serial
        serial += 1
        raw = t.q.package(doc)
        state = page.evaluate('([d,id])=>reader.openCompatible(new Uint8Array(d),id,2)',[list(raw),serial])
        assert state == want, (key,state,want)
        assert svg.count() == int(want=='ok')
        rec = report['trials'][key] = dict(input=digest(raw),status=state)
        if want!='ok':
            return
        assert not svg.locator('image,foreignObject,script,a,[href]').count()
        assert svg.locator('[data-order="0"] g[role=img] path').count()>0
        data = svg.screenshot(path=out/f'{key}.png')
        rec['png'] = digest(data)
        image = Image.open(BytesIO(data)).convert('RGB')
        assert image.size == (960,540)
        return image

    blank = show('background',t.sample(b''))
    assert blank.getextrema() == ((0,0),)*3
    direct = show('direct',t.sample(SINGLE))
    assert ImageChops.difference(direct,blank).getbbox()
    controls = {}
    for key,(rect,text,base) in positives().items():
        x,y,w,h = rect
        if (rect,base) not in controls:
            ctrl = show('rect-'+key,t.sample(layer(rect),base))
            bg = Image.new('RGB',ctrl.size,'#'+base)
            # Constant opaque samples, integer boundaries. Check contribution,
            # not an exact transfer/rounding law for partially transparent pixels.
            patch = ctrl.crop((x,y,x+w,y+h))
            assert len(patch.getcolors(1) or []) == 1
            r,g,b = patch.getpixel((0,0))
            assert g == 0 and (r==255 if base==RED else 0<r<255)
            assert (0<b<255 if base=='0000FF' else b==0)
            bg.paste(patch,(x,y))
            assert not ImageChops.difference(ctrl,bg).getbbox()
            controls[rect,base] = ctrl
        doc = t.sample(layer(rect)+text, base)
        image = show(key,doc)
        if key == 'separate':
            assert image.crop((0,0,720,540)).tobytes() == direct.crop((0,0,720,540)).tobytes()
        delta = ImageChops.difference(image,controls[rect,base])
        boxes = svg.locator('[data-preset="textBox"]').evaluate_all("""els=>els.map(e=>[
            +e.dataset.order, ['x','y','width','height'].map(k=>+e.getAttribute(k)),
            Array.from(e.querySelectorAll('text'),t=>t.textContent).join('')])""")
        counts = []
        for j,(actual,(runs,box)) in enumerate(zip(boxes,t.expected(doc),strict=True),2):
            assert actual == [j,box,''.join(s for s,_ in runs)],(key,actual)
            a,b,c,d = box
            region = (int(a),int(b),int(a+c),int(b+d))
            count = sum(p!=(0,0,0) for p in delta.crop(region).getdata())
            assert (count==0) == (key=='same'),(key,count)
            colors = set(image.crop(region).getdata())
            assert all(tuple(bytes.fromhex(rgb)) in colors for _,rgb in runs)
            counts.append(count)
            delta.paste('black',region)
        assert counts and not delta.getbbox(), key
        report['trials'][key].update(changed=counts, readability='no contrast' if key=='same' else 'not rated')
    for name in ('runs','colors',t.BLACK):
        show('budget-'+name,t.sample(layer()+SINGLE,name),'ok' if name==t.BLACK else 'drawing:limit')
    assert not errors
    page.close()
    return report


def browser_test(out,rejected):
    site = out/'site'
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
            report['supplement'] = rejected.pop('supplement')
            report['normal_and_strict'] = dict(count=len(positives()),each='Structure.limit')
            report['negative'] = rejected
            assert set(server.served) == {report['wasm']}
            (out/'report.json').write_text(json.dumps(report,indent=2))
            print('mixed controls:',len(positives()),'negative:',len(rejected),'browser:',len(report['trials']))
        finally:
            server.shutdown()


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    folder = Path(tempfile.mkdtemp(prefix='mixed-', dir=ROOT/'target'))
    print(folder,flush=True)
    build(folder)
    browser_test(folder,{**native(folder/'mixed',folder/'normal'), 'supplement':extra_controls(folder)})
