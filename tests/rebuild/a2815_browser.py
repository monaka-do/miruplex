"""CT-358. Rounded card with an opaque solid stroke and exterior shadow."""
from io import BytesIO
from PIL import Image
from a2815 import outlined, q


def check(page, svg, notice, load, out):
    assert load(q.package(outlined(shadow=True)), 70) == 'ok' and not notice.count()
    page.evaluate('document.fonts.ready')
    assert svg.locator('text').all_text_contents() == ['guard']
    assert not svg.locator('[textLength]').count()
    pixels = svg.screenshot()
    image = Image.open(BytesIO(pixels)).convert('RGB')
    assert image.size == (960, 720)
    assert min(image.getpixel((101, 51))) > 180
    assert max(image.getpixel((120, 60))) < 10
    assert sum(min(rgb) > 235 for rgb in image.crop((240, 130, 360, 185)).getdata()) > 30
    (out/'rounded.png').write_bytes(pixels)
    for i, doc in enumerate([outlined('001122'), outlined(dash='dash'), outlined(width=20*9525)]):
        assert load(q.package(doc), 71+i, True) != 'ok'
        assert not svg.count() and not notice.count()
