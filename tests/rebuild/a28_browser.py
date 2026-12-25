"""A28-3. Real Reader/Worker, chart marks and provenance from a derived slide."""
from functools import partial
from http.server import ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
from tempfile import mkdtemp
from threading import Thread
from xml.etree import ElementTree as ET

from playwright.sync_api import sync_playwright

from a23 import CandidateHandler, ROOT, WASM, digest, vertical, font_identity
from a28 import control, q, BAR, DONUT, extra_axis, AXIS, pictures


def inspect(browser, server):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin+p for p in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    folder = ROOT/'target/a28'
    folder.mkdir(exist_ok=True)
    out = Path(mkdtemp(prefix='plots-', dir=folder))
    page = browser.new_page(viewport={'width': 1280, 'height': 800}, device_scale_factor=1,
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
    doc = control()
    raw = q.package(doc)
    status = page.evaluate('d=>reader.openDisplay(new Uint8Array(d),1,1)', list(raw))
    assert status == 'ok', (status, page.evaluate('reader.snapshot()'))
    svg = page.locator('#page > svg')
    assert svg.get_attribute('viewBox') == '0 0 1280 720'
    assert svg.locator('g[data-chart=bar]').count() == 2
    assert svg.locator('g[data-chart=doughnut]').count() == 1
    page.evaluate('document.fonts.ready')
    # Derive expected marks from the two original chart parts, independent of Rust.
    def vectors(part):
        root = ET.fromstring(doc[part])
        for series in root.findall('.//{*}ser'):
            yield [float(v.text) for v in series.findall('{*}val//{*}pt/{*}v')]
    bars = svg.locator('g[data-chart=bar]')
    for i, values in enumerate(vectors(BAR)):
        group = bars.nth(i)
        rects = group.locator(':scope > rect')
        assert rects.count() == 5
        labels = group.locator('text').all_text_contents()
        for j, value in enumerate(values):
            mark = rects.nth(j)
            assert mark.get_attribute('fill') == ('#81A4CD', '#1E2761')[i]
            height = float(mark.get_attribute('height'))
            assert math.isclose(height, (499.2-56-48)*value/30)
            assert math.isclose(height + float(mark.get_attribute('y')), 499.2-56)
            assert str(int(value)) in labels
    ring = svg.locator('g[data-chart=doughnut]')
    marks = ring.locator(':scope > path')
    assert marks.count() == 4
    values, = vectors(DONUT)
    labels = ring.locator('text').all_text_contents()
    for i, value in enumerate(values):
        mark = marks.nth(i)
        assert mark.get_attribute('fill') == ('#1E2761','#3E7CB1','#81A4CD','#F2A541')[i]
        arcs = mark.get_attribute('d').split(' A')
        assert len(arcs) == 3
        assert math.isclose(float(arcs[1].split(',')[0]), 158)
        assert math.isclose(float(arcs[2].split(',')[0]), 158*.55)
        assert f'{round(value*100/sum(values))}%' in labels
    for part in (BAR,DONUT):
        root = ET.fromstring(doc[part])
        for node in root.findall('.//{*}title//{*}t') + root.findall('.//{*}ser/{*}cat//{*}pt/{*}v'):
            assert node.text in svg.locator('text').all_text_contents()
    assert svg.evaluate("""s=>[...s.querySelectorAll('text')].every(t=>{
        const b=t.getBBox(), f=t.ownerSVGElement;
        return b.x>=0 && b.y>=0 && b.x+b.width<=f.width.baseVal.value+0.01 &&
            b.y+b.height<=f.height.baseVal.value+0.01 && b.width>0;
    })""")
    from a28 import n
    native = n.read(doc, [])['pages'][0]['items']
    wire = [{k:v for k,v in item.items() if k not in ('sources','origin')} for item in native]
    assert page.evaluate("""async items=>{
        const {validateSection} = await import('./view.js');
        const check = value => validateSection(JSON.stringify({
            position:1,kind:"pptx",size:[1280,720],items:value}),1);
        check(items);
        const rules = ['P-MASTER-OVERRIDE-01/1.0', 'P-NOTES-ORDER-01/1.0', 'P-BAR-AXIS-01/1.0', 'P-DUP-PPR-01/1.0', 'P-BULLET-SIZE-01/1.0', 'P-CHEVRON-INSET-01/1.0'];
        const test = (compatibility, enabled=true) => validateSection(JSON.stringify({
            position:1,kind:'pptx',size:[1280,720],items,compatibility}),1,[],false,false,enabled);
        for(let mask=1;mask<(1<<rules.length);mask++) test(rules.filter((r,i)=>mask & (1<<i)));
        for(const invalid of [[rules[5], rules[4]], [rules[5], rules[5]], [rules[4], rules[4]], [rules[4],rules[3]], [],[rules[3],rules[2]],[rules[3],rules[3]],[rules[2],rules[0]],[rules[2],rules[2]],['unknown'],[rules]]) {
            try {test(invalid)} catch {continue}
            return false;
        }
        let blocked=false;
        try {test([rules[2]],false)} catch {blocked=true}
        if(!blocked) return false;
        for(const [index,value] of [[0,'cache'],[2,'#bad'],[5,''],[5,'M'.repeat(64)],
                [13,1],[14,0],[18,''],[19,''],[20,31]]) {
            const copy=structuredClone(items);copy[0].chart[index]=value;
            try {check(copy)} catch {continue}
            return false;
        }
        return true;
    }""", wire)
    before = svg.evaluate('s=>s.outerHTML')
    png = svg.screenshot(path=out/'charts.png')
    # Capture the strict baseline at the same viewport offset as the notice.
    page.locator('#page').evaluate("p=>p.style.paddingTop='32px'")
    aligned = svg.screenshot()
    page.locator('#page').evaluate("p=>p.style.removeProperty('padding-top')")
    original = q.package(extra_axis())
    page.evaluate("d=>{window.axisInput=new Uint8Array(d)}", list(original))
    assert page.evaluate('reader.openDisplay(axisInput.slice(),2,1)') != 'ok'
    assert not svg.count()
    assert page.evaluate('reader.openCompatible(axisInput.slice(),3,1)') == 'ok'
    notice = page.locator('[data-pptx-compatibility]')
    assert notice.is_visible() and '軸参照' in notice.inner_text()
    assert page.evaluate('reader.snapshot().compatibility') == dict(
        rules=[AXIS], sourceSha256=digest(original))
    page.screenshot(path=out/'axis-notice.png')

    def same_charts():
        assert svg.evaluate('s=>s.outerHTML') == before
        assert notice.is_visible() and svg.bounding_box()['y'] == 32
        assert svg.screenshot() == aligned

    same_charts()
    assert page.evaluate('reader.openDisplay(axisInput.slice(),4,1)') != 'ok'
    assert not svg.count() and not notice.count()
    from PIL import Image
    from io import BytesIO
    mixed = q.package(pictures())
    page.evaluate("d=>{window.mixed=new Uint8Array(d)}", list(mixed))
    assert page.evaluate('reader.openCompatible(mixed.slice(),5,2)') == 'ok'
    assert not svg.locator('[data-chart]').count()
    assert page.evaluate('reader.snapshot().compatibility') == dict(
        rules=[AXIS], sourceSha256=digest(mixed))
    shot = Image.open(BytesIO(svg.screenshot(path=out/'picture.png'))).convert('RGB')
    assert shot.size == (1280,720)
    # Transparent, opaque and partially transparent regions on white.
    for x,y,expected in [(30,70,(255,255,255)), (270,70,(231,111,81)), (90,300,(246,175,119))]:
        actual = shot.getpixel((round(1056+x*.24),round(57.6+y*.24)))
        assert max(abs(a-b) for a,b in zip(actual,expected)) <= 1, (x,y,actual)
    assert page.evaluate('reader.openCompatible(mixed.slice(),6,1)') == 'ok'
    same_charts()
    assert page.evaluate('d=>reader.openCompatible(new Uint8Array(d),7,1)',
                         list(q.package(pictures(True)))) != 'ok'
    assert not svg.count()
    # A28-5. Check real slide text, not the editing prompt from the layout.
    from a28 import LayoutPrompt
    prompt = LayoutPrompt()
    for serial, method, custom in [(8, 'openDisplay', False), (9, 'openDisplay', True),
                                   (10, 'openCompatible', True)]:
        payload = q.package(prompt.fixture(custom))
        assert page.evaluate('([d,id,m])=>reader[m](new Uint8Array(d),id,1)',
                             [list(payload), serial, method]) == 'ok'
        page.evaluate('document.fonts.ready')
        assert 'PRIVATE_PROMPT' not in page.locator('#page').inner_html()
        text = svg.text_content()
        assert '月次報告' in text and '営業チーム' in text
        if not custom:
            baseline = svg.screenshot()
        else:
            assert svg.screenshot(path=out/'prompt.png') == baseline
    # A28-6. The same unselected or hidden layout text must leave no visible ink.
    from a28 import LayoutStatic
    shared = LayoutStatic.fixture()
    hidden = q.edit(shared, q.L, 'id="901"', 'id="901" hidden="1"')
    unused = LayoutStatic.fixture(LayoutStatic.other)
    for serial, method, deck, pos, visible in [
        (11, 'openDisplay', shared, 1, True),
        (12, 'openCompatible', shared, 2, True),
        (13, 'openDisplay', hidden, 1, False),
        (14, 'openCompatible', unused, 1, False),
    ]:
        payload = q.package(deck)
        assert page.evaluate('([d,id,m,p])=>reader[m](new Uint8Array(d),id,p)',
                             [list(payload), serial, method, pos]) == 'ok'
        page.evaluate('document.fonts.ready')
        assert svg.get_attribute('viewBox') == '0 0 1280 720'
        text = svg.text_content()
        assert ('月次報告' if pos == 1 else '今後の計画') in text
        assert text.count(LayoutStatic.label) == int(visible)
        if visible:
            assert text.startswith(LayoutStatic.label)
        else:
            assert LayoutStatic.label not in page.locator('#page').inner_html()
        raw_pixels = svg.screenshot(path=out/'static.png') if serial == 11 else svg.screenshot()
        viewport = Image.open(BytesIO(raw_pixels)).convert('RGB')
        assert viewport.size == (1280,720)
        ink = viewport.crop((58,672,633,701))
        assert (ink.getextrema()[0][0] < 200) == visible
    # A single unbreakable run must not be compressed or silently clipped.
    wide = q.edit(shared, q.L, LayoutStatic.label, 'W'*160)
    assert page.evaluate('d=>reader.openDisplay(new Uint8Array(d),15,1)',
                         list(q.package(wide))) != 'ok'
    assert not svg.count() and 'W'*160 not in page.locator('#page').inner_html()
    # A28-7. Use the first slide's real geometry, with synthetic text.
    from a28 import single_title, SLIDE
    title = single_title()
    for serial, method in [(16, 'openDisplay'), (17, 'openCompatible')]:
        assert page.evaluate('([d,id,m])=>reader[m](new Uint8Array(d),id,1)',
                             [list(q.package(title)),serial,method]) == 'ok'
        page.evaluate('document.fonts.ready')
        assert svg.get_attribute('viewBox') == '0 0 1280 720'
        assert svg.text_content() == '月次報告営業チーム'
        if serial == 16:
            cover = svg.screenshot(path=out/'title.png')
            viewport = Image.open(BytesIO(cover)).convert('RGB')
            assert viewport.size == (1280,720)
            assert viewport.getpixel((40,40)) == (30,39,97)
            for box, color in [((76,220,1201,356),(255,255,255)),
                               ((76,364,1201,442),(129,164,205)),
                               ((1056,57,1201,202),(231,111,81))]:
                assert color in set(viewport.crop(box).getdata())
        else:
            assert svg.screenshot() == cover
    masked = q.edit(title, SLIDE, 'id="2"', 'id="2" hidden="1"')
    assert page.evaluate('d=>reader.openDisplay(new Uint8Array(d),18,1)',
                         list(q.package(masked))) == 'ok'
    assert svg.text_content() == '営業チーム'
    assert '月次報告' not in page.locator('#page').inner_html()
    from a28 import GUIDE, round_rects
    for serial, (portrait, stroke, adjusted) in enumerate([
            (False, True, True), (False, False, True), (True, True, True),
            (True, False, True), (False, True, False)], start=19):
        cards = round_rects(portrait, stroke)
        if not adjusted:
            cards[SLIDE] = cards[SLIDE].replace(GUIDE, b'')
        assert page.evaluate('([d,id])=>reader.openDisplay(new Uint8Array(d),id,1)',
                             [list(q.package(cards)),serial]) == 'ok'
        paths = svg.locator('[data-preset="roundRect"] path[data-part="body"]')
        assert paths.count() == 3
        radius = 2926080/9525 * (4688 if adjusted else 16667)/100000
        for path in paths.all():
            assert path.get_attribute('fill') == '#EEECE1'
            assert path.get_attribute('stroke') == ('#EEECE1' if stroke else 'none')
            arcs = path.get_attribute('d').split('A')[1:]
            assert len(arcs) == 4
            for arc in arcs:
                rx, ry, angle, large, sweep, _ = arc.split(maxsplit=5)
                assert math.isclose(float(rx), radius) and math.isclose(float(ry), radius)
                assert (angle, large, sweep) == ('0', '0', '1')
        if serial == 19:
            viewport = Image.open(BytesIO(svg.screenshot(path=out/'cards.png'))).convert('RGB')
            assert viewport.size == (1280, 720)
            for x in (77, 470, 864):
                assert viewport.getpixel((x+1,174)) != (238,236,225)
                assert viewport.getpixel((x+8,181)) == (238,236,225)
    page.evaluate("""async () => {
        const {validateSection} = await import('./view.js');
        const shape = {rect:[10,10,64,48], fill:"AABBCC", ink:"000000", text:"",
            px:1, bold:false, italic:false, align:0, border:false, line:0, image:null,
            row:0, col:0, rowSpan:0, span:0, turn:0, insets:[0,0,0,0], anchor:0, shadow:null};
        const check = preset => validateSection(JSON.stringify({position:1,kind:"pptx",
            size:[96,96],items:[{...shape,preset}]}),1);
        const base = ["roundRect",10,10,64,48,1,false,false];
        const bare = [...base,null,null,null,null,0];
        const outlined = [...base,1,"EEECE1",false,false,50000];
        check(bare);
        check(outlined);
        for (const invalid of [[...base,4688], [...bare,1], ...[-1,50001,0.5,"1",null].map(
                value => [...outlined.slice(0,12),value]), ["ellipse",...bare.slice(1)],
                [...base,null,"EEECE1",null,null,4688], [...base,0,null,null,null,4688],
                [...base,1,"EEECE1",false,true,4688]]) {
            try { check(invalid); } catch { continue; }
            throw Error("invalid adjusted preset accepted");
        }
    }""")
    # A28-9. Compare the visible result with an isolated, single-pPr control.
    from a289 import duplicate, replace_second, RULE
    pair = duplicate()
    original_pair = q.package(pair)
    clean_pair = q.package(replace_second(pair, b''))
    def load_pair(raw, serial, compatible=False):
        method = 'openCompatible' if compatible else 'openDisplay'
        return page.evaluate('([raw,id,method])=>reader[method](new Uint8Array(raw),id,1)',
                             [list(raw),serial,method])
    assert load_pair(original_pair,24) != 'ok' and not svg.count() and not notice.count()
    assert load_pair(clean_pair,25) == 'ok' and not notice.count()
    assert ''.join(svg.locator('text').all_text_contents()) == 'AB'
    page.locator('#page').evaluate("p=>p.style.paddingTop='32px'")
    clean_pixels = svg.screenshot()
    page.locator('#page').evaluate("p=>p.style.removeProperty('padding-top')")
    assert load_pair(original_pair,26,True) == 'ok'
    assert page.evaluate('reader.snapshot().compatibility') == dict(
        rules=[RULE],sourceSha256=digest(original_pair))
    assert notice.is_visible() and '重複した同一の段落設定' in notice.inner_text()
    assert svg.screenshot() == clean_pixels
    page.screenshot(path=out/'paragraph-notice.png')
    from a2810_browser import check as check_mixed_runs
    check_mixed_runs(page, svg, notice, load_pair, out)
    from a2811_browser import check as check_number
    check_number(page, svg, notice, load_pair, out)
    from a2812_browser import check as check_12
    check_12(page, svg, notice, load_pair, out)
    from a2813_browser import check as check_13
    check_13(page, svg, notice, load_pair, out)
    from a2814_browser import check as check_14
    check_14(page, svg, notice, load_pair, out)
    from a2815_browser import check as check_15
    check_15(page, svg, notice, load_pair, out)
    from a2816_browser import check as check_16
    check_16(page, svg, notice, load_pair, out)
    assert not errors
    report = dict(browser=browser.version, wasm=digest(WASM.read_bytes()), font=font_identity(),
                  viewport=[1280,800], dpr=1, mixed=digest(mixed), input=digest(raw), png=digest(png))
    (out/'report.json').write_text(json.dumps(report))
    print('A28-3 plots', out.relative_to(ROOT))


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
            inspect(browser,server)
            browser.close()
        finally:
            server.shutdown()
