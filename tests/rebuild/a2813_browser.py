"""CT-356. Check both the concave notch and the tip in the actual Reader."""
from io import BytesIO
from PIL import Image
from a2813 import ADJUST, SLIDE, chevrons, label, q


def check(page, svg, notice, load, out):
    assert load(q.package(chevrons(3)), 50) == 'ok' and not notice.count()
    paths = svg.locator('[data-preset="chevron"] path')
    assert paths.count() == 3
    pixels = svg.screenshot()
    (out/'chevrons.png').write_bytes(pixels)
    image = Image.open(BytesIO(pixels)).convert('RGB')
    assert image.size == (1280, 720)
    # The midline runs from x+57.6 to x+374.4. Halfway up, both ends shift left 28.8.
    for i, (x, color) in enumerate([(76.8, '4F81BD'), (470.4, 'C0504D'), (864, '9BBB59')]):
        assert paths.nth(i).get_attribute('fill') == '#'+color
        for y, start, end in [(221, 28.8, 345.6), (249, 57.6, 374.4), (278, 28.8, 345.6)]:
            for d, filled in [(start-4, False), (start+4, True), (end-4, True), (end+4, False)]:
                rgb = tuple(bytes.fromhex(color)) if filled else (255, 255, 255)
                assert image.getpixel((round(x+d), y)) == rgb, (i, d, y)
    # A tall chevron uses half its width rather than half its height.
    doc = q.edit(chevrons(), SLIDE, 'cx="3566160"', 'cx="762000"')
    assert load(q.package(doc), 51) == 'ok' and not notice.count()
    assert paths.evaluate("""p=> !p.isPointInFill(new DOMPoint(37,57.6)) &&
        p.isPointInFill(new DOMPoint(43,57.6)) && p.isPointInFill(new DOMPoint(77,57.6))""")
    doc = q.edit(chevrons(), SLIDE, '<a:avLst/>', ADJUST)
    assert load(q.package(doc), 52, True) != 'ok'
    assert not svg.count() and not notice.count()
    assert load(q.package(label(151)), 53) == 'ok'
    assert svg.locator('text').all_text_contents() == ['guard']
    assert load(q.package(label(150)), 54, True) != 'ok'
    assert not svg.count() and not notice.count()
