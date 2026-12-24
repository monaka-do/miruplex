"""CT-353. Actual Reader, generated number, no stale field text."""
from io import BytesIO
from PIL import Image
from a2811 import numbered, n, q


def check(page, svg, notice, load, out):
    for serial, first in enumerate((None, 0, 42), 32):
        doc = numbered(first=first)
        assert load(q.package(doc), serial) == 'ok' and not notice.count()
        page.evaluate('document.fonts.ready')
        assert 'STALE_CACHE' not in page.locator('#page').inner_html()
        value = str(1 if first is None else first)
        texts = svg.locator('text')
        assert texts.all_text_contents() == [value]
        # ISO 29500-1 §21.1.2.1.1. 0.1 inch default right inset at 96dpi.
        right, top, bottom, size, weight, color = texts.evaluate("""node => {
            const style = getComputedStyle(node), box = node.getBBox();
            const point = (x, y) => new DOMPoint(x,y).matrixTransform(node.getScreenCTM());
            const origin = node.closest('#page > svg').getBoundingClientRect();
            const a = point(box.x, box.y), b = point(box.x + box.width, box.y + box.height);
            return [b.x-origin.x, a.y-origin.y, b.y-origin.y, parseFloat(style.fontSize),
                    style.fontWeight, style.fill];
        }""")
        assert abs(right-1219.2) < .25 and 672 <= top < bottom <= 700.8, (right,top,bottom)
        assert abs(size-1000/75)<.001 and weight == '400' and color == 'rgb(18, 52, 86)'
        pixels = svg.screenshot()
        image = Image.open(BytesIO(pixels)).convert('RGB')
        assert image.size == (1280,720)
        ink = [(x,y) for y in range(672,701) for x in range(1171,1229)
               if image.getpixel((x,y))[0] < 160]
        assert len(ink)>6 and 1216 <= max(x for x,_ in ink) <= 1220
        if first == 42:
            (out/'slide-number.png').write_bytes(pixels)
    doc = q.edit(numbered(), n.slide(1), 'type="slidenum"', 'type="unknown"')
    assert load(q.package(doc),35,True) != 'ok'
    assert not svg.count() and not notice.count()
