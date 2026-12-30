"""Linux offline diagnostic. Only the two approved A23 surfaces, no Reader."""
import hashlib
import io
import json
import os
from pathlib import Path
import resource
import subprocess as sp
import sys
import tempfile
import xml.etree.ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DOC = '6958335b7f7bbe1d963f59c4c208ec8bb079ab65265f1ba8f1feb2cde1511ae9'
JPEG = '058f9ada8d551b9b665618a054e33b1a5984138da455f8246a2347a6a1ccafd3'
PRIMARY = 'e42dbdd26b22d7b489d6f09bdc2758afae2f96f3d40fc560160e3a0c30ecbe5c'
AUX = 'd9ccaeaf7b3f702c70a16ab33955f95f24788398a16f88ec12be90115ae1725f'
MIB = 1 << 20
B = MIB // 2
CASES = {'A': (750, 1000), 'B': (431, 574)}


def check(ok):
    if not ok:
        raise ValueError('A23 contract mismatch')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def admit(part):
    check(len(part) == 369711 and sha(part) == JPEG)
    check(part[:2] == b'\xff\xd8' and part[-2:] == b'\xff\xd9')
    check(part[1648:1667].hex() == 'ffc000110807d005dc03012200021101031101')
    check(part[1934:1948].hex() == 'ffda000c03010002110311003f00')


def fixed_part(path):
    with open(path, 'rb') as stream:
        raw = stream.read(398998)
    check(len(raw) == 398997 and sha(raw) == DOC)
    with ZipFile(io.BytesIO(raw)) as z:
        part = z.read('ppt/media/image1.jpeg')
        rel = ET.fromstring(z.read('ppt/slides/_rels/slide5.xml.rels'))
        check([r.get('Target') for r in rel if r.get('Id') == 'rId2']
              == ['../media/image1.jpeg'])
        slide = ET.fromstring(z.read('ppt/slides/slide5.xml'))
        pic, = slide.findall('./{*}cSld/{*}spTree/{*}pic')
        check(pic.find('./{*}blipFill/{*}blip').get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed') == 'rId2')
        ext = pic.find('./{*}spPr/{*}xfrm/{*}ext')
        check(tuple((int(ext.get(k))+9524)//9525 for k in ('cx','cy')) == CASES['B'])
    admit(part)
    for invalid in (part[:-1], part[:-1] + b'\x00'):
        try:
            admit(invalid)
        except ValueError:
            continue
        raise ValueError('bad pin accepted')
    return part


def inspect_index(part):
    # Cross-check the pinned APP2 MP Index only. No second-image decode.
    import struct
    check(part[1848:1856] == b'MPF\0MM\0*')
    tiff = part[1852:1934]
    check(struct.unpack_from('>IH', tiff, 4) == (8,3))
    check(struct.unpack_from('>HHII', tiff, 22) == (0xb001,4,1,2))
    check(struct.unpack_from('>HHII', tiff, 34) == (0xb002,7,32,50))
    first, offset = struct.unpack_from('>II', tiff, 54)
    second, relative = struct.unpack_from('>II', tiff, 70)
    check(offset == 0 and first == 1852+relative == 368020)
    check(first+second == len(part) and part[first-2:first+2] == b'\xff\xd9\xff\xd8')
    check(part[368865:368878].hex() == 'ffc0000b08017701f401011100')
    return dict(first_bytes=first, second_bytes=second, secondary_sof=[500,375,1])


def primary_index(part):
    # Diagnostic metadata for this exact part only, never a general MPF parser.
    admit(part)
    index = inspect_index(part)
    end = index['first_bytes']
    check(sha(part[:end]) == PRIMARY and sha(part[end:]) == AUX)
    check(b'Item:Semantic="Primary"' in part[:1000])
    check(b'Item:Semantic="GainMap"' in part[:1000] and b'Item:Length="1691"' in part[:1000])
    check(b'hdrgm:BaseRenditionIsHDR="False"' in part[end:])
    return dict(**index, primary_sha256=PRIMARY, gain_map_sha256=AUX)


def build(tmp, part):
    # Offline, locked graph in a fresh directory. Never embed the photo in Cargo's cache.
    cmd = ['cargo','build','--locked','--offline','--manifest-path','src/rebuild/Cargo.toml',
           '--target-dir',str(tmp/'build'),'--lib','--message-format=json']
    libs = {}
    for line in sp.check_output(cmd, timeout=180).splitlines():
        obj = json.loads(line)
        if obj['reason'] == 'compiler-artifact':
            for path in obj['filenames']:
                if path.endswith('.rlib'):
                    libs[obj['target']['name']] = Path(path)
    sp.run(['node_modules/.bin/tsc','--target','es2022','--module','es2022','--strict',
            '--lib','es2022,dom','--outDir',tmp,'web/rebuild/view.ts'],check=True,timeout=60)
    view = (tmp/'view.js').rename(tmp/'view.mjs')
    binary = tmp/'probe'
    payload = tmp/'pinned'
    payload.write_bytes(part)
    admit(payload.read_bytes())
    sp.run(['rustc','--edition=2021','-O','-C','overflow-checks=yes',
            '-L',f'dependency={libs["png"].parent}','--extern',f'png={libs["png"]}',
            '--extern',f'jpeg_decoder={libs["jpeg_decoder"]}', HERE/'a23_jpeg_probe.rs',
            '-o',binary], env=dict(os.environ, A28_PINNED_PART=str(payload)),
           check=True, timeout=60)
    payload.unlink()
    return binary, view


def limited(cmd, data, cap, output, fail=False, allow_eoi_stop=False):
    # Fixed single-process workers. Bound stdout before receiving it. Drop a
    # failed process's entire anonymous file, even on a partial write.
    args = ['prlimit',f'--as={cap*MIB}','--cpu=10','--core=0',f'--fsize={output}','--',*cmd]
    with os.fdopen(os.memfd_create('a23'), 'w+b') as out:
        p = sp.run(args, input=data, stdout=out, stderr=sp.DEVNULL, timeout=15,
                   env={'PATH':os.environ['PATH'], 'MALLOC_ARENA_MAX':'1'})
        if fail:
            check(p.returncode == 1 and out.tell() == 0)
            return
        if allow_eoi_stop and p.returncode == 3:
            check(out.tell() == 0)
            return None
        p.check_returncode()
        out.seek(0)
        result = out.read(output+1)
        check(0 < len(result) <= output)
        return result


def png_ok(n):
    return 0 < n <= B


def diagnose(tmp, part, primary=False):
    index = primary_index(part) if primary else None
    binary, view = build(tmp, part)
    resource.setrlimit(resource.RLIMIT_AS, (256*MIB,resource.getrlimit(resource.RLIMIT_AS)[1]))
    node = ['node','--jitless','--max-old-space-size=64',HERE/'a23_jpeg_probe.mjs',view]
    check(png_ok(B) and not png_ok(B+1))
    limited([*node,'A'], b'bad', 512, 4096, fail=True)
    controls = json.loads(limited([*node,'controls'], b'', 512, 4096))
    check(controls['normal'] == controls['recovered'])
    report = dict(document=DOC, jpeg=JPEG, controls=controls, view_js=sha(view.read_bytes()),
                  pins_rejected=2, short_input_rejected=True, png_boundary=[png_ok(B),png_ok(B+1)])
    if primary:
        # Prove that the unchanged whole-part gate still stops without pixels.
        check(limited([binary,'A'], b'', 64, 3000008, allow_eoi_stop=True) is None)
        report.update(mpf=index, whole_part_stop=True, scope='fixed SDR primary only')
    for case,(w,h) in CASES.items():
        charge = 750000 + (w*h if case == 'B' else 0)
        check(1500*2000 <= 4*MIB and len(part) <= B and charge <= MIB)
        size = w*h*4 + 8
        raw = limited([binary,case] + (['--primary'] if primary else []),
                      b'', 64, size, allow_eoi_stop=not primary)
        if raw is None:
            check(case == 'A')
            report.update(stop='trailing-after-first-eoi', mpf=inspect_index(part),
                          A=None, B=None, decoded=0, output_bytes=0)
            break
        check(len(raw) == size)
        n = int.from_bytes(raw[:8],'little')
        pixels = memoryview(raw)[8:]
        check(n > 0 and pixels[3::4].tobytes() == b'\xff'*(w*h))
        counts = json.loads(limited([*node,case], pixels, 512, 4096))
        check(sha(pixels) == counts['sha256'])
        check(counts['accepted'] == (counts['runs'] <= 32768 and counts['colors'] <= 4096))
        report[case] = dict(width=w,height=h,charge=charge,png_bytes=n,png_ok=png_ok(n),
                            paths=counts, fits=png_ok(n) and counts['accepted'])
        del pixels, raw
    return report


if __name__ == '__main__':
    os.chdir(ROOT)
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))
    check(len(sys.argv) == 2 or sys.argv[2:] == ['--primary'])
    check(resource.getrlimit(resource.RLIMIT_AS)[0] in (-1,) or resource.getrlimit(resource.RLIMIT_AS)[0] >= 512*MIB)
    part = fixed_part(sys.argv[1])
    with tempfile.TemporaryDirectory(dir=ROOT/'target') as directory:
        report = diagnose(Path(directory), part, primary=len(sys.argv) == 3)
    print(json.dumps(report, sort_keys=True))
