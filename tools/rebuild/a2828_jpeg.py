"""A28-28. Offline fixed JPEG visibility controls only. Emit counts, never images."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np
from PIL import Image, JpegImagePlugin

import a2819
import a2822
import a2823
import a28_raster_probe as host
from a28_raster_probe import check

QUALITIES = (35, 62, 95)
DECODER = """
fn main() {
    use std::io::{Read, Write};
    let mut bytes = Vec::new();
    std::io::stdin().take(524289).read_to_end(&mut bytes).unwrap();
    assert!(bytes.len() <= 524288);
    let mut decoder = jpeg_decoder::Decoder::new(&bytes[..]);
    decoder.set_max_decoding_buffer_size(400*300*3);
    let (w,h) = match std::env::args().nth(1).unwrap().as_str() {
        "64" => (64,64), "16" => (16,16), "400" => (400,300), _ => panic!(),
    };
    assert_eq!(decoder.scale(w,h).unwrap(), (w,h));
    let pixels = decoder.decode().unwrap();
    assert_eq!(pixels.len(), w as usize * h as usize * 3);
    std::io::stdout().write_all(&pixels).unwrap();
}
"""


def decode(binary, mask, sampling, quality, factor, changed, adaptive_color=False):
    h, w = mask.shape
    im = Image.new('RGB', (w, h), (128, 128, 128) if not adaptive_color else (128, 73, 197))
    if changed:
        im.paste((255, 88, 0), (0, 0, w, h), Image.fromarray(~mask))
    buf = BytesIO()
    im.save(buf, format='JPEG', quality=quality, subsampling=sampling)
    check(JpegImagePlugin.get_sampling(Image.open(buf)) == sampling)
    out = subprocess.check_output([binary, str(w//factor)], input=buf.getvalue(), timeout=5)
    return np.frombuffer(out, dtype=np.uint8).reshape(h//factor, w//factor, 3)


def guards(mask, sampling, factor):
    """Require the complete native coding unit, optionally its chroma neighbors."""
    h, w = mask.shape
    bh = 16 if sampling == 2 else 8
    bw = 16 if sampling else 8
    units = mask.reshape(h//bh, bh, w//bw, bw).all(axis=(1, 3))
    dy, dx = bh//8-1, bw//8-1
    def erode(valid):
        padded = np.pad(valid, ((dy, dy), (dx, dx)), mode='edge')
        window = np.lib.stride_tricks.sliding_window_view(padded, (2*dy+1, 2*dx+1))
        return window.all(axis=(-2, -1))

    def expand(valid):
        return valid.repeat(bh//factor, axis=0).repeat(bw//factor, axis=1)

    nodes = expand(units)
    yield nodes
    yield erode(nodes)
    yield expand(erode(units))


def sweeps(binary):
    rows = {}
    for sampling in range(3):
        for factor in (1, 4):
            for axis in ('x', 'y'):
                hits = np.zeros(4, dtype=int)
                for q in QUALITIES:
                    for cut in range(32, 48):
                        native = np.indices((64, 64))[int(axis == 'x')] < cut
                        coord = np.indices((64//factor,)*2)[int(axis == 'x')]
                        visible = (coord+.5)*factor < cut
                        a, b = (decode(binary, native, sampling, q, factor, c) for c in (False, True))
                        changed = (a != b).any(axis=2)
                        masks = [visible, *guards(native, sampling, factor)]
                        check(all(m.any() for m in masks))
                        hits += [bool((changed & m).any()) for m in masks]
                check(hits[0] > 0 and not hits[2:].any())
                check((hits[1] > 0) == (sampling == 2 or (sampling == 1 and axis == 'x')))
                rows[f'{sampling}/{factor}/{axis}'] = hits.tolist()
    return rows


def inside(mode, x, y):
    if mode == 'crop':
        return (x >= .14706) & (y >= .08824) & (x < 1) & (y < 1)
    if mode == 'ellipse':
        return (2*x-1)**2 + (2*y-1)**2 <= 1
    return np.ones(np.broadcast_shapes(x.shape, y.shape), dtype=bool)


def footprint(mode, invalid):
    # A28-19 local output. Discard a whole output pixel if any contributing tap is unsafe.
    y, x = np.ogrid[:327, :327]
    u = (x+.5)/327 + (.14706 if mode == 'crop' else 0.)
    v = (y+.5)/327 + (.08824 if mode == 'crop' else 0.)
    active = inside(mode, u, v)
    bad = np.zeros_like(active)
    valid = np.zeros_like(active)

    def taps(t, n):
        s = t*n-.5
        i = np.floor(s).astype(int)
        return (i, 1-(s-i)), (i+1, s-i)

    for j, wy in taps(v, 300):
        for i, wx in taps(u, 400):
            use = active & (wx*wy > 0) & (i >= 0) & (j >= 0) & (i < 400) & (j < 300)
            use &= inside(mode, (i+.5)/400, (j+.5)/300)
            valid |= use
            bad |= use & invalid[j.clip(0, 299), i.clip(0, 399)]
    return valid, bad


def placements(tmp, binary):
    raw, = [v for k,v in host.pinned(host.inputs()).items() if k.startswith('af4dfc3a')]
    index, length, pin = host.PINS['af4dfc3a']
    with ZipFile(BytesIO(raw)) as z:
        a2819.verify_xml(z, False)
        a, b = z.infolist()[index-1:index+1]
        check(a.file_size == b.file_size == length and z.read(a) == z.read(b))
        part = z.read(a)
    host.admit(part, False, pin)
    (tmp/'part').write_bytes(part)
    probe = a2823.build(tmp, Path(a2819.__file__).with_suffix('.rs'))
    rows = {}
    for mode in ('rect', 'rotated', 'crop', 'ellipse'):
        rgba = subprocess.check_output([probe, mode], timeout=5, stderr=subprocess.PIPE)
        base = np.frombuffer(rgba, dtype=np.uint8).reshape(327, 327, 4)
        y, x = np.ogrid[:1200, :1600]
        native = inside(mode, (x+.5)/1600, (y+.5)/1200)
        unit, narrow, guard = guards(native, 2, 4)
        visible, remove = footprint(mode, ~guard)
        _, thin = footprint(mode, ~narrow)
        check(not (thin & ~remove).any())
        check(np.array_equal(base[:, :, 3], visible*255))
        trial = base.copy()
        trial[remove] = 0
        diff = (base != trial).any(axis=2)
        check(np.array_equal(diff, remove) and not trial[~visible].any())
        check(visible.sum() > remove.sum() and remove.any() == (mode in ('crop', 'ellipse')))
        controls = []
        if remove.any():
            for q in QUALITIES:
                a, b = (decode(binary, native, 2, q, 4, c) for c in (False, True))
                _, hits = footprint(mode, (a != b).any(axis=2))
                check(hits.any() and not (hits & ~thin).any())
                controls.append(int(hits.sum()))
        rows[mode] = dict(visible=int(visible.sum()), mcu_loss=int(footprint(mode, ~unit)[1].sum()),
                          narrow_loss=int(thin.sum()), guarded_loss=int(diff.sum()), affected_footprints=controls)
    return rows


def adaptive(binary):
    # Hypothetical encoder selects one global quality from the mean of all source reds.
    native = np.indices((64, 64))[1] < 32
    decoded = []
    for changed in (False, True):
        red = np.where(native | (not changed), 128, 255)
        quality = 95 if red.mean() < 160 else 35
        decoded.append(decode(binary, native, 2, quality, 4, changed, True))
    _, _, guard = guards(native, 2, 4)
    hits = ((decoded[0] != decoded[1]).any(axis=2) & guard).sum()
    check(hits > 0)
    return int(hits)


def main():
    with TemporaryDirectory() as name:
        tmp = Path(name)
        old = a2822.leakage(tmp)
        src = tmp/'decoder.rs'
        src.write_text(DECODER)
        binary = a2822.compile_trial(tmp, src, False)
        print(json.dumps(dict(baseline=old, adaptive=adaptive(binary), sweeps=sweeps(binary), placements=placements(tmp, binary))))


if __name__ == '__main__':
    main()
