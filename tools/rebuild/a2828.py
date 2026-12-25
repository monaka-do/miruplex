"""Offline A28-28 gate. Only pinned inputs and synthetic control planes."""
import json
import os
import posixpath
import subprocess
from base64 import b64decode
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import a30


def binding(slide, rels, names, part):
    """Check exact fixture order, owner and destination, not a general OPC parser."""
    ns = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    pictures = slide.findall('.//{*}pic')
    background = slide.findall('.//{*}bgPr')
    boxes = background if part in (33, 34) else pictures
    if part not in (29, 30, 33, 34) or len(boxes) != (4 if part == 30 else 1):
        return False
    if part in (33, 34) and pictures:
        return False
    for i, box in enumerate(boxes, 1):
        refs = box.findall('{*}blipFill/{*}blip')
        if len(refs) != 1 or '{%s}link' % ns in refs[0].attrib:
            return False
        rid = refs[0].get('{%s}embed' % ns)
        matches = [r for r in rels if r.get('Id') == rid]
        if rid != f'rId{i}' or len(matches) != 1:
            return False
        r = matches[0]
        if r.get('Type') != ns+'/image' or r.get('TargetMode','Internal') != 'Internal':
            return False
        if r.get('Target') != posixpath.relpath(names[part-1], 'ppt/slides'):
            return False
    return True


def preflight(planes):
    """A30 transfer-only projection. Decode and physical memory are out of scope."""
    state = (0, 0, 0, 0)
    for _, w, h, _ in planes:
        state = a30.step((4*a30.MIB, 0, a30.MIB), state, (0, 4*w*h, 0, w*h))
    return state


def inspect_parts(host):
    for key, raw in host.pinned(host.inputs()).items():
        if key[:8] not in host.PINS:
            continue
        with ZipFile(BytesIO(raw)) as z:
            for n, part in ([(1,33),(4,34)] if key.startswith('8042790f') else [(1,29),(2,30)]):
                slide = ET.fromstring(z.read(f'ppt/slides/slide{n}.xml'))
                rels = ET.fromstring(z.read(f'ppt/slides/_rels/slide{n}.xml.rels'))
                host.check(binding(slide, rels, z.namelist(), part))


def run(page, view, probe, name, planes, part, modes, want):
    import numpy as np
    rows = []
    runs = colors = 0
    for (encoded, w, h, digest), mode in zip(planes, modes, strict=True):
        pixels = np.frombuffer(b64decode(encoded), dtype='uint32').reshape(h,w)
        runs += h + int((pixels[:,1:] != pixels[:,:-1]).sum())
        colors += len(np.unique(pixels))
        rows.append(dict(encoded=encoded, width=w, height=h, hash=digest, mode=mode, part=part))
    size, _, _, closed = preflight(planes)
    reason = 'budget' if closed else 'paths' if runs > 32768 or colors > 4096 else 'ok'
    probe.check(reason == want)
    tests = dict(normal=reason, broken='length', missing='count', hidden='hidden',
                 target='binding', pixel='digest')
    if closed:
        tests = dict(normal=reason)
    if len(rows) == 4:
        tests['order'] = 'binding'
    if reason == 'ok':
        tests.update(cancel='cancel', late='late')
    if name == 'same':
        tests.update(reverse='reordered', silent='timeout', exception='exception', during='late')
    script = Path(__file__).with_suffix('.js').read_text()
    actual = page.evaluate(script, [view, rows, list(tests)])
    for result, expected in zip(actual, tests.values(), strict=True):
        if result[0] != expected:
            raise ValueError((name, expected, result[0]))
        probe.check(result == [expected, size if expected in ('ok','late','reordered') else 0,
                               len(rows) if expected == 'ok' else 0])
    return dict(name=name, runs=runs, colors=colors, result=reason, cases=len(tests),
                transferred=actual[0][1])


def main():
    import a2823 as probe
    from PIL import Image
    from playwright.sync_api import sync_playwright
    inspect_parts(probe.host)
    results = []
    def solid(w,h):
        return probe.plane(Image.new('RGBA',(w,h),(11,12,13,255)))
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder = Path(tmp)
        subprocess.run([os.getenv('TSC','node_modules/.bin/tsc'),'--target','es2022',
                        '--module','es2022','--strict','--lib','es2022,dom','--outDir',tmp,
                        'web/rebuild/view.ts'],cwd=probe.ROOT,check=True)
        view = (folder/'view.js').read_text()
        browser = pw.chromium.launch(executable_path=os.getenv('CHROME_BIN','/usr/bin/chromium'))
        context = browser.new_context(offline=True,service_workers='block')
        requests = []
        def intercept(route):
            requests.append(route.request.url == 'https://a2828.invalid/')
            if requests == [True]:
                route.fulfill(content_type='text/html',body='<!doctype html>')
            else:
                route.abort()
        context.route('**/*',intercept)
        page = context.new_page()
        page.goto('https://a2828.invalid/')
        def test(*args):
            results.append(run(page, view, probe, *args))
        modes = probe.a2819.MODES
        for name, planes in probe.fixtures(folder):
            if name == 'background':
                for part in (33,34):
                    test(name+str(part), planes, part, ['background'], 'ok')
                for h in (424,425):
                    test('remaining'+str(h), planes+[solid(1,h)], 33,
                         ['background','control'], 'ok' if h == 424 else 'paths')
            elif name == 'four':
                test(name, planes, 30, modes, 'paths')
            elif name == 'photo':
                test(name, planes, 29, ['photo'], 'paths')
            else:
                break
        test('same', [solid(512,512)]*4, 30, modes, 'ok')
        test('overflow', [solid(1024,1024),solid(1,1)], 30, ['a','b'], 'budget')
        probe.check(requests == [True] and len(results) == 8)
        browser.close()
    print(json.dumps(results))


if __name__ == '__main__':
    main()
