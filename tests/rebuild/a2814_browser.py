"""CT-357. Bullet markers, paragraph offsets and visible text in the Reader."""
from io import BytesIO
from PIL import Image
from a23 import digest
from a2814 import bullets, n, RULE


def check(page, svg, notice, load, out):
    for serial, spacing in enumerate((0, 800), 60):
        doc = bullets((0, 0, 0, 1), space=str(spacing).encode())
        assert load(n.q.package(doc), serial) == 'ok' and not notice.count()
        page.evaluate('document.fonts.ready')
        assert not svg.locator('[textLength]').count()
        lines = svg.locator('text').evaluate_all("""nodes => nodes.map(n => {
            const v = n.getStartPositionOfChar(0);
            const a = new DOMPoint(v.x,v.y).matrixTransform(n.getScreenCTM());
            const origin = n.closest('#page > svg').getBoundingClientRect();
            return [n.textContent, a.x-origin.x, a.y-origin.y, parseFloat(getComputedStyle(n).fontSize)]
        })""")
        pixels = svg.screenshot()
        image = Image.open(BytesIO(pixels)).convert('RGB')
        assert image.size == (1280, 720) and len(lines) == 8
        pitch = 30 + spacing/75
        for i, (value, x, y, size) in enumerate(lines):
            row, column = divmod(i, 2)
            expected_x = ((86.4, 122.4) if row < 3 else (86.4+80/3, 86.4+160/3))[column]
            top = 480 - (30+3*pitch)/2 + row*pitch
            assert value == ('•', 'Sample')[column] and abs(x-expected_x) < .25 and size == 24
            assert top < y < top+30 and abs(y-lines[0][2]-row*pitch) < .1, lines
            box = image.crop((int(x), int(top), int(x)+(23, 90)[column], int(top)+30))
            assert sum(min(rgb) < 160 for rgb in box.getdata()) > (6, 100)[column]
        if spacing:
            (out/'paragraph-spacing.png').write_bytes(pixels)
    assert load(n.q.package(bullets(space=b'-1')), 62, True) != 'ok'
    assert not svg.count() and not notice.count()
    raw = n.q.package(bullets((0, 0, 0, 1), b'100000'))
    assert load(raw, 63) != 'ok' and not svg.count() and not notice.count()
    assert load(raw, 64, True) == 'ok' and notice.is_visible()
    assert '100%' in notice.inner_text()
    assert page.evaluate('reader.snapshot().compatibility') == dict(
        rules=[RULE], sourceSha256=digest(raw))
    page.evaluate('document.fonts.ready')
    assert svg.locator('text').all_text_contents() == ['•', 'Sample'] * 4
    assert svg.screenshot() == pixels
    assert load(n.q.package(bullets(size=b'100001')), 65, True) != 'ok'
    assert not svg.count() and not notice.count()
