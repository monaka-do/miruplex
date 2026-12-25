"""Linux host-only A28 feasibility check. Fixed synthetic corpus, no product input."""
from hashlib import sha256
from io import BytesIO
import json
import math
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import zlib

from PIL import Image, ImageChops, ImageStat

from audit_stops import inputs, pinned
from load_summary import ROOT

# Ordinals and payload pins are checked *before* parsing image headers.
PINS = {
    '8042790f': (33, 93536, '625940ba4319a8b6ab085b084a9a5f5ff40d03f9c2d4697a3cb93dacbd7d6107'),
    'af4dfc3a': (29, 66194, '48428393960587969f8f884be23c5217b96abcd8188e4b54c3ee7e1967e309a4'),
}
DIMS = {'background':(960,540), 'large':(800,600), 'four':(400,300), 'photo':(794,596), 'squares':(327,327)}
TARGET = ROOT/'target/rebuild-vertical'


def check(ok):
    if not ok:
        raise ValueError('probe rejected')


def placements(z, png):
    # Use the enclosing integer pixel box, not the nearest pixel.
    def size(ext):
        return tuple(math.ceil(int(ext.get(k))/9525) for k in ('cx','cy'))
    if png:
        size_node = ET.fromstring(z.read('ppt/presentation.xml')).find('{*}sldSz')
        check(size(size_node) == DIMS['background'])
        for i in (1, 4):
            slide = ET.fromstring(z.read(f'ppt/slides/slide{i}.xml'))
            check(len(slide.findall('{*}cSld/{*}bg/{*}bgPr/{*}blipFill')) == 1)
    else:
        for i, mode, count in [(1,'photo',1), (2,'squares',4)]:
            slide = ET.fromstring(z.read(f'ppt/slides/slide{i}.xml'))
            boxes = [size(pic.find('.//{*}xfrm/{*}ext')) for pic in slide.findall('.//{*}pic')]
            check(boxes == [DIMS[mode]]*count)


def profile(b, png):
    if not png:
        # The exact baseline SOF0, interleaved scan and EOI of this pinned JFIF.
        check(b.startswith(b'\xff\xd8\xff\xe0') and b.endswith(b'\xff\xd9'))
        check(b[158:177].hex() == 'ffc000110804b0064003012200021101031101')
        check(b[609:623].hex() == 'ffda000c03010002110311003f00')
        return
    check(b[:8] == b'\x89PNG\r\n\x1a\n' and b[16:29].hex() == '00000780000004380802000000')
    pos = 8
    for kind, length in [(b'IHDR',13),(b'IDAT',65536),(b'IDAT',27931),(b'IEND',0)]:
        end = pos+8+length
        check(int.from_bytes(b[pos:pos+4],'big') == length and b[pos+4:pos+8] == kind)
        check(zlib.crc32(b[pos+4:end]) == int.from_bytes(b[end:end+4],'big'))
        pos = end+4
    check(pos == len(b))


def admit(data, png, pin):
    check(sha256(data).hexdigest() == pin)
    profile(data, png)


def invalid_cases(b, png, pin):
    for mutated in (b[:-1], b+b'x', b[:1000]+bytes([b[1000]^1])+b[1001:],
                    b[:28]+b'\1'+b[29:] if png else b[:159]+b'\xc2'+b[160:]):
        try:
            admit(mutated, png, pin)
        except ValueError:
            pass
        else:
            raise ValueError('accepted altered input')
        # Entropy damage in JPEG is rejected by the pin, not by SOF/EOI alone.
        if not png and len(mutated)==len(b) and mutated[1000]!=b[1000]:
            continue
        try:
            profile(mutated,png)
        except ValueError:
            continue
        raise ValueError('accepted altered header or container')


def build_deps():
    cmd=['cargo','build','--locked','--offline','--manifest-path','src/rebuild/Cargo.toml',
         '--target-dir',str(TARGET),'--example','office','--message-format=json']
    artifacts={}
    for line in subprocess.check_output(cmd,cwd=ROOT).splitlines():
        item=json.loads(line)
        if item['reason']=='compiler-artifact':
            for name in item['filenames']:
                if name.endswith('.rlib'):
                    artifacts[item['target']['name']]=name
    return artifacts


def decode(binary, mode, refusal=False):
    # Limit the whole process separately. Decoder API limits alone are insufficient.
    p=subprocess.run(['prlimit','--as=67108864','--cpu=10','--core=0','--',binary,mode],
                     capture_output=True,timeout=15)
    if refusal:
        check(p.returncode==3 and not p.stdout)
        return
    check(p.returncode==0)
    w,h=DIMS[mode]
    check(len(p.stdout)==w*h*3)
    return p.stdout,int(p.stderr)


def reference_png(b):
    """Independent PNG unfilter, bounded to one pair of source rows."""
    # Offsets are fixed by the exact IHDR/IDAT layout checked above.
    stream = b[41:41+65536] + b[53+65536:53+65536+27931]
    decoder = zlib.decompressobj()
    prev = bytearray(5760)
    digest = sha256()
    for y in range(1080):
        packed = decoder.decompress(stream, 5761)
        stream = decoder.unconsumed_tail
        check(len(packed) == 5761 and packed[0] <= 4)
        method, row = packed[0], bytearray(packed[1:])
        for x in range(5760):
            a = row[x-3] if x >= 3 else 0
            c = prev[x-3] if x >= 3 else 0
            up = prev[x]
            if method == 4:
                p = a + up - c
                pa, pb, pc = abs(p-a), abs(p-up), abs(p-c)
                predicted = a if pa <= min(pb, pc) else up if pb <= pc else c
            else:
                predicted = (0, a, up, (a+up)//2)[method]
            row[x] = (row[x]+predicted) % 256
        if y % 2:
            sums = [a+b for a,b in zip(row,prev,strict=True)]
            digest.update(bytes((sums[x]+sums[x+3]+2)//4 for x in range(5760) if x%6<3))
        prev = row
    check(not decoder.decompress(stream, 1) and decoder.eof and not decoder.unused_data)
    return digest.hexdigest()


def run():
    deps=build_deps()
    results={}
    docs=pinned(inputs())
    with TemporaryDirectory(dir=ROOT/'target') as tmp:
        part=Path(tmp)/'part'
        binary=Path(tmp)/'trial'
        for prefix,(index,length,pin) in PINS.items():
            raw,=[v for h,v in docs.items() if h.startswith(prefix)]
            png = index == 33
            with ZipFile(BytesIO(raw)) as z:
                placements(z, png)
                entries=z.infolist()[index-1:index+1]
                check(len(entries)==2 and all(e.file_size==length for e in entries))
                b=z.read(entries[0])
                check(z.read(entries[1]) == b)
            admit(b, png, pin)
            invalid_cases(b,png,pin)
            part.write_bytes(b)
            cmd=['rustc','--edition=2021',str(Path(__file__).with_suffix('.rs')),
                 '-L',f'dependency={TARGET}/debug/deps','-o',str(binary)]
            for lib in ('png','jpeg_decoder'):
                cmd.extend(['--extern',lib+'='+deps[lib]])
            subprocess.run(cmd,env=dict(os.environ,A28_PINNED_PART=str(part)),check=True)
            if not png:
                decode(binary,'over',True)
            for mode in (['background'] if png else ['large','four','photo','squares']):
                pixels,peak=decode(binary,mode)
                for _ in range(2):
                    more,kb=decode(binary,mode)
                    check(more==pixels)
                    peak=max(peak,kb)
                planes = 4 if mode in ('four', 'squares') else 1
                raster = math.prod(DIMS[mode])
                intermediate = dict(photo=800*600, squares=400*300).get(mode, 0)
                charged = (intermediate + raster)*planes
                check(charged <= 1 << 20)
                result = dict(rgb_sha256=sha256(pixels).hexdigest(), peak_kib=peak,
                              dimensions=DIMS[mode], copies=planes, charged_pixels=charged)
                if png:
                    check(reference_png(b)==result['rgb_sha256'])
                else:
                    # Independent reduced IDCT via libjpeg. Never request a full plane.
                    with Image.open(BytesIO(b)) as ref:
                        ref.draft('RGB',(800,600))
                        check(ref.size==(800,600) and ref.mode=='RGB')
                        resized = ref.resize(DIMS[mode],Image.Resampling.BILINEAR)
                        other=Image.frombytes('RGB',DIMS[mode],pixels)
                        diff=ImageStat.Stat(ImageChops.difference(resized,other))
                        result['mae']=sum(diff.mean)/3
                        result['peak_error']=max(hi for _,hi in diff.extrema)
                        result['rmse']=math.sqrt(sum(v*v for v in diff.rms)/3)
                results[mode]=result
    print(json.dumps(results,indent=2))


if __name__=='__main__':
    run()
