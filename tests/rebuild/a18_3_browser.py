"""A18-3 • Reproduce RGB from independent columns and underline masks from a plain title."""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
import json
import os
import subprocess
import sys
from tempfile import mkdtemp
from threading import Thread

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

from a18_3 import BASE, COLORS, SOLID, TEXTS, decks, insert, q
from candidate_browser import CandidateHandler, ROOT, WASM, ensure, vertical
from format_screen import AUDIT

OUT = ROOT / 'target/a18-3'
POINTS = ((48, 48), (480, 48), (912, 48))


def reference(name):
    colors = [bytes.fromhex(c) for c in COLORS[name] or ['FFFFFF']]
    img = Image.new('RGB', (960, 720))
    for x in range(img.width):
        t = (x + .5) / img.width
        rgb = tuple(round(a + (b - a)*t) for a, b in zip(colors[0], colors[-1]))
        img.paste(rgb, (x, 0, x+1, img.height))
    return img


def capture(page, out, key):
    png = page.screenshot(path=out / (key+'.png'))
    return Image.open(BytesIO(png)).convert('RGB')


def geometry(page):
    return page.evaluate("""()=>Array.from(document.querySelectorAll('#page text'),t=>{
            const {x,y,width,height}=t.getBoundingClientRect();
            return [t.textContent,x,y,width,height,getComputedStyle(t).fill]})""")


def compare(page, out, report, baseline):
    masks = {}
    positions = {}
    for sequence, (name, doc) in enumerate(decks(), 1):
        data = q.package(doc)
        result = page.evaluate('([data,n])=>reader.openSection(new Uint8Array(data),n,1)',
                               [list(data), sequence])
        record = report['screens'][name] = {'input': sha256(data).hexdigest(), 'status': result}
        if baseline and name != 'plain':
            ensure(result != 'ok', (name, result))
            continue
        ensure(result == 'ok', (name, result))
        rows = record['rows'] = geometry(page)
        ensure([r[0] for r in rows] == TEXTS[0] and all(
            0 <= x < x+w <= 960 and 49 < y < y+h <= 720 for _,x,y,w,h,_ in rows), name)
        image = capture(page, out, name)
        if name == 'plain':
            first = rows
            # Independent reference. Add decoration directly to the plain SVG without
            # parsing the candidate XML, relying on a fixed split at 2 known characters.
            for i, side in enumerate(('first', 'last')):
                page.evaluate("""i=>{
                  const t=document.querySelector('#page text');
                  t.replaceChildren(...['月次','報告'].map((s,j)=>{
                    const el=document.createElementNS(t.namespaceURI,'tspan');
                    el.textContent=s;
                    el.style.textDecorationLine=i===j?'underline':'none';
                    return el;
                  }))
                }""", i)
                ref = capture(page, out, side+'-ref')
                mask = ImageChops.difference(ref, image).getbbox()
                _, x, y, w, h, _ = first[0]
                ensure(mask and x+i*w/2-2 <= mask[0] and mask[2] <= x+(i+1)*w/2+2 and
                       mask[2]-mask[0] >= w*.4 and mask[1] > y+h/2, (side, mask))
                masks[side] = ref
                positions[side] = geometry(page)
        if name in COLORS:
            ensure(rows == first, (name, rows))
            ref = reference(name)
            ref.save(out / (name+'-ref.png'))
            record['samples'] = []
            for xy in POINTS:
                got, expected = image.getpixel(xy), ref.getpixel(xy)
                ensure(max(abs(a-b) for a,b in zip(got,expected)) <= 2, (name, xy, got, expected))
                record['samples'].append([xy, got, expected])
        else:
            ensure(rows == positions[name] and rows[1] == first[1], (name, rows))
            # Splitting one title into two runs may round an advance. Its centre
            # is invariant within float32 SVG precision. Bound the observed drift.
            dx = rows[0][1] - first[0][1]
            dw = rows[0][3] - first[0][3]
            ensure(abs(dx) <= .0084 and abs(dw) <= .0167 and abs(dx + dw/2) <= .0001 and
                   rows[0][2] == first[0][2] and rows[0][4:] == first[0][4:], (name, dx, dw))
            record['dx_dw'] = [dx, dw]
            ensure(ImageChops.difference(masks[name], image).getbbox() is None, name)


def white_channel(page):
    # Keep the frozen Worker contract for an inherited or explicit white canvas.
    page.evaluate(AUDIT)
    hashes = {}
    for seq, (key, doc) in enumerate((('master', BASE), ('explicit', insert(q.S,
            SOLID.replace('FFE8AF', 'FFFFFF'))), ('nonwhite', insert(q.S, SOLID))), 7):
        data = q.package(doc)
        result = page.evaluate('([data,n])=>reader.openSection(new Uint8Array(data),n,1)',
                               [list(data), seq])
        ensure(result == 'ok', (key, result))
        receipt, = page.evaluate('receipts.splice(0)')
        body = json.loads(receipt['source'])
        ensure(len(body.pop('items')) == 2 and body.pop('size') == [960, 720], key)
        expected = {'kind': 'pptx', 'position': 1}
        if key == 'nonwhite':
            expected['background'] = COLORS['solid']
        ensure(body == expected, (key, body))
        hashes[key] = sha256(data).hexdigest()
    return hashes


def validate_channels(page):
    return page.evaluate("""async () => {
        const {validateSection} = await import('./view.js');
        const item = {text:'A😀',rect:[0,0,120,60],px:12,bold:false,fill:null,ink:'000000',row:0,col:0,
            span:0,turn:0,align:0,italic:false,border:false,rowSpan:0,line:0,image:null,
            insets:[0,0,0,0],anchor:0,shadow:null};
        const check = (background, patch) => validateSection(JSON.stringify({
            kind:'pptx',size:[960,720],position:1,background,items:[{...item,...patch}]}),1);
        const underlines = [1,'sng',2,'none'];
        check(['FFFFFF','22AF90'],{underlines});
        const bad = [
            [[],{}], [['url(#a)'],{}], [['FFFFFF','000000','111111'],{}],
            [['FFFFFF'],{underline:'other'}], [['FFFFFF'],{underline:'sng',underlines}],
            [['FFFFFF'],{underlines:[1,'sng',3,'none']}], [['FFFFFF'],{underlines:[1,'sng',1,'none']}],
            [['FFFFFF'],{underlines:[1,'sng',2,'other']}]
        ];
        return bad.filter(args => {try {check(...args); return false} catch {return true}}).length;
    }""")


def main(baseline):
    OUT.mkdir(parents=True, exist_ok=True)
    out = Path(mkdtemp(prefix='screens-', dir=OUT))
    print(out.relative_to(ROOT))
    fonts = subprocess.check_output(['fc-list', ':', 'family', 'style']).splitlines()
    report = dict(wasm=sha256(WASM.read_bytes()).hexdigest(),
                  fonts=sha256(b'\n'.join(sorted(fonts)) + b'\n').hexdigest(), screens={})
    handler = partial(CandidateHandler, directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as api:
        server.served = []
        origin = f'http://127.0.0.1:{server.server_port}'
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = api.chromium.launch(args=['--no-sandbox'], executable_path=(
                None if os.getenv('GITHUB_ACTIONS') == 'true' else os.getenv('CHROME_BIN', '/usr/bin/chromium')))
            report['browser'] = browser.version
            page = browser.new_page(viewport={'width': 1200, 'height': 800}, device_scale_factor=1)
            page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
            page.goto(origin+'/#reader')
            page.wait_for_function('!!window.reader')
            compare(page, out, report, baseline)
            if not baseline:
                report['white_channel'] = white_channel(page)
                report['wire_rejections'] = validate_channels(page)
                ensure(report['wire_rejections'] == 8, 'unexpected section admission')
            browser.close()
            ensure(set(server.served) == {report['wasm']}, 'WASM mismatch')
        finally:
            server.shutdown()
    report['images'] = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(out.glob('*.png'))}
    (out/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    print('A18-3 baseline' if baseline else 'A18-3: 4 backgrounds x 3 points, 2 run masks, E 16/16 F 16/16')


if __name__ == '__main__':
    main(sys.argv[1:] == ['--baseline'])
