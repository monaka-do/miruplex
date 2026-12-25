"""A28-28: fixed geometry review. No document arguments, network or rendering."""
from fractions import Fraction
from io import BytesIO
from pathlib import PurePosixPath
import posixpath
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import zlib

import numpy as np

import a2828_png as probe
from a28_raster_probe import check, inputs, pinned, ROOT


REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def resolve(z, part, kind, rid=None):
    path = PurePosixPath(part)
    rels = ET.fromstring(z.read(str(path.parent/'_rels'/(path.name+'.rels'))))
    rel, = [r for r in rels if r.get('Type').endswith('/'+kind)
            and (rid is None or rid == r.get('Id'))]
    check(rel.get('TargetMode', 'Internal') == 'Internal')
    return posixpath.normpath(posixpath.join(str(path.parent), rel.get('Target')))


def inspect(z, page, data):
    deck = 'ppt/presentation.xml'
    pres = ET.fromstring(z.read(deck))
    size = pres.find('{*}sldSz')
    check((int(size.get('cx')), int(size.get('cy'))) == (960*9525, 540*9525))
    rid = pres.find('{*}sldIdLst')[page-1].get(REL+'id')
    check(rid is not None)
    part = resolve(z, deck, 'slide', rid)
    check(part == f'ppt/slides/slide{page}.xml')
    layout = resolve(z, part, 'slideLayout')
    master = resolve(z, layout, 'slideMaster')
    for parent in (layout, master):
        tree = ET.fromstring(z.read(parent))
        check(len(tree.find('{*}cSld/{*}spTree')) == 2)
        check((tree.find('.//{*}bgRef') is not None) == (parent == layout))
    content = ET.fromstring(z.read(part)).find('{*}cSld')
    fill = content.find('{*}bg/{*}bgPr/{*}blipFill')
    check(all(fill.find(path).attrib == {} for path in
              ['{*}srcRect', '{*}stretch/{*}fillRect', '{*}blip/{*}lum']))
    rid = fill.find('{*}blip').get(REL+'embed')
    check(rid is not None)
    image = resolve(z, part, 'image', rid)
    check(z.read(image) == data and z.namelist().index(image)+1 == (33 if page == 1 else 34))
    if page == 4:
        links = [e.get(REL+'id') for e in content.findall('.//{*}hlinkClick')]
        check(len(set(links)) == 1 and links[0] is not None)
        rel, = [r for r in ET.fromstring(z.read('ppt/slides/_rels/slide4.xml.rels'))
                if r.get('Id') == links[0]]
        check(rel.get('Type').endswith('/hyperlink') and rel.get('TargetMode') == 'External')
    tree = content.find('{*}spTree')
    check(all(int(n) == 0 for e in tree.find('{*}grpSpPr/{*}xfrm') for n in e.attrib.values()))
    stats, boxes = [], []
    for shape in list(tree)[2:]:
        check(shape.tag.endswith('}sp'))
        props = shape.find('{*}spPr')
        check(props.find('{*}prstGeom').get('prst') == 'rect')
        xfrm = props.find('{*}xfrm')
        check(not xfrm.attrib)
        boxes.append(tuple(int(xfrm[i//2].get(k)) for i, k in enumerate(('x','y','cx','cy'))))
        color = props.find('{*}solidFill/{*}srgbClr')
        if color is None:
            check(props.find('{*}noFill') is not None)
        else:
            check(color.get('val') == ('FFFFFF' if page == 1 else '000000'))
        line = props.find('{*}ln')
        if line.attrib:
            check(line.find('{*}solidFill/{*}srgbClr') is not None and
                  line.find('.//{*}alpha') is None and line.find('{*}prstDash').get('val') == 'solid')
        else:
            check(len(line) == 0)
        shadow = props.find('.//{*}outerShdw')
        if shadow is not None:
            check((shadow.get('blurRad'), shadow.get('dist')) == ('127000','50800'))
        stats.append((len(shape.findall('.//{*}t')),
                      0 if color is None else int(color.find('{*}alpha').get('val')),
                      int(line.get('w','0')),
                      0 if shadow is None else int(shadow.find('.//{*}alpha').get('val')),
                      len(shape.findall('.//{*}hlinkClick'))))
    if page == 1:
        check(stats == [(2,0,0,0,0), (1,0,0,0,0), (0,15000,12700,0,0), (1,0,0,0,0)])
        check(boxes[2] == boxes[3] == (548640,4023360,2926080,411480))
        return boxes[2], stats[2][2]
    check(stats == [(0,50000,0,0,0), (1,0,0,60000,0), (1,0,0,0,2)])
    check(boxes[0] == (0,0,9144000,5143500))


def stroke_trial(data, box, width):
    # Diagnostic point samples in the stroke interior, away from joins.
    x,y,_,h = [Fraction(n,9525) for n in box]
    half = Fraction(width,2*9525)
    ys = [i for i in range(540) if y+half < i and i+1 < y+h-half]
    xs = [j for j in range(1920) if abs(Fraction(2*j+1,4)-x) < half]
    check(xs == [114,115,116] and ys == list(range(424,464)))
    # Only the inner half of display column 58 is covered under this point model.
    def stripe(changed):
        compressor = zlib.compressobj()
        row = bytearray(5761)
        if changed:
            row[1+3*xs[-1]:4+3*xs[-1]] = bytes([255])*3
        plain = bytes(5761)
        stream = b''.join(compressor.compress(row if i//2 in ys else plain) for i in range(1080))
        return probe.envelope(data, stream+compressor.flush())
    with TemporaryDirectory() as tmp:
        binary = probe.compile_probe(tmp)
        a, b = [np.frombuffer(probe.run(binary, stripe(mode)), np.uint8).reshape(540,960,4)
                for mode in (False, True)]
    diff = np.argwhere(np.any(a != b, axis=2))
    check(diff.tolist() == [[i,58] for i in ys])
    # Pixel-center masking after scaling does not cover the changed column.
    check(abs(Fraction(117,2)-x) > half)
    print('stroke point model', len(diff), 'changed pixels')


def review():
    data = probe.fixed()
    raw, = [v for k,v in pinned(inputs()).items() if k.startswith('8042790f')]
    with ZipFile(BytesIO(raw)) as z:
        check([i+1 for i,n in enumerate(z.namelist()) if n.startswith('ppt/media/')] == [33,34])
        box, width = inspect(z, 1, data)
        inspect(z, 4, data)
    stroke_trial(data, box, width)
    media = (ROOT/'src/rebuild/src/package/office/media.rs').read_text()
    check(all(s in media for s in ('width * height > 1 << 20', 'self.0 > 4 << 20',
                                    'expected > (4 << 20) + 8192', 'BYTES: usize = 512 << 10')))
    src = int.from_bytes(data[16:20],'big') * int.from_bytes(data[20:24],'big')
    check(len(data) <= 512 << 10 and src > 1 << 20 and 2*src <= 4 << 20 < 3*src)
    check(3*src+1080 > (4 << 20)+8192)
    with TemporaryDirectory() as tmp:
        binary = probe.compile_probe(tmp)
        for n,i in enumerate((1,4,1),1):
            rgba = probe.checked(binary, data)
            print('page, cumulative raw pixels / filtered bytes / RGBA bytes', i,
                  n*src, n*(3*src+1080), n*len(rgba))
    pix = np.frombuffer(rgba,dtype='<u4').reshape(540,960)
    runs = 540+int(np.count_nonzero(pix[:,1:] != pix[:,:-1]))
    colors = len(np.unique(pix))
    print('background runs/colors', runs, colors)
    check(runs == 32768-424 and colors == 288)
    # Flat sRGB arithmetic trial only. Excludes shadow, lines and text.
    base = np.frombuffer(rgba, np.uint8).reshape(540,960,4)[:,:,:3].astype(np.uint16)
    for box, alpha, fg in ((box,15,255), ((0,0,9144000,5143500),50,0)):
        x,y,w,h = box
        plane = base[(y+9524)//9525:(y+h)//9525, (x+9524)//9525:(x+w)//9525]
        mixed = ((100-alpha)*plane+alpha*fg+50)//100
        hidden = int(np.all(mixed == fg, axis=2).sum())
        print('flat model: alpha, interior, foreground-only matches', alpha, plane.size//3, hidden)
        check(hidden == 0 and plane.size//3 == (12852 if alpha == 15 else 518400))


if __name__ == '__main__':
    review()
