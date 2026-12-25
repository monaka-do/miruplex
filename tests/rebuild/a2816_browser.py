"""CT-359. Unchanged deck, ink visibility and page-local marker validation."""
from xml.etree import ElementTree as ET
from io import BytesIO

from PIL import Image

from a23 import digest
from a28 import inputs, pinned, BAR, DONUT
from a2816 import labels, mixed, LABEL, RULE, q, n


def wire_check(page):
    data = n.read(labels(), ['--compatible'])['pages'][0]
    items = data['items']
    for item in items:
        del item['origin'], item['sources']
        p = item['preset']
        item['preset'] = [p['kind'], *p['frame'], p['opacity'], *p['flip']]
    assert page.evaluate("""async items=>{
        const {validateSection} = await import('./view.js');
        const section={position:1, kind:'pptx',size:[1280,720],items,background:['FFFFFF'],
            compatibility:['P-CHEVRON-INSET-01/1.0'],chevronLabels:[1,3,5]};
        const check = s=>validateSection(JSON.stringify(s),1,[],false,false,true);
        check(section);
        for(const edit of [
            s=>delete s.chevronLabels, s=>delete s.items[5].chevronInset,
            s=>s.chevronLabels.reverse(), s=>s.chevronLabels.push(5),
            s=>delete s.background, s=>delete s.compatibility,
            s=>s.items[3].chevronInset=false, s=>s.items[1].insets[2]++,
            s=>s.items[4].fill='FFFFFF', s=>s.items[5].text='hidden',
            s=>s.items[4].preset[5]=0.5
        ]) {
            const s=structuredClone(section);
            edit(s);
            try {check(s)} catch {continue}
            return false;
        }
        return true;
    }""", items)


def geometry(svg, slide, i):
    boxes = svg.locator('[data-order]').evaluate_all("""els=>els.map(e=>{
        // Shadows expand the outer viewport. Measure the path in slide space.
        if (['roundRect','chevron'].includes(e.dataset.preset)) {
            const origin=e.ownerSVGElement.getBoundingClientRect(), b=e.querySelector('path').getBoundingClientRect();
            return [b.left-origin.left,b.top-origin.top,b.width,b.height];
        }
        return ['x','y','width','height'].map(a=>Number(e.getAttribute(a)));
    })""")
    # The four interior slides start with the inherited footer.
    cursor = int(2 <= i <= 5)
    for shape in slide.find('.//{*}spTree'):
        if shape.tag.split('}')[-1] not in ('sp', 'pic', 'graphicFrame'):
            continue
        transform = shape.find('.//{*}xfrm')
        off, ext = transform.find('{*}off'), transform.find('{*}ext')
        x, y, w, h = [int(v)/9525 for v in (off.get('x'), off.get('y'), ext.get('cx'), ext.get('cy'))]
        table = shape.find('.//{*}tbl')
        if table is not None:
            widths = [int(col.get('w'))/9525 for col in table.find('{*}tblGrid')]
            for row in table.findall('{*}tr'):
                left, height = x, int(row.get('h'))/9525
                for width in widths:
                    assert all(abs(u-v)<.01 for u,v in zip(boxes[cursor], [left,y,width,height], strict=True))
                    cursor += 1
                    left += width
                y += height
        elif shape.find('.//{*}buSzPct') is not None:
            for a,b,c,d in boxes[cursor:cursor+8]:
                assert x <= a and a+c <= x+w and y <= b and b+d <= y+h
            cursor += 8
        else:
            a,b,c,d = boxes[cursor]
            assert abs(a-x)<.01 and abs(w-c)<.01 and abs((2*b+d)-(2*y+h))<.01, (i,cursor,boxes[cursor],(x,y,w,h))
            assert d <= h+.01
            cursor += 1
    assert cursor == len(boxes)


def originals(page, svg, notice, out):
    # No document names, text or image payloads in diagnostics.
    raw = next(v for h,v in pinned(inputs()).items() if h.startswith('6875b104'))
    parts = q.parts(raw)
    rules = ['P-MASTER-OVERRIDE-01/1.0','P-NOTES-ORDER-01/1.0','P-BAR-AXIS-01/1.0',
             'P-DUP-PPR-01/1.0','P-BULLET-SIZE-01/1.0', RULE]
    page.evaluate('a=>{window.deck16=new Uint8Array(a)}', list(raw))
    for i, (count, texts) in enumerate([(3,2),(13,10),(6,32),(24,24),(17,14),(2,2)],1):
        status = page.evaluate('i=>reader.openCompatible(deck16.slice(),100+i,i)', i)
        assert status == 'ok', (i, status)
        page.evaluate('document.fonts.ready')
        assert notice.is_visible() and '山形' in notice.inner_text()
        assert page.evaluate('reader.snapshot().compatibility') == dict(rules=rules,sourceSha256=digest(raw))
        assert svg.get_attribute('viewBox') == '0 0 1280 720'
        assert not svg.locator('[textLength]').count()
        assert svg.locator('[data-order]').count() == count, i
        actual = svg.locator('text').all_text_contents()
        assert len(actual) == texts, i
        slide = ET.fromstring(parts[n.slide(i)])
        geometry(svg, slide, i)
        # Check the literal runs independently of the projected model. Slide
        # fields use the ordinal, not their cached string.
        expected = [t.text for r in slide.findall('.//{*}r') for t in r.findall('{*}t') if t.text]
        if slide.find('.//{*}fld') is not None:
            expected.append(str(i))
        content = ''.join(actual)
        for value in expected:
            assert value in content, (i, 'missing run')
            content = content.replace(value, '', 1)
        if i == 3:
            assert svg.locator('g[data-chart=bar]').count() == 2
            assert svg.locator('g[data-chart=doughnut]').count() == 1
            for part in (BAR, DONUT):
                root = ET.fromstring(parts[part])
                for node in root.findall('.//{*}title//{*}t') + root.findall('.//{*}ser/{*}cat//{*}pt/{*}v'):
                    assert node.text in actual
        if i == 5:
            assert svg.locator('[data-preset=chevron]').count() == 3
        pixels = svg.screenshot()
        image = Image.open(BytesIO(pixels)).convert('RGB')
        assert image.size == (1280,720)
        if i == 1:
            assert image.getpixel((1121,74)) == (231,111,81)
        if i == 4:
            assert image.getpixel((90,180)) == (30,39,97)
        (out/f'deck-{i}.png').write_bytes(pixels)
    page.evaluate('delete window.deck16')


def check(page, svg, notice, load, out):
    wire_check(page)
    raw = q.package(labels())
    assert load(raw, 80) != 'ok' and not svg.count() and not notice.count()
    assert load(raw, 81, True) == 'ok' and '山形' in notice.inner_text()
    assert svg.locator('text').all_text_contents() == [str(i)+LABEL for i in range(1,4)]
    assert not svg.locator('[textLength]').count()
    assert page.evaluate('reader.snapshot().compatibility') == dict(rules=[RULE],sourceSha256=digest(raw))
    assert load(q.package(mixed()), 82, True) == 'ok'
    # A failed probe on a later label must never attach earlier labels to the page.
    page.evaluate("""()=>{
        const c=CanvasRenderingContext2D.prototype;
        window.savedInk=c.getImageData;
        window.inkCalls=0;
        c.getImageData=function(...args) {
            const data=savedInk.apply(this,args);
            if (++window.inkCalls === 6) data.data.fill(0);
            return data;
        };
    }""")
    try:
        assert load(raw, 83, True) != 'ok'
        assert page.evaluate('inkCalls') >= 6
        assert not svg.count() and not notice.count()
        assert LABEL not in page.locator('#page').inner_text()
        assert not page.evaluate('reader.snapshot().compatibility')
    finally:
        page.evaluate('() => { CanvasRenderingContext2D.prototype.getImageData=savedInk; }')
    originals(page, svg, notice, out)
