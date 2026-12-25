"""A28 offline coverage hypothesis. No production access or files outside the trial."""
from pathlib import Path
from tempfile import TemporaryDirectory
import zlib

import numpy as np

import a28_mask_cost as cost
from a28_raster_probe import check


def _rows(png):
    """Read two native RGB rows at a time from the pinned pair of IDAT chunks."""
    rest = png[33:]
    stream = bytearray()
    for _ in range(2):
        size = int.from_bytes(rest[:4], 'big')
        check(rest[4:8] == b'IDAT')
        stream.extend(rest[8:8+size])
        rest = rest[12+size:]
    check(len(rest) == 12 and rest[4:8] == b'IEND')
    decoder = zlib.decompressobj()
    prior = bytearray(5760)
    for _ in range(1080):
        data = decoder.decompress(stream, 5761)
        stream = decoder.unconsumed_tail
        check(len(data) == 5761 and data[0] in (1, 2, 4))
        row = bytearray(data[1:])
        if data[0] == 4:
            # ISO/IEC 15948 §9 Paeth. Distance to left = abs(up - diagonal).
            for j, value in enumerate(row):
                left = row[j-3] if j >= 3 else 0
                up = prior[j]
                diagonal = prior[j-3] if j >= 3 else 0
                a, b = up-diagonal, left-diagonal
                best = min(abs(a), abs(b), abs(a+b))
                predicted = left if best == abs(a) else up if best == abs(b) else diagonal
                row[j] = (predicted + value) & 255
        elif data[0] == 2:
            np.frombuffer(row,np.uint8)[:] += np.frombuffer(prior,np.uint8)
        else:
            for j in range(3,5760):
                row[j] = (row[j] + row[j-3]) & 255
        prior = row
        yield np.frombuffer(row,np.uint8).reshape(960,2,3)
    if not decoder.eof:
        check(not decoder.decompress(stream,1))
    check(decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail)


def _average(block, keep):
    # [native rows, destination columns, native columns within cell, RGB]
    count = keep.sum(axis=(0,2),dtype=np.uint16)
    rgb = (block*keep[...,None]).sum(axis=(0,2),dtype=np.uint16)
    result = np.zeros((960,4),dtype=np.uint8)
    result[:,:3] = (rgb + count[:,None]//2) // np.maximum(1,count[:,None])
    result[:,3] = (count > 0)*255
    return result


def _pixels(a,b):
    return int(np.count_nonzero(np.any(a != b,axis=2)))


def _finish(source, hidden):
    result = source.copy()
    result[hidden] = 0
    return result


def _bits(keep):
    cells = keep.reshape(540,2,960,2).transpose(0,2,1,3).reshape(540,960,4)
    return np.packbits(cells, axis=-1, bitorder='little')[:,:,0].copy()


def _synthetic(change):
    """Unambiguous 2x2 colours. Change red by +128 only at chosen samples."""
    compressor = zlib.compressobj(9)
    encoded = bytearray()
    tile = np.array([[[9,42,35],[77,3,90]],[[34,8,101],[21,87,13]]],np.uint8)
    pair = np.tile(tile,(1,960,1))
    for y in range(1080):
        row = pair[y%2].copy()
        if change is not None:
            row[change[y],0] += 128
        encoded.extend(compressor.compress(b'\0'+row.tobytes()))
    encoded.extend(compressor.flush())
    png = cost.probe.envelope(cost.probe.fixed(), bytes(encoded))
    check(len(png) <= 512*1024)
    return png


def _variant(root, change):
    folder = Path(root)
    png = _synthetic(change)
    return cost.build(folder, data=png)


def _controls(root, original, keep, hidden, mask, all_bits):
    """Counterfactual pairs use the same reducer, dimensions, masks and envelope."""
    baseline = cost.reduce(original,mask)
    clean = _finish(baseline,hidden)
    screen_only = keep & hidden.repeat(2,axis=0).repeat(2,axis=1)
    check(np.any(screen_only) and np.any(~keep))
    with TemporaryDirectory(dir=root) as tmp:
        changed = _variant(tmp, ~keep)
        safe = cost.reduce(changed,mask)
        check(_pixels(safe,baseline) == 0 and _pixels(_finish(safe,hidden),clean) == 0)
        # A screen-only mask after naïve averaging retains some hidden native colours.
        source_leak = _pixels(_finish(cost.reduce(changed,all_bits),hidden),
                              _finish(cost.reduce(original,all_bits),hidden))
        check(source_leak > 0)
    with TemporaryDirectory(dir=root) as tmp:
        changed = _variant(tmp, screen_only)
        source = cost.reduce(changed,mask)
        screen_leak = _pixels(source,baseline)
        check(screen_leak == int((hidden & (mask != 0)).sum()) > 0)
        check(_pixels(_finish(source,hidden),clean) == 0)
    return dict(nativeChanged=int((~keep).sum()), screenChanged=int(screen_only.sum()),
                nativeFinalDiff=0, screenFinalDiff=0, omitNativeDiff=source_leak,
                omitScreenDiff=screen_leak)


def surfaces(one, two, binary, *, foreground=None, verify_masks=None):
    """DPR2 as a native visibility hypothesis, independent DPR1 final clipping."""
    parts = cost.fg.derivative()
    raw = cost.fg.fg.pack(parts) if foreground is None else foreground
    positions = (1,4)
    keep, hidden = {}, {}
    for pos in positions:
        hidden[pos] = cost.capture(one,parts,raw,pos,1)['all'] == 255
        keep[pos] = cost.capture(two,parts,raw,pos,2)['all'] != 255

    all_bits = np.full((540,960),15,np.uint8)
    base = cost.reduce(binary,all_bits)
    masks = {p:_bits(keep[p]) for p in positions}
    if verify_masks is not None:
        verify_masks(masks,hidden)
    actual = {p:cost.reduce(binary,masks[p]) for p in positions}
    visible = np.ones((2,960,2),bool)
    rows = _rows(cost.probe.fixed())
    count = 0
    for y, pair in enumerate(zip(rows, rows, strict=True)):
        block = np.stack(pair)
        check(np.array_equal(base[y],_average(block,visible)))
        for pos in positions:
            selected = keep[pos][2*y:2*y+2].reshape(2,960,2)
            check(np.array_equal(actual[pos][y],_average(block,selected)))
        count += 1
    check(count == 540)
    masked, report = {}, {}
    with TemporaryDirectory(dir=Path(binary).parent) as tmp:
        original = _variant(tmp,None)
        for pos in positions:
            plane = _finish(actual[pos], hidden[pos])
            clear = (masks[pos] == 0) | hidden[pos]
            check(not plane[clear].any() and (plane[~clear,3] == 255).all())
            check(np.array_equal(plane[~clear],actual[pos][~clear]))
            masked[pos] = plane
            report[pos] = dict(referenceDiff=0, transparent=int(clear.sum()),
                               visible=int((~clear).sum()), partial=int(((masks[pos]>0)&(masks[pos]<15)).sum()),
                               **_controls(tmp,original,keep[pos],hidden[pos],masks[pos],all_bits))
    check(_pixels(masked[1],masked[4]) > 0)
    return base, masked, report
