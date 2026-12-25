"""A28 diagnostic placement adapter. Synthetic native controls, geometry only.

z is the zero-based item index on the native page. rect is the saved frame
when present, clip the occupied viewport before rotation (CSS px, x/y/w/h).
rotation is clockwise degrees. alpha is object opacity, not image pixel alpha.
Word line reflow in a browser, final compositing and glyph coverage are outside
this adapter. A rejected or partial result never supplies a raster placement.
"""
from collections import Counter
import json
import math
import subprocess
import sys

from load_summary import OFFICE, ROOT
from a28_raster_probe import check

sys.path.insert(0, str(ROOT/'tests/rebuild'))
from a5 import mixed
from a6 import unpack
from a21 import deck_guard
from a24 import grid, zip_parts
from a28 import BAR, control, pictures, q


def native(data, compatible):
    command = [OFFICE] + (['--compatible'] if compatible else [])
    return json.loads(subprocess.run(command, input=data, capture_output=True,
                                     timeout=30, check=True).stdout)


def placement(z, item, image):
    preset = item.get('preset') or {}
    if item.get('image') is not None:
        check(image is not None and type(item['image']) is int and item['image'] == image
              and image in item['sources'] and not item['text'] and not preset
              and not item.get('chart'))
        kind = 'image'
    else:
        check(image is None)
        if item.get('chart'):
            check(item['chart'][0] in ('line', 'ppt-cache'))
            kind = 'chart'
        elif item.get('text'):
            kind = 'text'
        else:
            check(preset.get('kind') == 'rect' and item.get('fill') is not None)
            kind = 'rect'
    clip = item['rect']
    rect = preset.get('frame', clip)
    for box in (rect, clip):
        check(len(box) == 4 and all(math.isfinite(x) for x in box) and min(box[2:]) > 0)
    check(not item.get('rotation') and not any(preset.get('flip', ())))
    return dict(z=z, rect=list(rect), clip=list(clip), rotation=item.get('angle', item['turn']*5400000)/60000,
                alpha=preset.get('opacity', 1.), kind=kind)


def expected(z, kind, rect, clip=None, rotation=0, alpha=1.):
    return dict(z=z, kind=kind, rect=rect, clip=rect if clip is None else clip,
                rotation=rotation, alpha=alpha)


def matches(value, reference):
    return (value.keys() == reference.keys()
            and all(value[k] == reference[k] for k in ('kind', 'z', 'rotation', 'alpha'))
            and all(abs(x-y) < 1e-6 for k in ('rect','clip')
                    for x,y in zip(value[k],reference[k],strict=True)))


def verify(data, name, references):
    modes = []
    files = unpack(data)
    for compatible in (False, True):
        report = native(data, compatible)
        check(report['kind'] == name and report['load'] == report['status'] == 'strict')
        pages = []
        for page, (total, targets) in zip(report['pages'], references, strict=True):
            check(not page['hidden'] and len(page['items']) == total)
            check([i for i, it in enumerate(page['items']) if it.get('image') is not None]
                  == [ref['z'] for ref, part in targets if part])
            records = []
            for ref, part in targets:
                image = None
                if part:
                    check(files[part].startswith(b'\x89PNG\r\n\x1a\n'))
                    image = list(files).index(part)+1
                z = ref['z']
                item = page['items'][z]
                record = placement(z,item,image)
                check(matches(record,ref))
                records.append(record)
            pages.append(records)
        modes.append(pages)
    check(modes[0] == modes[1])
    return modes[0]


def word():
    # A5 header, body and footer. Native fixed-flow positions before font reflow.
    # 15 twips/px, 9525 EMU/px, and 200 twips between the preceding line and image.
    x = 1191/15
    w, h = 1080000/9525, 360000/9525
    header = expected(1,'image',[x,720/15,w,h]), 'word/media/image1.png'
    body = expected(29,'image',[x,(6874+287.5+200)/15,5148000/9525,900900/9525]), 'word/media/image3.png'
    def footer(z):
        return expected(z,'image',[x,(16838-720)/15-h,w,h]), 'word/media/image2.png'
    return verify(mixed('word',0),'word',[(36,[header,footer(35)]),(33,[header,body,footer(32)])])


def spreadsheet():
    # A24. The second control changes both a cell dimension and the chart anchor.
    result = []
    for doc, cell, frame in [
        (grid(), [80,24], [84,50,400,240]),
        (grid('defaultRowHeight="15" baseColWidth="10"', 'ht="30" customHeight="1"',
              '<col min="2" max="3" width="10"/>'), [75,40], [79,62,365,200])
    ]:
        result.extend(verify(zip_parts(doc),'excel',[(2,[
            (expected(0,'text',[0,0,*cell]),None), (expected(1,'chart',frame),None)])]))
    return result


def slides():
    # A28-4 picture and two charts. Use the standard two-axis bar control.
    parts = pictures()
    parts[BAR] = control()[BAR]
    pages = verify(q.package(parts),'pptx',[
        (2,[(expected(0,'chart',[57.6,144,710.4,499.2]),None),
            (expected(1,'chart',[806.4,144,422.4,384]),None)]),
        (1,[(expected(0,'image',[1056,57.6,144,144]),'ppt/media/image-1-1.png')])])
    # A21 direct shapes. Separate clipping and rotation to keep clip local.
    for angle in (8,0):
        deck = deck_guard('rect',50000,(560,250,100,60))
        slide = deck[q.S].replace(b'FFFFFF',b'333333')
        if angle:
            deck[q.S] = slide.replace(b'<a:xfrm>',b'<a:xfrm rot="480000">',1)
            rect, clip = [100,50,400,400], None
        else:
            deck[q.S] = slide.replace(b'x="952500"', b'x="-95250"',1)
            rect, clip = [-10,50,400,400], [0,50,390,400]
        pages.extend(verify(q.package(deck),'pptx',[(2,[
            (expected(0,'rect',rect,clip,angle,.5),None),
            (expected(1,'text',[560,250,100,60],[560,267.5,100,25]),None)])]))
    return pages


def main():
    cases = {'word':word(), 'excel':spreadsheet(), 'pptx':slides()}
    # D6 is a separate display mode. The strict and compatibility paths both
    # reject these inputs; no placeholder is reported as a decoded image.
    for name in cases:
        for compatible in (False,True):
            bad = native(mixed(name,1),compatible)
            check(bad.get('status') == 'unsupported-png16' and not bad.get('pages'))
    for compatible in (False,True):
        bad = native(mixed('excel',0),compatible)
        check(bad.get('stage') == 'Structure' and bad.get('status') == 'unsupported'
              and not bad.get('pages'))
    # Every field must be observable by the comparator.
    record = cases['pptx'][-1][0]
    for key, value in [('kind','image'),('z',1),('alpha',1.),('rotation',8),
                       ('rect',record['clip']),('clip',record['rect'])]:
        check(not matches({**record,key:value},record))
    print(json.dumps(dict(modes=['strict','compatible'], unit='CSS px',
                          negativeReads=8, fieldControls=6, geometry=cases,
                          counts={k:Counter(v['kind'] for page in pages for v in page)
                                  for k,pages in cases.items()})))


if __name__ == '__main__':
    main()
