"""A28-21. Reproduce the pre-implementation scorecard, never a product score."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import posixpath
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from audit_stops import inputs, pinned, PINS
from load_summary import ROOT

PIN = '15d96baa2060e021e61518bbdc2d6cec3e4ac5682026b087fb40a2d33429c8ec'
RID = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
RULES = ['P-MASTER-OVERRIDE-01/1.0', 'P-NOTES-ORDER-01/1.0', 'P-BAR-AXIS-01/1.0',
         'P-DUP-PPR-01/1.0', 'P-BULLET-SIZE-01/1.0', 'P-CHEVRON-INSET-01/1.0']


def check(ok):
    if not ok:
        raise ValueError('A28-21 invariant')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return sha256(canonical(value)).hexdigest()


def local(e):
    return e.tag.split('}')[-1]


def xml_tree(e):
    # Expanded names are invariant under ElementTree namespace registration.
    return [e.tag, e.attrib, e.text, [xml_tree(c) for c in e]]


def content(e, number):
    # Preserve paragraph/run boundaries. Slide fields use position, never cache.
    rows = []
    for p in e.findall('.//{*}p'):
        runs = []
        for c in p:
            if local(c) == 'fld':
                check(c.get('type') == 'slidenum')
                runs.append(str(number))
            elif local(c) == 'r':
                runs.append(c.findtext('{*}t', default=''))
            elif local(c) == 'br':
                runs.append('\n')
        rows.append(runs)
    return digest(rows)


def cells(table, box, number):
    widths = [int(c.get('w')) for c in table.find('{*}tblGrid')]
    top = box[1]
    rows = []
    for row in table.findall('{*}tr'):
        left, height = box[0], int(row.get('h'))
        line = []
        for cell, width in zip(row.findall('{*}tc'), widths, strict=True):
            line.append(dict(box=[left, top, width, height], text=content(cell, number)))
            left += width
        rows.append(line)
        top += height
    return rows


class Package:
    """Read only four pinned archives; no extraction or external dereference."""

    def __init__(self, archive):
        self.z = archive
        self.order = archive.namelist()

    def xml(self, path):
        return ET.fromstring(self.z.read(path))

    def part(self, path):
        return self.order.index(path) + 1

    def resolve(self, path, kind, rid=None):
        parent, name = posixpath.split(path)
        rels = self.xml(f'{parent}/_rels/{name}.rels')
        r, = [r for r in rels if r.get('Type').endswith('/'+kind)
              and (rid is None or r.get('Id') == rid)]
        check(r.get('TargetMode', 'Internal') == 'Internal')
        return posixpath.normpath(posixpath.join(parent, r.get('Target'))).lstrip('/')

    def image(self, e, path):
        rid = e.find('.//{*}blip').attrib[RID+'embed']
        dst = self.resolve(path, 'image', rid)
        crop = e.find('.//{*}srcRect')
        return dict(rid=rid, part=self.part(dst), sha256=sha256(self.z.read(dst)).hexdigest(),
                    crop=[int(crop.get(k, '0')) if crop is not None else 0 for k in 'ltrb'])

    def chart(self, e, path):
        rid = e.find('.//{*}chart').attrib[RID+'id']
        dst = self.resolve(path, 'chart', rid)
        xml = self.xml(dst)
        book = self.resolve(dst, 'package', xml.find('.//{*}externalData').attrib[RID+'id'])
        kind, = [local(c) for c in xml.find('.//{*}plotArea') if local(c).endswith('Chart')]
        series = []
        for ser in xml.findall('.//{*}ser'):
            series.append(digest([(p.get('idx'), p.findtext('{*}v')) for p in ser.findall('.//{*}pt')]))
        return dict(rid=rid, part=self.part(dst), workbook=self.part(book), kind=kind,
                    series=series, sha256=sha256(self.z.read(dst)).hexdigest())

    def item(self, e, path, number):
        xfrm = e.find('.//{*}xfrm')
        off, ext = xfrm.find('{*}off'), xfrm.find('{*}ext')
        box = [int(off.get('x')), int(off.get('y')), int(ext.get('cx')), int(ext.get('cy'))]
        geom = e.find('.//{*}prstGeom')
        item = dict(owner=self.part(path), id=int(e.find('.//{*}cNvPr').get('id')),
                    kind=local(e), box=box, rotation=int(xfrm.get('rot', '0')),
                    preset=geom.get('prst') if geom is not None else None, text=content(e, number),
                    links=len(e.findall('.//{*}hlinkClick')))
        if local(e) == 'pic':
            item['image'] = self.image(e, path)
        elif local(e) == 'graphicFrame':
            table = e.find('.//{*}tbl')
            if table is not None:
                item['cells'] = cells(table, box, number)
            else:
                item['chart'] = self.chart(e, path)
        else:
            check(local(e) == 'sp')
        return item

    def slide(self, path, number):
        slide = self.xml(path)
        layout = self.resolve(path, 'slideLayout')
        master = self.resolve(layout, 'slideMaster')
        # Only the non-placeholder static layout text is inherited in this set.
        # Numbered placeholders are supplied by the slide, not by the cache.
        items = []
        for owner in [master, layout, path]:
            tree = self.xml(owner).find('.//{*}spTree')
            for e in tree[2:]:
                if owner != path and e.find('.//{*}ph') is not None:
                    continue
                items.append(self.item(e, owner, number))
        for owner in [path, layout, master]:
            bg = self.xml(owner).find('{*}cSld/{*}bg')
            if bg is not None:
                break
        check(bg is not None)
        background = dict(owner=self.part(owner), source=digest(xml_tree(bg)))
        if bg.find('.//{*}blip') is not None:
            background['image'] = self.image(bg, owner)
        return dict(number=number, part=self.part(path), layout=self.part(layout),
                    master=self.part(master), background=background, items=items)

    def card(self, prefix):
        path = 'ppt/presentation.xml'
        root = self.xml(path)
        size = [int(root.find('{*}sldSz').get(k)) for k in ('cx','cy')]
        slides = [self.slide(self.resolve(path, 'slide', s.attrib[RID+'id']), i)
                  for i, s in enumerate(root.find('{*}sldIdLst'), 1)]
        count = {'6875b104':6, '6cb576b8':2, '8042790f':0, 'af4dfc3a':0}[prefix]
        stop = {'8042790f':'Opc.forbidden/S04','af4dfc3a':'Opc.invalid'}.get(prefix)
        return dict(strict='Opc.invalid/U03', baselineStop=stop, baselineWarnings=RULES[:count],
                    size=size, slides=slides)


def compare(expected, observed):
    """Compare source-normalized pages. Box units are exact integer EMUs."""
    failures = set()
    if expected['background'] != observed['background']:
        failures.add('background')
    if any(expected[k] != observed[k] for k in ('part', 'layout', 'master', 'number')):
        failures.add('source')
    identity = lambda row: (row['owner'], row['id'])
    left, right = expected['items'], observed['items']
    if len(left) != len(right):
        failures.add('count')
    if list(map(identity, left)) != list(map(identity, right)):
        failures.add('order')
    for a, b in zip(left, right):
        if a['box'] != b['box'] or a['rotation'] != b['rotation']:
            failures.add('position')
        if a['text'] != b['text'] or a['links'] != b['links']:
            failures.add('content')
        if a['kind'] != b['kind'] or a['preset'] != b['preset']:
            failures.add('geometry')
        for field in ('image', 'chart', 'cells'):
            if a.get(field) != b.get(field):
                failures.add(field)
    return failures


def controls(cards):
    detected = Counter()
    for key, deck in cards.items():
        for page in deck['slides']:
            def reject(name, changed, error):
                check(error in compare(page, changed))
                detected[name] += 1

            check(not compare(page, deepcopy(page)))
            for i, e in enumerate(page['items']):
                changed = deepcopy(page)
                changed['items'].pop(i)
                reject('missing', changed, 'count')
                changed = deepcopy(page)
                changed['items'][i]['box'][0] += 9525
                reject('misplaced', changed, 'position')
                changed = deepcopy(page)
                changed['items'][i]['text'] = '0'*64
                reject('content', changed, 'content')
                if 'chart' in e:
                    changed = deepcopy(page)
                    changed['items'][i]['chart']['series'].pop()
                    reject('chartSeries', changed, 'chart')
                if 'cells' in e:
                    changed = deepcopy(page)
                    changed['items'][i]['cells'][0].pop()
                    reject('cellMissing', changed, 'cells')
            changed = deepcopy(page)
            changed['items'].reverse()
            reject('order', changed, 'order')
            if key.startswith('8042790f') and page['number'] in (1, 4):
                check(not any('image' in e for e in page['items']))
                changed = deepcopy(page)
                del changed['background']['image']
                reject('background', changed, 'background')
            if key.startswith('af4dfc3a') and page['number'] == 1:
                check(sum('image' in e for e in page['items']) == 1)
                table, = [e for e in page['items'] if 'cells' in e]
                check(list(map(len, table['cells'])) == [3]*4)
                changed = deepcopy(page)
                photo = next(e for e in changed['items'] if 'image' in e)
                frame = next(e for e in changed['items'] if 'cells' in e)
                photo['box'], frame['box'] = frame['box'], photo['box']
                reject('photoTable', changed, 'position')
            if key.startswith('af4dfc3a') and page['number'] == 2:
                changed = deepcopy(page)
                photos = [e for e in changed['items'] if 'image' in e]
                check([e['image']['rid'] for e in photos] == ['rId1', 'rId2', 'rId3', 'rId4'])
                check({e['image']['part'] for e in photos} == {30})
                photos[0]['image'], photos[1]['image'] = photos[1]['image'], photos[0]['image']
                reject('samePartSwap', changed, 'image')
    return detected


def main():
    cards = {}
    for key, raw in sorted(pinned(inputs()).items()):
        if PINS[key][0] == 'PPTX':
            with ZipFile(BytesIO(raw)) as archive:
                cards[key] = Package(archive).card(key[:8])
    check(len(cards) == 4 and sum(len(d['slides']) for d in cards.values()) == 17)
    check(digest(cards) == PIN)
    detected = controls(cards)
    output = ROOT/'target/a2821'
    output.mkdir(parents=True, exist_ok=True)
    (output/'scorecard.json').write_bytes(canonical(cards))
    print(json.dumps(dict(scorecard=PIN, detected=detected, decks=4, slides=17)))


if __name__ == '__main__':
    main()
