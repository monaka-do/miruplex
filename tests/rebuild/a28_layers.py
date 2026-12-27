"""A28-28 local layered-background trial. Normal builds must still refuse it."""
import json, os, shutil, subprocess, tempfile
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
from threading import Thread
from PIL import Image
from playwright.sync_api import sync_playwright
from a23 import CandidateHandler, ROOT, font_identity, digest, vertical
import a28_stream_browser as stream
import a28_fg_browser as fg
from a28_stream import large, n, PIC, q, MEDIA
from pathlib import Path


def shape(color="000000", alpha=50000, x=120, y=80, w=640, h=320, ident=42):
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{ident}" name="layer"/><p:cNvSpPr/>'
            f'<p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{x*9525}" y="{y*9525}"/>'
            f'<a:ext cx="{w*9525}" cy="{h*9525}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            f'<a:solidFill><a:srgbClr val="{color}"><a:alpha val="{alpha}"/>'
            '</a:srgbClr></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr></p:sp>').encode()


def layered(ink, owner=PIC):
    doc = large()
    end = b'</p:spTree>'
    assert doc[owner].count(end) == 1
    doc[owner] = doc[owner].replace(end, ink+end)
    return doc


def build(folder):
    repo = folder/'trial'
    shutil.copytree(ROOT/'src/rebuild', repo)
    file = repo/'src/package/office/background.rs'
    source = file.read_text()
    anchor = 'const LAYER_TRIAL: bool = false;'
    assert source.count(anchor) == 1
    file.write_text(source.replace(anchor, 'const LAYER_TRIAL: bool = true;'))
    target = folder/'build'
    args = ['cargo','build','--locked','--offline','--manifest-path',repo/'Cargo.toml',
            '--target-dir',target,'--quiet','--example']
    subprocess.run(args+['office'], check=True, env=dict(os.environ,CARGO_PROFILE_DEV_DEBUG='0'))
    subprocess.run(args+['wasm','--release','--target','wasm32-unknown-unknown'],
                   env=dict(os.environ,RUSTFLAGS='-C link-arg=--max-memory=67108864'),check=True)
    site = folder/'site'
    subprocess.run(['node_modules/.bin/tsc','--target','es2022','--module','es2022','--strict',
                    '--lib','es2022,dom','--outDir',site,'web/rebuild/view.ts','web/rebuild/worker.ts'],check=True)
    shutil.copy(vertical.SITE/'index.html',site)
    shutil.copy(target/'wasm32-unknown-unknown/release/examples/wasm.wasm',site)
    return target/'debug/examples/office', site


def native(binary):
    doc = layered(shape())
    mode = ['--compatible']
    normal = n.OFFICE
    assert n.read(doc, mode)['status'] == 'limit'
    try:
        n.OFFICE = binary
        assert n.read(doc, [])['status'] == 'limit'
        bg, front = n.read(doc, mode)['pages'][1]['items']
        assert bg['image'] == list(doc).index(MEDIA)+1 and bg['rect'] == [0,0,960,540]
        assert front['fill'] == '000000' and front['preset']['opacity'] == .5
        assert front['preset']['frame'] == [120,80,640,320]
        # Count is not a design predicate. Exercise binding of the second item.
        pair = shape()+shape(x=800,w=30,ident=43)
        assert len(n.read(layered(pair),mode)['pages'][1]['items']) == 3
        bad = [shape(alpha=a) for a in (0,100000,100001)]
        bad += [shape(x=-1), shape(x=400), shape().replace(b'<a:noFill/>', b''),
                shape().replace(b'<p:cNvPr ', b'<p:cNvPr hidden="1" '),
                shape().replace(b'</p:sp>',b'<p:txBody/></p:sp>'),
                pair.replace(b'id="43"', b'hidden="1" id="43"')]
        cases = [layered(s) for s in bad]+[layered(shape(),owner) for owner in (q.L,q.M)]
        for data in (doc[MEDIA]+b'x', doc[MEDIA][:-1], doc[MEDIA]+bytes(524289-len(doc[MEDIA]))):
            cases.append({**doc, MEDIA:data})
        for i, case in enumerate(cases):
            assert 'pages' not in n.read(case, mode), i
        print('native negative controls',len(cases))
    finally:
        n.OFFICE = normal


def inspect(browser, server, out):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    errors = []
    page = browser.new_page(viewport={'width':1440,'height':900}, device_scale_factor=1,
                            service_workers='block')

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
    expected = stream.decode_fixed()
    assert digest(expected) == '88f7971361f87f66a720b303d9a04d723f6d76f36a097fc9d22e1f9caad053aa'
    report = dict(font=font_identity(), browser=browser.version, reference=digest(expected))
    # Direct view gate checks, independent of Worker admission.
    assert page.evaluate("""async () => {
        const {imagePaths} = await import('/view.js');
        for (const colors of [false,true]) {
            const width=256, height=colors?16:128;
            const p=new Uint8Array(width*height*3);
            for(let i=0;i<width*height;i++){
                p[3*i]=colors?i:i%2;
                if(colors)p[3*i+1]=i>>8;
            }
            const one={width,height,alpha:false};
            imagePaths([one],[p]);
            try {imagePaths([one,{width:1,height:1,alpha:false}],[p,new Uint8Array(3)]);return false}
            catch(e){if(!(e instanceof RangeError && e.message==='image limit'))throw e}
        }
        return true;
    }""")

    def display(doc, serial):
        return page.evaluate('([d,id])=>reader.openCompatible(new Uint8Array(d),id,2)',
                             [list(q.package(doc)),serial])

    doc = layered(shape())
    assert page.evaluate("""async d=>{
        const p=reader.openCompatible(new Uint8Array(d),1,2); reader.cancel(); return await p;
    }""", list(q.package(doc))) == 'cancelled' and not svg.count()
    for serial, color in enumerate(('000000','FFFFFF','000000'),2):
        raw = layered(shape(color))
        state = display(raw,serial)
        assert state == 'ok', state
        assert svg.count() == 1 and not svg.locator('image,foreignObject,script,a,[href]').count()
        assert svg.locator('g[role=img] path').evaluate_all(
            "ps=>[ps.length,ps.reduce((n,p)=>n+p.getAttribute('d').split('M').length-1,0)]"
        ) == [288,32344]
        data = svg.screenshot(path=out/f'{serial}.png')
        image = Image.open(BytesIO(data)).convert('RGBA')
        assert image.size == (960,540)
        pixels = image.tobytes()
        # Independent geometry. Strict mixing on channels with room for rounding;
        # no assumption of a specific color transfer function or exact rounding.
        observed = set()
        for i in range(960*540):
            y,x = divmod(i,960)
            before, after = expected[i*4:i*4+4], pixels[i*4:i*4+4]
            if 120 <= x < 760 and 80 <= y < 400:
                assert after[3] == 255
                for a,b in zip(before[:3],after[:3]):
                    lo,hi = (0,a) if color=='000000' else (a,255)
                    assert lo <= b <= hi and (hi-lo <= 2 or lo < b < hi), (x,y,a,b)
                observed.add(after)
            else:
                assert before == after, (x,y)
        assert len(observed)>1
        report[str(serial)] = dict(input=digest(q.package(raw)), png=digest(data),
                                   rgba=digest(pixels), distinct=len(observed))
    assert report['2']['rgba'] == report['4']['rgba']
    damaged = {**doc, MEDIA:doc[MEDIA][:-1]+bytes([doc[MEDIA][-1]^1])}
    assert display(damaged,5) != 'ok' and not svg.count()
    assert display(doc,6) == 'ok' and svg.count() == 1 and not errors, errors
    page.close()
    return report


def verify(binary,site):
    native(binary)
    out = Path(tempfile.mkdtemp(prefix='a28-layers-',dir=ROOT/'target'))
    print(out,flush=True)
    handler = partial(CandidateHandler,directory=str(site))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as api:
        server.served = []
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser = api.chromium.launch(args=['--no-sandbox'],
                      executable_path=os.environ.get('CHROME_BIN','/usr/bin/chromium'))
            report = inspect(browser,server,out)
            for module in (stream,fg):
                module.WASM = site/'wasm.wasm'
                module.inspect(browser,server)
            browser.close()
            report['wasm'] = digest((site/'wasm.wasm').read_bytes())
            assert set(server.served) == {report['wasm']}
            (out/'report.json').write_text(json.dumps(report,indent=2))
        finally:
            server.shutdown()


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    with tempfile.TemporaryDirectory(dir=ROOT/'target') as folder:
        verify(*build(Path(folder)))
