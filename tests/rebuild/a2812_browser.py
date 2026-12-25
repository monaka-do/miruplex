"""CT-355. Explicit cells, shared grid lines, no shrinking or clipped text."""
from io import BytesIO
from PIL import Image
from a2812 import table, q, SLIDE


def check(page, svg, notice, load, out):
    assert load(q.package(table()),40) == 'ok' and not notice.count()
    page.evaluate('document.fonts.ready')
    assert svg.locator('text').all_text_contents() == list(map(str,range(1,21)))
    assert not svg.locator('[textLength]').count()
    assert svg.locator('rect[stroke="#C9CFDD"]').count()==20
    rects = svg.locator('text').evaluate_all("""nodes => nodes.map(node=>{
        const p=node.getBoundingClientRect(), s=node.closest('#page > svg').getBoundingClientRect();
        return [p.x-s.x, p.y-s.y, p.right-s.x, p.bottom-s.y];
    })""")
    for i,(left, top, right, bottom) in enumerate(rects):
        row, col = divmod(i,4)
        x, end = [76.8,393.6,662.4,931.2,1200][col:col+2]
        y = 163.2 + 57.6*row
        assert x < left < right < end and y < top < bottom < y+57.6
        if not row:
            assert abs(left+right-x-end)<2
        if row and col==1:
            assert abs(right-end+9.6)<1
    pixels = svg.screenshot()
    image=Image.open(BytesIO(pixels)).convert('RGB')
    assert image.getpixel((90,180))==(30,39,97)
    assert image.getpixel((90,400))==(238,242,250)
    assert min(image.getpixel((x,250))[0] for x in (393,394))<245
    (out/'grid.png').write_bytes(pixels)
    doc=q.edit(table(),SLIDE,'<a:t>1</a:t>','<a:t>'+'W'*60+'</a:t>')
    assert load(q.package(doc),41,True)!='ok'
    assert not svg.count() and not notice.count()
