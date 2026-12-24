"""A20. Conditional formats in a synthetic grid, separate from original success."""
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

# Run the same boundary check on the renderer module alone or in Chromium.
VALIDATE = """validateSection => {
    const base = {text:"2", rect:[0,0,80,24], px:14, bold:false, fill:null, ink:"000000",
                  row:1,col:1,span:1,turn:0,align:2,italic:false,border:false,rowSpan:0,
                  line:0,image:null,wrap:false,missing:false};
    function valid(conditional, overrides={}) {
        const section = {size:[960,720],kind:"excel",position:1,items:[{...base,conditional,...overrides}]};
        try { validateSection(JSON.stringify(section),1); return true; } catch { return false; }
    }
    const bar = ["bar",0.6,"5B9BD5",false,true];
    if (!valid(bar) || !valid(["light",0]) || !valid(["bar",1,"FFFFFF",true,false]))
        throw Error("supported rule rejected");
    for (const bad of [null,{},[],["light",-1],["light",3],["light","1"],["light",1,2],
         ["bar",0],["bar",-0.1,"FFFFFF",false,true],["bar",1.01,"000000",true,false],
         ["bar","1","000000",true,false],["bar",0.5,"url(#foo)",true,false],
         ["bar",0.5,"FFFFFF",0,true],["bar",0.5,"FFFFFF",false,null],["image",0]])
        if (valid(bad)) throw Error("invalid rule accepted");
    for (const cell of [{text:""},{text:" ",missing:true},{wrap:true},{span:2},{rotation:45},
                        {rect:[0,0,20,24]},{rowSpan:2}])
        if (valid(["light",1],cell)) throw Error("unsupported cell accepted");
}"""

# Fixed geometry and colors of this synthetic control. No Office screenshot involved.
TEXT = (("2", "1", "0.5", "-1"), ("6", "2", "0.95", "0"), ("10", "3", "1.1", "1"))
LIGHTS = ("F8696B", "FFEB84", "63BE7B")
BARS = (12, 36, 60)


def digest(data):
    return sha256(data).hexdigest()


def inspect(browser, server):
    from a20 import fixture, chart_fixture

    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    folder = ROOT/'target/a20'
    folder.mkdir(parents=True, exist_ok=True)
    out = mkdtemp(prefix='screens-', dir=folder)
    out = ROOT/out
    report = dict(browser=browser.version, wasm=digest(WASM.read_bytes()), font=font_identity(),
                  viewport=[1200, 800], dpr=1, elements=[],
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
    page.evaluate("async () => (" + VALIDATE + ")((await import('/view.js')).validateSection)")
    data = fixture()
    status = page.evaluate('d=>reader.openSection(new Uint8Array(d),1,1)', list(data))
    assert status == 'ok', status
    dom = page.locator('#page svg[data-order]').evaluate_all("""nodes=>nodes.map(n=>{
        function bounds(el) {
            const {x,y,width,height}=el.getBoundingClientRect();
            return [x,y,width,height];
        }
        const mark=n.querySelector('[data-conditional]');
        const text=n.querySelector('text');
        return {row:+n.dataset.row,col:+n.dataset.column,value:text.textContent,
                rect:bounds(n),text:bounds(text),kind:mark?.dataset.conditional??null,
                mark:mark?bounds(mark):null,stroke:mark?.getAttribute('stroke')??null,
                inFront:!mark || !!(mark.compareDocumentPosition(text)&Node.DOCUMENT_POSITION_FOLLOWING)};
    })""")
    raw = page.locator('#page').screenshot(path=out/'grid.png')
    image = Image.open(out/'grid.png').convert('RGB')

    def pixel(x, y, rgb):
        assert image.getpixel((x,y)) == tuple(bytes.fromhex(rgb)), (x, y, image.getpixel((x,y)), rgb)

    assert len(dom) == 12
    for i, c in enumerate(dom):
        row, col = divmod(i, 4)
        x, y = col*64, row*20
        assert (c['row'], c['col']) == (row+1, col+1)
        assert c['rect'] == [x,y,64,20] and c['value'] == TEXT[row][col] and c['inFront']
        tx, ty, tw, th = c['text']
        assert tx >= x and tx+tw <= x+65 and ty >= y-1 and ty+th <= y+21 and min(tw,th)>0
        # Numeric glyphs must be visible over fills and bars, not merely present in the DOM.
        assert any(max(p)<90 for p in image.crop((x+20,y,x+64,y+20)).getdata())
        if col == 0:
            assert c['kind'] == 'bar' and c['mark'] == [x+2,y+2,BARS[row],16]
            pixel(x+4, y+4, '5B9BD5')
            if row < 2:
                pixel(x+4+BARS[row], y+4, 'FFFFFF')
        elif col == 2:
            assert c['kind'] == 'light' and c['mark'] == [x+3.5,y+4.5,11,11] and tx >= x+20
            pixel(x+9, y+10, LIGHTS[row])
        else:
            assert c['kind'] is None
            pixel(x+5, y+5, LIGHTS[row] if col == 1 else 'FCE4D6' if row == 0 else 'FFFFFF')
        report['elements'].append(dict(id='ABCD'[col]+str(row+1),D=True,S=True,V=True,Q=True))
    chart = chart_fixture()
    assert page.evaluate('d=>reader.openSection(new Uint8Array(d),2,1)', list(chart)) == 'ok'
    assert page.locator('[data-chart="line"]').count() == 1
    assert page.locator('[data-conditional="bar"]').count() == 1
    report['chart'] = digest(chart)
    assert not errors and set(server.served) == {report['wasm']}
    report.update(input=digest(data), png=digest(raw), dom=dom)
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print('A20 synthetic 12/12',out.relative_to(ROOT))


if __name__ == '__main__':
    if not __debug__:
        sys.exit('A20 requires assertions')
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
