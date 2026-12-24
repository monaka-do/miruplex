"""A18-4. Independent trigonometric reference and observed glyph centroids."""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
import json
import math
import os
import subprocess
import sys
from tempfile import mkdtemp
from threading import Thread

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

from a18_4 import ANGLES, deck, geometry, point, q, shadow_deck
from candidate_browser import CandidateHandler, ROOT, WASM, ensure, vertical

OUT = ROOT / 'target/a184'


def reference(base, angle):
    # Transform pixel centres of the unrotated control. No SVG transform or
    # candidate angle/corners are used to construct the rotated image.
    image = base.copy()
    for y in range(100):
        for x in range(100):
            a, b = point(x + .5, y + .5, -(angle or 0))
            rgb = base.getpixel((int(a), int(b))) if 10 <= a < 90 and 30 <= b < 70 else (255,)*3
            image.putpixel((x, y), rgb)
    return image


def frame(page, n, doc):
    data = q.package(doc)
    result = page.evaluate('([data,n])=>reader.openSection(new Uint8Array(data),n,1)', [list(data), n])
    ensure(result == 'ok', (n, result))
    ensure(page.locator('#page text').all_text_contents() == ['F', 'B'], n)
    return capture(page)


def capture(page):
    png = page.screenshot()
    return Image.open(BytesIO(png)).convert('RGB').crop((0, 0, 340, 100))


def marker(image):
    # Red=255 both in the fill and on white. The red deficit is glyph coverage.
    pixels = [(x+.5, y+.5, 255-image.getpixel((x, y))[0]) for y in range(100) for x in range(100)]
    mass = sum(weight for _, _, weight in pixels)
    ensure(25 <= mass/255 <= 55, mass)
    return [sum(pixel[i]*pixel[2] for pixel in pixels)/mass for i in range(2)]


def check_paint(image, black, background, angle):
    # Compare against the same rasterizer with explicit source colours.
    # Subpixel text coverage need not be identical across RGB channels.
    ensure(ImageChops.difference(image, black).getbbox() is None, (angle, 'ink or fill'))
    ensure(ImageChops.difference(image, background).getbbox() is not None, (angle, 'missing F'))
    for y in range(100):
        for x in range(100):
            a, b = point(x+.5, y+.5, -(angle or 0))
            edge = min(a-10, 90-a, b-30, 70-b)
            if edge < -1:
                ensure(image.getpixel((x,y)) == background.getpixel((x,y)) == (255,)*3, (angle,x,y))
            elif edge > 1:
                ensure(background.getpixel((x,y)) == (255,204,102), (angle,x,y))


def require_black(text):
    ensure(text.evaluate("""t => [t, ...t.querySelectorAll('*')].every(node => {
        const style = getComputedStyle(node);
        return style.fill === "rgb(0, 0, 0)" && style.fillOpacity === "1"
            && style.opacity === "1" && style.stroke === "none";
    })"""), 'incorrect glyph paint')


def paint_controls(page, image, angle):
    box = page.locator('#page [data-order="0"]')
    text, rect = box.locator('text'), box.locator('rect')
    require_black(text)
    ink, fill = text.get_attribute('fill'), rect.get_attribute('fill')
    ensure(ink and fill and text.get_attribute('visibility') is None, 'paint attributes')
    try:
        text.evaluate("t=>t.setAttribute('fill','#000000')")
        rect.evaluate("r=>r.setAttribute('fill','#FFCC66')")
        require_black(text)
        black = capture(page)
        text.evaluate("t=>t.setAttribute('visibility','hidden')")
        background = capture(page)
    finally:
        text.evaluate("(t,c)=>{t.setAttribute('fill',c);t.removeAttribute('visibility')}", ink)
        rect.evaluate("(r,c)=>r.setAttribute('fill',c)", fill)
    check_paint(image, black, background, angle)
    if angle is None:
        # A CSS rule overrides SVG presentation attributes in both captures.
        previous = text.get_attribute('style')
        try:
            text.evaluate("t=>t.style.fill='navy'")
            require_black(text)
        except AssertionError:
            pass
        else:
            raise AssertionError('CSS override missed')
        finally:
            text.evaluate("""(t,s)=>s===null ? t.removeAttribute('style')
                : t.setAttribute('style',s)""", previous)
        wrong = black.copy()
        wrong.putpixel((50,50), (254,203,102))
        tinted = black.copy()
        glyph = next((x,y) for y in range(100) for x in range(100)
                     if black.getpixel((x,y))[0] < 100)
        tinted.putpixel(glyph, (0,0,128))
        for bad in (wrong, tinted, background):
            try:
                check_paint(bad, black, background, angle)
            except AssertionError:
                continue
            raise AssertionError('paint mutation missed')


def compare(page, out, base, report):
    origin = marker(base)
    ensure(21 <= origin[0] <= 28 and 46 <= origin[1] <= 53, origin)
    ensure(base.getpixel((50, 50)) == (255, 204, 102), 'F colour')
    ensure(base.getpixel((160, 50)) == (102, 204, 255), 'B colour')
    ensure(base.crop((125, 35, 150, 65)).convert('L').getextrema()[0] < 30, 'B glyph')
    white = Image.new('RGB', (120, 100), 'white')
    ensure(ImageChops.difference(base.crop((220, 0, 340, 100)), white).getbbox() is None, 'hidden')
    for n, angle in enumerate(ANGLES, 2):
        image = frame(page, n, deck(angle, angle))
        image.save(out / f'{angle}.png')
        expected = reference(base, angle)
        # An unrotated neighbour must remain pixel-identical, including the
        # intervening white background and the region of the hidden shape.
        ensure(ImageChops.difference(image, expected).crop((100, 0, 340, 100)).getbbox() is None, angle)
        target = point(*origin, angle)
        seen = marker(image)
        drift = math.dist(seen, target)
        ensure(drift <= 1, (angle, target, seen, drift))
        paint_controls(page, image, angle)
        # The marker must move with its box, not merely be present in the DOM.
        boxes = page.evaluate("""()=>Array.from(document.querySelectorAll('#page [data-order]'), box=>{
            const {x,y,width,height}=box.getBoundingClientRect();
            return [x,y,width,height]})""")
        ensure(len(boxes) == 2, boxes)
        for actual, want in zip(boxes, (geometry(angle)[1], [120,30,80,40])):
            ensure(max(abs(a-b) for a,b in zip(actual,want)) <= .01, (angle, boxes, want))
        # A19. Emit one receipt per element only after the DOM and pixel checks above.
        report['screens'][str(angle)] = dict(elements=[dict(id=k,D=True,S=True,V=True,Q=True) for k in ('F','B')],
            origin=origin, expected=target, actual=seen, drift=drift,
            boxes=boxes, input=sha256(q.package(deck(angle, angle))).hexdigest())

    # Independent supplemental safety controls, outside the 6-angle score.
    report['shadow'] = {}
    for n, flag in enumerate((0, 1, None), 8):
        doc = shadow_deck(flag)
        image = frame(page, n, doc)
        image.save(out / f'shadow-{flag}.png')
        down, left = image.getpixel((50, 93)), image.getpixel((27, 50))
        black, white = (0,)*3, (255,)*3
        ensure((down, left) == ((black, white) if flag == 0 else (white, black)), (flag, down, left))
        report['shadow'][str(flag)] = dict(input=sha256(q.package(doc)).hexdigest(), down=down, left=left)


def channel_rejections(page):
    return page.evaluate("""async () => {
        const {validateSection} = await import('./view.js');
        const item = {text:'F',rect:[10,30,80,40],px:20,bold:false,fill:'FFCC66',ink:'000000',
            row:0,col:0,span:0,turn:0,align:0,italic:false,border:false,rowSpan:0,line:0,
            image:null,insets:[9.6,4.8,9.6,4.8],anchor:1,shadow:null};
        const check = patch => validateSection(JSON.stringify({
            kind:'pptx',size:[960,720],position:1,items:[{...item,...patch}]}),1);
        check({angle:5400000,turn:1});
        check({angle:2700000});
        const bad = [{angle:null},{angle:'0'},{angle:1.5},{angle:2147483648},{angle:-2147483649},
            {angle:5400000},{turn:1},{angle:2700000,turn:1},{angle:-5400000,turn:1},
            {angle:5400000,turn:1,rect:[10,0,80,40]}];
        return bad.filter(patch => {try {check(patch); return false} catch {return true}}).length;
    }""")


def main(refs):
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / 'reference' if refs else Path(mkdtemp(prefix='screens-', dir=OUT))
    out.mkdir(exist_ok=True)
    print(out.relative_to(ROOT))
    handler = partial(CandidateHandler, directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as api:
        server.served = []
        origin = f'http://127.0.0.1:{server.server_port}'
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = api.chromium.launch(args=['--no-sandbox'], executable_path=(
                None if os.getenv('GITHUB_ACTIONS') == 'true' else os.getenv('CHROME_BIN', '/usr/bin/chromium')))
            page = browser.new_page(viewport={'width': 1200, 'height': 800}, device_scale_factor=1)
            page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
            page.goto(origin+'/#reader')
            page.wait_for_function('!!window.reader')
            base = frame(page, 1, deck(None))
            for angle in ANGLES:
                reference(base, angle).save(out / f'{angle}-ref.png')
            fonts = subprocess.check_output(['fc-list', ':', 'family', 'style']).splitlines()
            report = dict(wasm=sha256(WASM.read_bytes()).hexdigest(), browser=browser.version,
                          viewport=[1200, 800], dpr=1, screens={},
                          fonts=sha256(b'\n'.join(sorted(fonts)) + b'\n').hexdigest())
            if not refs:
                report['wire_rejections'] = channel_rejections(page)
                ensure(report['wire_rejections'] == 10, 'rotation channel')
                compare(page, out, base, report)
            browser.close()
            ensure(set(server.served) == {report['wasm']}, 'WASM mismatch')
        finally:
            server.shutdown()
    report['images'] = {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(out.glob('*.png'))}
    (out/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    if not refs:
        print('A18-4: 6 angles N=D=S=V=Q=12 E=F=100% hidden=0 extra=0 unknown=0 max drift',
              max(v['drift'] for v in report['screens'].values()))


if __name__ == '__main__':
    main(sys.argv[1:] == ['--refs'])
