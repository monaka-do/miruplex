"""Synthetic baseline/candidate comparison. See evidence/worker-image-scan for build steps."""
from base64 import b64encode
from contextlib import ExitStack, contextmanager
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
from statistics import median
import sys
from threading import Thread
from unittest.mock import patch

from PIL import Image
from playwright.sync_api import sync_playwright
import a5
import images

OUT = a5.ROOT / 'target/worker-scan'
MODULE = Path(__file__).with_suffix('.mjs').read_text()


@contextmanager
def site(name):
    directory = OUT/name
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(a5.CandidateHandler, directory=str(directory))) as server:
        server.served = []
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def page_for(browser, server, name, instrument=False):
    page = browser.new_page(viewport=dict(width=1100, height=1300), service_workers='block')
    origin = f'http://127.0.0.1:{server.server_port}'
    def route(r):
        url = r.request.url
        if url == origin+'/scan.js':
            return r.fulfill(body=MODULE, content_type='text/javascript')
        if url not in [origin+p for p in ('/', '/view.js', '/worker.js', '/wasm.wasm')]:
            return r.abort()
        if instrument and url == origin+'/view.js':
            js = (OUT/name/'view.js').read_text()
            marker = 'paths.set(color, (path ?? "")'
            assert js.count(marker) == 1
            guard = 'if (typeof document === "undefined") throw Error("worker path"); globalThis.pathWrites++; '
            return r.fulfill(body=js.replace(marker,guard+marker),
                             content_type='text/javascript')
        r.continue_()
    page.context.route('**/*',route)
    page.goto(origin+'/#reader')
    return page


def sample(colors, over):
    files = a5.unpack(a5.mixed('pptx',0))
    w, h = 256, 16 if colors else 128
    def png(width,height):
        im = Image.new('RGB',(width,height))
        im.putdata([(i%256,i//256,0) if colors else (i%2,0,0) for i in range(width*height)])
        data = BytesIO()
        im.save(data,format='PNG')
        return data.getvalue()
    files['tile.png'] = png(w,h if over else h-1)
    files['normal.png'] = png(1,1)
    return a5.pack(files)


def verify(browser,name):
    directory = OUT/name
    with site(name) as server:
        page = page_for(browser,server,name,True)
        counts = page.evaluate("async()=> (await import('./scan.js')).controls()")
        assert counts['mode'] == ('paths' if name=='old' else 'check')
        # Trip the same path builder in the actual module Worker, never in the viewer.
        guarded,_ = page.evaluate(a5.OPEN,[b64encode(a5.mixed('pptx',0)).decode(),1,2])
        assert guarded == ('drawing:invalid' if name=='old' else 'ok'), guarded
        page.close()
        page = page_for(browser,server,name)
        checks = {}
        for colors in (False,True):
            for over in (True,False):
                status,_ = page.evaluate(a5.OPEN,[b64encode(sample(colors,over)).decode(),1,2])
                assert status == ('drawing:limit' if over else 'ok'),(colors,over,status)
        for index,kind in enumerate(('word','excel','pptx'),2):
            result,_ = page.evaluate(a5.OPEN,[b64encode(a5.mixed(kind,0)).decode(),index,2])
            assert result=='ok', (kind,result)
            svg=page.locator('#page').inner_html()
            shot=page.locator('#page').screenshot(path=directory.parent/f'{name}-{kind}.png')
            checks[kind]=[sha256(svg.encode()).hexdigest(),sha256(Image.open(BytesIO(shot)).convert('RGBA').tobytes()).hexdigest()]
        page.close()
        row = dict(manifest=counts['digest'], checks=checks, wasm=sha256((directory/'wasm.wasm').read_bytes()).hexdigest())
        if name=='new':
            assert row == json.loads((OUT/'old.json').read_text()),row
        (OUT/f'{name}.json').write_text(json.dumps(row))
        print(name,counts['mode'],'direct checks + 4 Worker cases + 3 screens',browser.version)


def regression():
    directory = OUT/'new'
    # A5 also has an unrelated A1 corpus measurement. Run only synthetic assertions.
    with patch.object(a5.vertical,'SITE',directory), patch.object(a5,'SHOTS',OUT/'a5'), \
         patch.object(images,'SHOTS',OUT/'a3'), patch.object(a5,'measure',lambda show: None):
        images.main()
        a5.main()


def bench(browser):
    with ExitStack() as stack:
        pages = {}
        rows = {name:[] for name in ('old','new')}
        for name in rows:
            page = page_for(browser,stack.enter_context(site(name)),name)
            pages[name] = page
            page.evaluate("""async()=>{
                window.mainRun=await (await import('./scan.js')).timer(false);
                const w = new Worker('./scan.js',{type:'module'});
                await new Promise((ok,no)=>{ w.onmessage=ok;w.onerror=no; });
                window.run=async n=>{
                    const worker=await new Promise(ok=>{w.onmessage=e=>ok(e.data);w.postMessage(n)});
                    return [worker,mainRun(n)];
                };
            }""")
        doc = b64encode(a5.mixed('pptx',0)).decode()
        for i in range(12):
            for name in (list(rows) if i%2==0 else list(reversed(rows))):
                page=pages[name]
                page.bring_to_front()
                times = page.evaluate("()=>run(10)")
                elapsed = page.evaluate("""async b=>{
                    const input=Uint8Array.from(atob(b),c=>c.charCodeAt(0));
                    const t=performance.now();
                    if (await reader.openDisplay(input,1,2)!=='ok') throw Error('display');
                    return performance.now()-t;
                }""",doc)
                if i>=2:
                    rows[name].append(times+[elapsed])
        for name, data in rows.items():
            print(name,'Worker, main, Reader ms', [round(median(col),3) for col in zip(*data)])
        (OUT/'timing.json').write_text(json.dumps(rows))


if __name__=='__main__':
    mode,=sys.argv[1:]
    if mode=='regression':
        regression()
    else:
        with sync_playwright() as api, api.chromium.launch(executable_path=os.environ.get('CHROME_BIN')) as browser:
            if mode=='bench':
                bench(browser)
            else:
                assert mode in ('old','new')
                verify(browser,mode)
