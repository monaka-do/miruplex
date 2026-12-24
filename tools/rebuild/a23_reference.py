"""Offline only. python tools/rebuild/a23_reference.py A23-original.pdf > /tmp/mobile.json
Requires PyMuPDF 1.26.6. No engine output or document text in the reference.
"""
import sys
import json
from pathlib import Path
from hashlib import sha256

import fitz
from PIL import Image, ImageFilter

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tests/rebuild'))
from a23_pdf import PDF, arrow_direction, line_hash, mask, shadow

# PDF paint sequence numbers in spTree order. A cube and a can have several faces.
SHAPES = [
    {0:[1],1:[2],2:[5]},
    {1:[3],3:[7],5:[11],7:[15],9:[18],10:[19],11:[20],12:[21]},
    {1:[2],4:[5],7:[8],10:[13],13:[16],15:[20],16:[21]},
    {2*i+1:a for i,a in enumerate([[2],[5],[8],[11],[14],[17],[20],[23],[26],[29,30,31],[34,35],[38]])}
]


def region(img, drawing):
    # Keep thresholded contour observations, not a bitmap or vector copy.
    rect = (drawing['rect'] * fitz.Matrix(4/3,4/3)).irect
    rect += (-9,-9,9,9)
    rect &= fitz.IRect(0,0,960,720)
    rgb = [round(v*255) for v in drawing['fill']]
    if drawing['fill_opacity']<1:
        rgb = list(img.getpixel((860,600)))
    m = mask(img.crop(tuple(rect)),rgb)
    x0,y0,x1,y1 = box = m.getbbox()
    edge = set()
    for vertical in (False,True):
        a = m.transpose(Image.Transpose.TRANSPOSE) if vertical else m
        for y in range(0,a.height,max(1,a.height//18)):
            line = a.crop((0,y,a.width,y+1)).tobytes()
            for x,v in enumerate(line):
                if v and (x==0 or x==len(line)-1 or not line[x-1] or not line[x+1]):
                    edge.add((y,x) if vertical else (x,y))
    full = m.filter(ImageFilter.MinFilter(7))
    any_near = m.filter(ImageFilter.MaxFilter(7))
    core = []
    for y in range(y0,y1,max(1,(y1-y0)//10)):
        for x in range(x0,x1,max(1,(x1-x0)//10)):
            if full.getpixel((x,y)) or not any_near.getpixel((x,y)):
                core.append([x,y,bool(full.getpixel((x,y)))])
    assert edge and box
    return dict(crop=list(rect),rgb=rgb,box=box,edge=sorted(edge),core=core)


def extract(data):
    assert sha256(data).hexdigest()==PDF and fitz.VersionBind=='1.26.6'
    doc = fitz.open(stream=data,filetype='pdf')
    assert len(doc)==4
    pages = []
    for i,p in enumerate(doc):
        assert tuple(p.rect)==(0,0,720,540)
        draws = {a['seqno']:a for a in p.get_drawings()}
        lines = [l for b in p.get_text('dict')['blocks'] for l in b.get('lines',[])]
        # Work only on an in-memory copy; remove text so glyphs do not occlude fills.
        p.add_redact_annot(p.rect,fill=False)
        p.apply_redactions(images=0,graphics=0)
        pm = p.get_pixmap(matrix=fitz.Matrix(4/3,4/3))
        img = Image.frombytes('RGB',(960,720),pm.samples)
        items = []
        for j in range([5,17,17,25][i]):
            if j in SHAPES[i]:
                row = dict(regions=[region(img,draws[k]) for k in SHAPES[i][j]])
                if i==1 and j>=9:
                    line = row['regions'][0]
                    row['direction'] = arrow_direction(mask(img.crop(line['crop']),line['rgb']))
                    assert row['direction']==['up','right','down','left'][j-9]
                if i==1 and j<9:
                    x,y,r,b = [round(v*4/3) for v in draws[SHAPES[i][j][0]]['rect']]
                    rays = [[r,(y+b)//2+12,1,0],[(x+r)//2+12,b,0,1]]
                    row['shadow'] = [[ray,shadow(img,*ray)] for ray in rays]
            else:
                row = dict(lines=[])
                for _ in range(2 if (i,j)==(2,14) else 1):
                    line = lines.pop(0)
                    spans = line['spans']
                    text = ''.join(s['text'] for s in spans)
                    color, = {s['color'] for s in spans}
                    row['lines'].append(dict(digest=line_hash(text),box=[round(v*4/3,3) for v in line['bbox']],
                        em=round(max(s['size'] for s in spans)*4/3,3),rgb=list(color.to_bytes(3,'big'))))
            items.append(row)
        assert not lines
        pages.append(dict(background=list(img.getpixel((0,0))),items=items))
    return dict(pdf=PDF,pages=pages)


if __name__=='__main__':
    raw = Path(sys.argv[1]).read_bytes()
    result = extract(raw)
    assert result==extract(raw)
    print(json.dumps(result,separators=(',',':')))
