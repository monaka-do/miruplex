"""A28-28. Offline placement-isolation controls. No JPEG decoding or product path."""
from io import BytesIO
from itertools import permutations
import json
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import numpy as np

import a2819
import a2828_jpeg as jpeg
from a28_raster_probe import check, inputs, pinned


def verify():
    raw, = [v for k, v in pinned(inputs()).items() if k.startswith('af4dfc3a')]
    with ZipFile(BytesIO(raw)) as z:
        a2819.verify_xml(z, False)
        slide = ET.fromstring(z.read('ppt/slides/slide2.xml'))
        fills = slide.findall('.//{*}pic/{*}blipFill')
        check(len(fills) == 4 and all('dpi' not in f.attrib for f in fills))
        check(len({f.find('{*}blip').get('{' + a2819.REL + '}embed') for f in fills}) == 4)


def local(mode):
    # Reuse the IDCT footprint model. Colours are synthetic coordinate tags,
    # not samples from the original. Rotation is applied later, as in A28-19.
    y, x = np.ogrid[:1200, :1600]
    mask = jpeg.inside(mode, (x+.5)/1600, (y+.5)/1200)
    _, narrow, wide = jpeg.guards(mask, 2, 4)
    visible, lost = jpeg.footprint(mode, ~narrow)
    _, excluded = jpeg.footprint(mode, ~wide)
    check(not (lost & ~excluded).any())
    y, x = np.ogrid[:327, :327]
    crop = mode == 'crop'
    u = (x+.5)/327 + (.14706 if crop else 0.)
    v = (y+.5)/327 + (.08824 if crop else 0.)
    check(np.array_equal(visible, jpeg.inside(mode, u, v)))
    plane = np.empty((327, 327, 4), dtype=np.uint8)
    plane[:, :, 0] = np.floor(u*251) % 251
    plane[:, :, 1] = np.floor(v*251) % 251
    plane[:, :, 2:] = 255
    plane[~visible] = 0
    return plane, [int(m.sum()) for m in (visible, lost, excluded)]


def reuse(work, mode):
    # Independent integer coordinates in 1/100000 of a target pixel.
    n = 327
    y, x = np.ogrid[:n, :n]
    a = (2*x+1)*50000
    b = (2*y+1)*50000
    if mode == 'crop':
        a += n*14706
        b += n*8824
    keep = (a < n*100000) & (b < n*100000)
    if mode == 'ellipse':
        keep &= (2*x+1-n)**2 + (2*y+1-n)**2 <= n*n
    work.fill(0)
    j, i = np.nonzero(keep)
    work[j, i, 0] = a[0, i]*251//(100000*n)
    work[j, i, 1] = b[j, 0]*251//(100000*n)
    work[j, i, 2:] = 255


def compare(candidate, expected):
    # Distinguish surviving RGB under alpha=0 from visible geometry changes.
    hidden = expected[:, :, 3] == 0
    leak = np.count_nonzero(candidate[hidden, :3].any(axis=1))
    missing = np.count_nonzero(~hidden & (candidate[:, :, 3] == 0))
    changed = np.count_nonzero((candidate != expected).any(axis=2))
    return [int(n) for n in (leak, missing, changed)]


def main():
    verify()
    modes = tuple(a2819.MODES)
    planes, counts = zip(*(local(m) for m in modes), strict=True)
    check(counts == ([83142, 1427, 3408], [106929, 0, 0], [106929, 0, 0], [84009, 4108, 7770]))
    expected = dict(zip(modes, planes, strict=True))
    # Pairwise visits of the same part. One fresh local target per placement
    # versus reusing the first already composed plane by part identity alone.
    rejected = 0
    for a, b in permutations(modes, 2):
        work = expected[a].copy()
        reuse(work, b)
        check(compare(work, expected[b]) == [0, 0, 0])
        mismatch = compare(expected[a], expected[b])[2] > 0
        check(mismatch == ({a, b} != {'rect', 'rotated'}))
        rejected += int(mismatch)
    crop, rect = planes[:2]
    alpha_only = crop.copy()
    hidden = crop[:, :, 3] == 0
    alpha_only[hidden, :3] = rect[hidden, :3]
    rows = [compare(rect, crop), compare(crop, rect), compare(alpha_only, crop)]
    check(rows[0][:2] == [23787, 0] and rows[1][:2] == [0, 23787])
    check(rows[2] == [23787, 0, 23787] and np.array_equal(alpha_only[:, :, 3], crop[:, :, 3]))
    print(json.dumps(dict(local=counts, ordered_pairs=12, alias_differences=rejected,
                          rect_crop=rows[0], crop_rect=rows[1], alpha_only=rows[2])))


if __name__ == '__main__':
    main()
