"""A28-20. Placement-only, fixed synthetic inputs. No image bytes leave the test."""
from dataclasses import dataclass, replace
from io import BytesIO
import json
from math import cos, radians, sin
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import numpy as np

from a2819 import verify_xml
from a28_raster_probe import PINS, check, inputs, pinned

EMU = 9525
FULL = 100000
BAND = 16


@dataclass(frozen=True)
class Layer:
    tag: int
    x: int
    y: int
    w: int
    h: int
    rotation: int = 0
    ellipse: bool = False
    crop: tuple = (0, 0, 0, 0)
    opacity: int = FULL


def scenes():
    for key, raw in pinned(inputs()).items():
        if key[:8] not in PINS:
            continue
        png = key.startswith('8042790f')
        with ZipFile(BytesIO(raw)) as z:
            verify_xml(z, png)
            size = ET.fromstring(z.read('ppt/presentation.xml')).find('{*}sldSz')
            w, h = (int(size.get(a)) for a in ('cx', 'cy'))
            for page in ([1, 4] if png else [2]):
                slide = ET.fromstring(z.read(f'ppt/slides/slide{page}.xml'))
                # Keep the image/paint planes in XML order; omit text and outlines.
                layers = [Layer(1, 0, 0, w, h)] if png else []
                for shape in slide.find('.//{*}spTree'):
                    solid = shape.find('{*}spPr/{*}solidFill')
                    picture = shape.tag.endswith('}pic')
                    if solid is None and not picture:
                        continue
                    xfrm = shape.find('{*}spPr/{*}xfrm')
                    off, ext = xfrm.find('{*}off'), xfrm.find('{*}ext')
                    geom = shape.find('{*}spPr/{*}prstGeom').get('prst')
                    check(geom in ('rect', 'ellipse'))
                    crop = (0, 0, 0, 0)
                    opacity = FULL
                    if picture:
                        src = shape.find('{*}blipFill/{*}srcRect')
                        crop = tuple(int(src.get(a)) for a in 'ltrb')
                    else:
                        alpha = solid.find('.//{*}alpha')
                        if alpha is not None:
                            opacity = int(alpha.get('val'))
                    layers.append(Layer(len(layers)+1, int(off.get('x')), int(off.get('y')),
                                        int(ext.get('cx')), int(ext.get('cy')),
                                        int(xfrm.get('rot', '0')), geom == 'ellipse', crop, opacity))
                check(len(layers) == (2 if png else 8))
                if png:
                    check(layers[1].opacity == (15000 if page == 1 else 50000))
                yield f'{key[:8]}-{page}', w, h, layers

    # Move a rotated picture partly off the left edge. Cover a portion of its
    # on-screen area with an opaque foreground and another with a translucent one.
    yield 'edges', 100*EMU, 80*EMU, [
        Layer(1, -10*EMU, 7*EMU, 80*EMU, 60*EMU, 480000),
        Layer(2, 12*EMU, 24*EMU, 24*EMU, 40*EMU),
        Layer(3, 38*EMU, 24*EMU, 22*EMU, 40*EMU, opacity=50000),
    ]


def inverse(layer, x, y):
    # Slide pixel centres in EMU -> local coordinates. Positive rotation is
    # clockwise in a frame whose y axis points down.
    theta = radians(layer.rotation / 60000)
    dx, dy = x-layer.x-layer.w/2, y-layer.y-layer.h/2
    u = 0.5 + (dx*cos(theta) + dy*sin(theta))/layer.w
    v = 0.5 + (dy*cos(theta) - dx*sin(theta))/layer.h
    a, b, c, d = (n/FULL for n in layer.crop)
    sx, sy = a + u*(1-a-c), b + v*(1-b-d)
    mask = ((u>=0) & (u<1) & (v>=0) & (v<1)
            & (sx>=0) & (sx<1) & (sy>=0) & (sy<1))
    if layer.ellipse:
        mask &= (u-.5)**2 + (v-.5)**2 <= .25
    return mask


def oracle(layer, x, y):
    # Independent forward transform. Build corners of the source-clipped box
    # and intersect its four directed half-planes. Only the pinned offsets,
    # the pinned angle and the unrotated ellipse are part of this oracle.
    if layer.ellipse:
        check(not layer.rotation and not any(layer.crop))
        dx = (2*(x-layer.x)-layer.w).astype(np.float64)
        dy = (2*(y-layer.y)-layer.h).astype(np.float64)
        return dx**2*layer.h**2 + dy**2*layer.w**2 <= (float(layer.w)*layer.h)**2
    check(layer.rotation in (0, 480000))
    s, c = (0.13917310096006544, 0.9902680687415704) if layer.rotation else (0., 1.)
    check(layer.crop in ((0, 0, 0, 0), (14706, 8824, -14706, -8824)))
    w, h = (layer.w*85294/FULL, layer.h*91176/FULL) if layer.crop[0] else (layer.w, layer.h)

    def corner(u, v):
        dx, dy = u-layer.w/2, v-layer.h/2
        return (layer.x+layer.w/2+c*dx-s*dy, layer.y+layer.h/2+s*dx+c*dy)

    vertices = [corner(0,0), corner(w,0), corner(w,h), corner(0,h)]
    mask = np.ones((len(y), x.size), dtype=bool)
    for i, (ax,ay) in enumerate(vertices):
        bx,by = vertices[(i+1)%4]
        side = (bx-ax)*(y-ay) - (by-ay)*(x-ax)
        mask &= side > 0 if i in (1,2) else side >= 0
    return mask


def project(layers, x, y, clip, masks, mutate):
    """RGBA fields encode a per-layer synthetic pixel at a slide sample."""
    covered = ~clip
    out = {}
    for layer in reversed(layers):
        keep = inverse(layer,x,y) & ~covered
        if layer.opacity == FULL:
            covered |= keep
        # Independent oracle marks which input samples may be changed.
        surface = np.empty((*clip.shape,4), dtype=np.uint8)
        surface[:,:,0] = (x//EMU + 7*layer.tag) % 256
        surface[:,:,1] = (y//EMU + 3*layer.tag) % 256
        surface[:,:,2] = layer.tag
        surface[:,:,3] = (255*layer.opacity + FULL//2)//FULL
        if mutate:
            surface[~masks[layer.tag],:3] ^= 255
        surface[~keep] = 0
        out[layer.tag] = surface
    return out


def count(mask):
    # NumPy versions differ in the scalar type returned by count_nonzero.
    return int(np.count_nonzero(mask))


def inspect(name, w, h, layers):
    width, height = ((v+EMU-1)//EMU for v in (w,h))
    check(0 < width*height <= 1048576 and 0 < len(layers) <= 32)
    pad = 20 if name == 'edges' else 0
    x = (np.arange(-pad,width+pad)[None,:]+.5)*EMU
    # Independent whole-index bounds from the pinned slide extents, using
    # pixel centres (793.92 x 1122.24 px has no centre in row 1122).
    cols, rows = {'edges': (100, 80), 'af4dfc3a-2': (794, 1122),
                  '8042790f-1': (960, 540), '8042790f-4': (960, 540)}[name]
    column = np.arange(x.size)[None,:] - pad
    overflow = 0
    visible = dict.fromkeys(range(1,len(layers)+1), 0)
    differences = offscreen = leaked = changed = overlap = occluded = no_turn = 0
    for row in range(-pad,height+pad,BAND):
        y = (np.arange(row,min(row+BAND,height+pad))[:,None]+.5)*EMU
        clip = (x>=0) & (x<w) & (y>=0) & (y<h)
        index = row + np.arange(len(y))[:,None]
        bounds = (column>=0) & (column<cols) & (index>=0) & (index<rows)
        check(np.array_equal(clip, bounds))
        masks = {}
        # Oracle inserts each new paint in XML order, overwriting all lower
        # masks wherever the new one is opaque.
        for layer in layers:
            footprint = oracle(layer,x,y)
            offscreen += count(footprint & ~bounds)
            if layer.rotation:
                flat = inverse(replace(layer,rotation=0),x,y)
                no_turn += count((flat != footprint) & bounds)
            box = footprint & bounds
            if layer.opacity == FULL:
                for prev in masks.values():
                    occluded += count(prev & box)
                    prev[box] = False
            masks[layer.tag] = box
        a = project(layers,x,y,clip,masks,False)
        b = project(layers,x,y,clip,masks,True)
        swapped = project(list(reversed(layers)),x,y,clip,masks,False)
        if name == 'edges':
            # Inject one extra column at the left edge in the candidate only.
            wider = (x>=-EMU) & (x<w) & (y>=0) & (y<h)
            faulty = project(layers,x,y,wider,masks,False)
            for tag, expected in masks.items():
                overflow += count((faulty[tag][:,:,3] > 0) != expected)
        for tag, m in masks.items():
            visible[tag] += count(m)
            alpha = (255*layers[tag-1].opacity + 50000)//100000
            differences += count(a[tag][:,:,3] != m*alpha)
            changed += count(np.any(a[tag] != b[tag],axis=2))
            leaked += count(np.any(a[tag][~m,:3],axis=1))
            overlap += count(a[tag][:,:,3] != swapped[tag][:,:,3])
    check(not (differences or changed or leaked))
    check(all(v > 0 for v in visible.values()))
    check(overlap > 0)
    if name.startswith('8042790f'):
        check(visible[1] == width*height)
    else:
        check(no_turn > 0 and occluded > 0)
    if name == 'edges':
        check(offscreen > 0 and overflow > 0)
    return dict(visible=visible, clipped=offscreen, orderMaskChanges=overlap,
                occluded=occluded, rotationControl=no_turn, overflowControl=overflow,
                geometryDiff=differences, hiddenRGB=leaked, mutationDiff=changed)


if __name__ == '__main__':
    report = {name:inspect(name,w,h,layers) for name,w,h,layers in scenes()}
    check(len(report)==4)
    print(json.dumps(report,indent=2))
