"""A28-19: fixed synthetic parts only. No user-document or product entry point."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import posixpath
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import sync_playwright

import a28_raster_probe as host
from a28_raster_probe import check

HERE = Path(__file__)
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
CROP = dict(l='14706', t='8824', r='-14706', b='-8824')
ZERO = dict.fromkeys(CROP, '0')
MODES = ['crop', 'rect', 'rotated', 'ellipse']


def verify_xml(z, png):
    host.placements(z, png)
    for slide in ([1, 4] if png else [2]):
        xml = ET.fromstring(z.read(f'ppt/slides/slide{slide}.xml'))
        rels = ET.fromstring(z.read(f'ppt/slides/_rels/slide{slide}.xml.rels'))
        boxes = xml.findall('.//{*}bgPr' if png else './/{*}pic')
        check(len(boxes) == (1 if png else 4))
        for i, box in enumerate(boxes):
            fill = box.find('{*}blipFill')
            blip = fill.find('{*}blip')
            rid = blip.attrib['{' + REL + '}embed']
            rel, = [r for r in rels if r.get('Id') == rid]
            check(rel.get('Type') == REL+'/image' and rel.get('TargetMode','Internal') == 'Internal')
            path = posixpath.normpath(posixpath.join('ppt/slides', rel.attrib['Target'])).lstrip('/')
            check(z.namelist().index(path)+1 == ({1:33, 4:34}[slide] if png else 30))
            check(fill.find('{*}stretch') is not None and fill.find('{*}tile') is None)
            check(all(not r.attrib for r in fill.findall('{*}stretch/{*}fillRect')))
            crop = fill.find('{*}srcRect').attrib
            if png:
                check(not crop and len(blip) == 1 and not blip.find('{*}lum').attrib)
            else:
                check(not len(blip) and crop == (CROP if i == 0 else ZERO))
                check(box.find('.//{*}prstGeom').get('prst') == ('ellipse' if i == 3 else 'rect'))
                check(box.find('.//{*}xfrm').get('rot','0') == ('480000' if i == 2 else '0'))


def encode(image):
    stream = BytesIO()
    image.save(stream, format='PNG')
    return stream.getvalue()


def validate(data, mode, size):
    # Reconstruct from raw bytes so unknown or ancillary chunks cannot survive.
    check(len(data) <= 524288)
    with Image.open(BytesIO(data)) as im:
        check(im.format == 'PNG' and im.mode == 'RGBA' and im.size == size)
        pixels = im.tobytes()
    check(encode(Image.frombytes('RGBA', size, pixels)) == data)
    w,h = size
    hidden = 0
    for i, alpha in enumerate(pixels[3::4]):
        # Integer geometry oracle independent of the child's floating point sampler.
        x, y = 2*(i%w)+1, 2*(i//w)+1
        if mode == 'crop':
            visible = x*100000 < 2*w*85294 and y*100000 < 2*h*91176
        elif mode == 'ellipse':
            visible = (x-w)**2 + (y-h)**2 <= w*w
        else:
            visible = True
        check(alpha == (255 if visible else 0))
        if not visible:
            check(pixels[4*i:4*i+3] == bytes(3))
            hidden += 1
    return pixels, hidden


def measure(binary, mode, source):
    size = (960,540) if mode == 'background' else (327,327)
    p = subprocess.run(['prlimit','--as=67108864','--cpu=10','--core=0','--',binary,mode],
                       capture_output=True, timeout=15)
    check(p.returncode == 0 and len(p.stdout) == size[0]*size[1]*4)
    im = Image.frombytes('RGBA', size, p.stdout)
    data = encode(im)
    pixels, hidden = validate(data, mode, size)
    check(pixels == p.stdout)
    metrics = dict(transparent=hidden, encoded=len(data), sha256=sha256(pixels).hexdigest())
    if hidden:
        samples, changed = map(int, p.stderr.split())
        check(samples > 0 and changed > 0)
        metrics.update(mutatedSamples=samples, lateMaskDifferences=changed)
        # A transparent pixel with a nonzero red channel must fail before Canvas.
        im.putpixel((326,326), (1,0,0,0))
        try:
            validate(encode(im), mode, size)
        except ValueError:
            metrics['hiddenColorRejected'] = True
        else:
            raise AssertionError('hidden RGB passed')
    if mode == 'background':
        check(sha256(im.convert('RGB').tobytes()).hexdigest() == host.reference_png(source))
    return metrics, [b64encode(data).decode('ascii'), *size, metrics['sha256']]


def browser_check(payload):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME_BIN','/usr/bin/chromium'))
        try:
            context = browser.new_context(offline=True, service_workers='block')
            requests = []
            def intercept(route):
                requests.append(route.request.url == 'https://a2819.invalid/')
                if requests == [True]:
                    route.fulfill(content_type='text/html', body='<!doctype html><body></body>')
                else:
                    route.abort()
            context.route('**/*', intercept)
            page = context.new_page()
            page.goto('https://a2819.invalid/')
            result = page.evaluate(HERE.with_suffix('.js').read_text(), payload)
            check(requests == [True] and result == len(payload))
            return browser.version
        finally:
            browser.close()


def main():
    docs = host.pinned(host.inputs())
    deps = host.build_deps()
    results = {}
    with TemporaryDirectory(dir=host.ROOT/'target') as folder:
        part, binary = Path(folder)/'part', Path(folder)/'trial'
        for prefix, (index, length, pin) in host.PINS.items():
            png = index == 33
            raw, = [v for k,v in docs.items() if k.startswith(prefix)]
            with ZipFile(BytesIO(raw)) as z:
                verify_xml(z, png)
                entries = z.infolist()[index-1:index+1]
                check(len(entries)==2 and all(e.file_size == length for e in entries))
                source = z.read(entries[1])
                check(z.read(entries[0]) == source)
            host.admit(source, png, pin)
            part.write_bytes(source)
            cmd = ['rustc','--edition=2021','-O',HERE.with_suffix('.rs'),
                   '-L',f'dependency={host.TARGET}/debug/deps','-o',binary]
            for lib in ('png', 'jpeg_decoder'):
                cmd.extend(['--extern',lib+'='+deps[lib]])
            subprocess.run(cmd, env=dict(os.environ,A28_PINNED_PART=str(part)), check=True)
            payload = []
            total = 0
            for mode in (['background'] if png else MODES):
                metrics, item = measure(binary, mode, source)
                results[mode] = metrics
                total += metrics['encoded']
                check(total <= 524288)
                payload.append(item)
            results[prefix] = dict(browser=browser_check(payload), totalBytes=total)
    check(results['rect']['sha256']==results['rotated']['sha256'])
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
