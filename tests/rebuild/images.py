"""A3: synthetic Word header pictures, through the built Reader and actual screen pixels."""
from base64 import b64encode
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
import os
from struct import pack
from threading import Thread
from zipfile import ZipFile
import zlib

from PIL import Image
from playwright.sync_api import sync_playwright

from candidate_browser import CandidateHandler, ROOT, ensure, vertical
from rich_screen import AUDIT, READ, controls, digest, distinct

SHOTS = ROOT / 'target/a3/screen'
COLORS = [(16, 72, 104), (20, 156, 124), (244, 180, 40),
          (64, 158, 216), (180, 84, 144), (204, 64, 36)]


def adam7(image):
    """Pillow writes non-interlaced PNG. Emit seven filter-0 passes (ISO/IEC 15948 §8)."""
    def chunk(body):
        return pack('>I', len(body)-4) + body + pack('>I', zlib.crc32(body))

    w, h = image.size
    rows = bytearray()
    for x0, y0, dx, dy in [(0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
                            (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)]:
        for y in range(y0, h, dy):
            rows.append(0)
            for x in range(x0, w, dx):
                rows.extend(image.getpixel((x, y)))
    header = pack('>II5B', w, h, 8, 2, 0, 0, 1)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR' + header)
            + chunk(b'IDAT' + zlib.compress(rows)) + chunk(b'IEND'))


def pictures():
    # Each 32 x 16 tile has its own JPEG blocks. Keep one RGB8 control.
    for i, name in enumerate(('rgb', 'baseline', 'progressive', 'palette', 'gray', 'alpha', 'adam7')):
        image = Image.new('P', (96, 32))
        image.putpalette(bytes(c for color in COLORS for c in color))
        image.putdata([(x//32 + 3*(y//16) + i) % 6 for y in range(32) for x in range(96)])
        stream = BytesIO()
        ext = 'png'
        if name in ('baseline', 'progressive'):
            ext = 'jpeg' if name == 'baseline' else 'jpg'
            image.convert('RGB').save(stream, 'JPEG', quality=95, subsampling=0,
                                      progressive=name == 'progressive')
        elif name == 'adam7':
            stream.write(adam7(image.convert('RGB')))
        else:
            mode = dict(gray='L', alpha='RGBA', palette='P').get(name, 'RGB')
            image = image.convert(mode)
            if name == 'alpha':
                image.putalpha(128)
                image.paste((0, 0, 0, 0), (0, 16, 32, 32))
            image.save(stream, 'PNG')
        raw = stream.getvalue()
        with Image.open(BytesIO(raw)) as decoded:
            if ext != 'png':
                ensure(bool(decoded.info.get('progressive')) == (ext == 'jpg'), name)
            else:
                ensure(bool(decoded.info.get('interlace')) == (name == 'adam7'), name)
            expected = Image.new('RGB', decoded.size, 'white')
            expected.paste(decoded, mask=decoded.convert('RGBA').getchannel('A'))
            yield name, ext, raw, expected


def document(base, ext, raw):
    # Only change the header image part, its relationship and type registration.
    stream = BytesIO()
    with ZipFile(BytesIO(base)) as src, ZipFile(stream, 'w') as out:
        for entry in src.infolist():
            body = src.read(entry)
            if entry.filename == 'word/media/image1.png':
                entry.filename = 'word/media/image1.' + ext
                body = raw
            elif entry.filename == 'word/_rels/header1.xml.rels':
                body = body.replace(b'image1.png', b'image1.' + ext.encode())
            elif entry.filename == '[Content_Types].xml' and ext == 'jpg':
                body = body.replace(b'</Types>', b'<Default Extension="jpg" ContentType="image/jpeg"/></Types>')
            out.writestr(entry, body)
    return stream.getvalue()


def rejections():
    for mode, ext, reason in [('CMYK', 'jpeg', 'unsupported-cmyk-jpeg'),
                              ('I;16', 'png', 'unsupported-png16')]:
        stream = BytesIO()
        Image.new(mode, (32, 32)).save(stream, ext)
        yield mode, ext, stream.getvalue(), reason
    for name, ext, raw, _ in pictures():
        if ext == 'png':
            continue
        # T.81 Annex B: alter only the width in SOF0/SOF2, or truncate
        # the file while retaining the final EOI marker (inside baseline
        # entropy data or a late progressive DHT segment).
        start = raw.index(b'\xff\xc0' if ext == 'jpeg' else b'\xff\xc2') + 7
        ensure(raw[start:start+2] == pack('>H', 96), name)
        for width in (48, 192):
            forged = raw[:start] + pack('>H', width) + raw[start+2:]
            yield f'{name}-width-{width}', ext, forged, 'invalid'
        yield name + '-truncated', ext, raw[:-30] + raw[-2:], 'invalid'
        if name == 'progressive':
            sos = raw.index(b'\xff\xda') + 2
            start = sos + int.from_bytes(raw[sos:sos+2], 'big')
            yield 'progressive-first-scan', ext, raw[:start+8] + raw[-2:], 'invalid'


def exercise(browser, server):
    origin = f'http://127.0.0.1:{server.server_port}'
    allowed = {origin + path for path in ('/', '/worker.js', '/view.js', '/wasm.wasm')}
    page = browser.new_page(viewport=dict(width=800, height=220), device_scale_factor=1, service_workers='block')
    errors = []

    def route(r):
        if r.request.url not in allowed or r.request.method != 'GET':
            errors.append('unexpected request')
            return r.abort()
        r.continue_()

    page.context.route('**/*', route)
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(origin + '/#reader')
    page.evaluate(AUDIT)
    base = distinct(controls()[0]['quarter/sample.docx'][0])
    for i, (name, ext, raw, expected) in enumerate(pictures(), 1):
        data = document(base, ext, raw)
        reply = page.evaluate(READ, [b64encode(data).decode(), i, 1])
        state = reply['state']
        if reply['result'] != 'ok' or state['load'] != 'strict':
            errors.append((name, reply['result'], state['load']))
            continue
        ensure(state['documentId'] == i and reply['cleared'] and not reply['unchanged'], name)
        images = page.get_by_role('img', name='画像')
        ensure(images.count() == 2, (name, 'expected header and footer'))
        box = images.first.bounding_box()
        ensure(box and box['y'] < 100 and box['width'] > 100 and box['height'] > 30, (name, box))
        png = page.screenshot()
        (SHOTS / (name + '.png')).write_bytes(png)
        screen = Image.open(BytesIO(png)).convert('RGB')
        for y in (8, 24):
            for x in (16, 48, 80):
                pos = int(box['x'] + box['width'] * x/96), int(box['y'] + box['height'] * y/32)
                want, got = expected.getpixel((x, y)), screen.getpixel(pos)
                if any(abs(a-b) > (3 if ext != 'png' else 1) for a, b in zip(want, got)):
                    errors.append((name, pos, want, got))
    # Check the complete diagnostic path and that a previous picture is cleared.
    for i, (label, ext, raw, reason) in enumerate(rejections(), 8):
        data = document(base, ext, raw)
        reply = page.evaluate(READ, [b64encode(data).decode(), i, 1])
        if (reply['result'] != 'structure:' + reason or reply['state']['load'] != 'rejected'
                or page.locator('#page > *').count()):
            errors.append((label, reply['result'], reply['state']['load']))
    ensure(not errors, errors)


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    wasm = digest((vertical.SITE/'wasm.wasm').read_bytes())
    handler = partial(CandidateHandler, directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as api:
        server.served = []
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with api.chromium.launch(executable_path=os.environ.get('CHROME_BIN')) as browser:
                exercise(browser, server)
                ensure(server.served == [wasm]*16, 'unexpected WASM responses')
                print('A3 synthetic Word: RGB8 control + 6 formats, 42 pixel checks, 2 diagnostics, 7 corruptions, Chromium', browser.version, wasm)
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
