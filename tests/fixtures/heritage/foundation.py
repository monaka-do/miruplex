"""H1 独立対照。ルートから python3 -B evidence/heritage/foundation.py [XSD親ディレクトリ]"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

from lxml import etree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / d) for d in ('tools/rebuild', 'docs/rebuild')]
import contracts
from inheritance import S, L, M, T, CT, MR, PROFILES, document
from verify import CARGO, build, ensure, pack

NAMES = {S: ('Slide', 'p', 'sld'), L: ('Layout', 'p', 'sldLayout'),
         M: ('Master', 'p', 'sldMaster'), T: ('Theme', 'a', 'theme')}
P = 'ppt/presentation.xml'
PR = 'ppt/_rels/presentation.xml.rels'
SR = 'ppt/slides/_rels/slide1.xml.rels'
LR = 'ppt/slideLayouts/_rels/slideLayout1.xml.rels'
IDS = 'id="2147483649" r:id="rId1"'
BINS = CARGO / 'debug'


def edit(value, old, new):
    ensure(old in value and old != new, old)
    return value.replace(old, new, 1)


def fragment(value, name):
    return re.search(f'<{name}(?: [^>]*)?>.*?</{name}>', value).group()


def parts(profile):
    """本体で扱わない有効な拡張はラベルで明示し、対象範囲の差分と分ける。"""
    base = document(profile)
    other = document(next(p for p in PROFILES if p != profile))
    for path, (role, ns, root) in NAMES.items():
        yield path, 'valid', base[path]
        yield path, 'other-profile', other[path]
        for alt in NAMES:
            if path != alt:
                yield path, 'swap-' + NAMES[alt][0], base[alt]

    for path in (S, L, M):
        value = document(profile, smap={}, lmap={})[path]
        yield path, 'explicit', value
        if path != M:
            mapping = fragment(value, 'p:clrMapOvr')
            master = '<a:masterClrMapping/>'
            for label, new in [('missing-child', ''), ('master', master),
                               ('both', master + mapping.removeprefix('<p:clrMapOvr>').removesuffix('</p:clrMapOvr>')), ('twice-master', master * 2)]:
                yield path, label, edit(value, mapping, f'<p:clrMapOvr>{new}</p:clrMapOvr>')
        else:
            mapping = re.search('<p:clrMap [^>]*/>', value).group()
            yield path, 'missing-map', edit(value, mapping, '')
        yield path, 'duplicate-map', edit(value, mapping, mapping * 2)
        yield path, 'wrong-order', edit(value, mapping, '').replace('<p:cSld>', mapping + '<p:cSld>')
        for key in 'bg1 tx1 bg2 tx2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink'.split():
            attr = re.search(f' {key}="[^"]*"', mapping).group()
            yield path, 'missing-' + key, edit(value, attr, '')
        for key in ('bg1', 'tx1', 'phClr', 'accent6', 'folHlink', ' dk1 ', 'accent7', 'ACCENT1'):
            yield path, 'index-' + key, edit(value, 'bg1="lt1"', f'bg1="{key}"')

    m = base[M]
    for key in ('bg1', 'tx2', 'phClr', 'dk1', 'accent6', 'folHlink', ' accent2 ', 'accent7', 'TX1'):
        yield M, 'scheme-' + key, edit(m, 'val="accent1"', f'val="{key}"')
    for label, ids in [('no-id', 'r:id="rId1"'), ('no-rid', 'id="2147483649"'),
                       ('rid-first', 'r:id="rId1" id="2147483649"'),
                       ('wrong-qualified-id', 'id="2147483649" p:id="rId1"'),
                       ('blank-rid', 'r:id=""'), ('text-id', 'id="rId1" r:id="2147483649"')]:
        yield M, label, edit(m, IDS, ids)
    for key in ('2147483647', '2147483648', '4294967295', '4294967296', ' +02147483649 '):
        yield M, 'number-' + key, edit(m, '2147483649', key)
    yield M, 'no-list', edit(m, fragment(m, 'p:sldLayoutIdLst'), '')
    yield M, 'alias', m.replace('r:id=', 'q:id=').replace('xmlns:r=', 'xmlns:q=')
    for ns in ('a', 'r'):
        uri = re.search(f'xmlns:{ns}="[^"]+"', other[M]).group()
        yield M, 'mixed-' + ns, re.sub(f'xmlns:{ns}="[^"]+"', uri, m)
    yield M, 'unsupported/transform', edit(m, 'val="accent1"/>',
                                            'val="accent1"><a:shade val="25%"/></a:schemeClr>'
                                            if profile == 'Strict' else
                                            'val="accent1"><a:shade val="25000"/></a:schemeClr>')

    for child in ('ln', 'effectLst'):
        yield M, 'unsupported/' + child, edit(m, '</p:spPr>', f'<a:{child}/></p:spPr>')
    t = base[T]
    yield T, 'unsupported/ln-width', edit(t, '<a:ln/>', '<a:ln w="1"/>')
    yield T, 'unsupported/font', edit(t, '<a:ea ', '<a:ea charset="1" ')
    yield T, 'unsupported/style-color', edit(t, '<a:noFill/>', '<a:solidFill/>')
    yield T, 'unsupported/theme-scheme', edit(t, '<a:srgbClr val="111111"/>', '<a:schemeClr val="accent1"/>')
    for item in ('themeElements', 'clrScheme', 'fontScheme', 'fmtScheme', 'majorFont', 'minorFont'):
        yield T, 'missing-' + item, edit(t, fragment(t, 'a:' + item), '')
    for item in ('Synthetic', 'Colors', 'Fonts', 'Styles'):
        yield T, 'missing-name-' + item, edit(t, f' name="{item}"', '')
    for item in ('latin', 'ea', 'cs'):
        font = re.search(f'<a:{item} [^>]*/>', t).group()
        yield T, 'missing-' + item, edit(t, font, '')
        yield T, 'missing-typeface-' + item, edit(t, font, f'<a:{item}/>')
    slots = 'dk1 lt1 dk2 lt2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink'.split()
    for left, right in zip(slots, slots[1:]):
        a, b = (fragment(t, 'a:' + slot) for slot in (left, right))
        yield T, 'swap-after-' + left, edit(t, a+b, b+a)
    for rgb in ('Ab10ef', '00FF', '00000G', '00000000'):
        yield T, 'rgb-' + rgb, edit(t, 'val="111111"', f'val="{rgb}"')
    color = '<a:srgbClr val="111111"/>'
    yield T, 'two-colors', edit(t, color, color * 2)
    yield T, 'empty-color', edit(t, color, '')
    yield T, 'unsupported/system', edit(t, color, '<a:sysClr val="windowText"/>')
    yield T, 'empty-effect', edit(t, '<a:effectLst/>', '')
    for name, item in [('fill', '<a:noFill/>'), ('ln', '<a:ln/>'),
                       ('effect', '<a:effectStyle><a:effectLst/></a:effectStyle>'),
                       ('bgFill', '<a:noFill/>')]:
        tag = f'<a:{name}StyleLst>'
        for count in (2, 4):
            yield T, name + str(count), edit(t, tag + item*3, tag + item*count)


def structure_cases(profile, schema):
    for path, label, xml in parts(profile):
        role, prefix, local = NAMES[path]
        root = ET.fromstring(xml.encode(), ET.XMLParser(no_network=True, resolve_entities=False))
        valid = schema.validate(root)
        uri = contracts.VOCAB[profile].format(contracts.NAMES[prefix])
        role_ok = root.tag == f'{{{uri}}}{local}'
        if label.startswith('unsupported/'):
            ensure(valid and role_ok, (profile, label, schema.error_log.last_error))
            expected = 'unsupported'
        else:
            expected = 'ok' if valid and role_ok else 'invalid'
        yield role, label, xml.encode(), expected


def packages(profile):
    """OPC の正常系はパッケージから取り出した4部品を元のバイト列と照合。"""
    d = document(profile)
    no_theme = document(profile, theme=False)
    yield 'basic', d, d
    yield 'no-theme', no_theme, no_theme
    # 部品名をディレクトリごと入れ替え、関係ファイルの所有者も移す。
    rename = {S:L, L:S, M:T, T:M}
    def swap(text):
        return re.sub('|'.join(map(re.escape, rename)), lambda m: rename[m[0]], text)
    def rels(path):
        folder, name = path.rsplit('/', 1)
        return f'{folder}/_rels/{name}.rels'
    swapped = {**d, CT:swap(d[CT])}
    for src, dest in rename.items():
        swapped[dest] = d[src]
        swapped.pop(rels(src), None)
    for owner, paths in [(P, [S, M]), (S, [L]), (L, [M]), (M, [L, T])]:
        body = d[rels(owner)]
        for path in paths:
            old = ('' if owner == P else '../') + path.removeprefix('ppt/')
            body = edit(body, f'Target="{old}"', f'Target="/{rename[path]}"')
        swapped[rels(rename.get(owner, owner))] = body
    yield 'swap-reverse-order', dict(reversed(swapped.items())), d
    def change(key, old, new):
        return {**d, key: edit(d[key], old, new)}
    for label, ids in [('rid-first', 'r:id="rId1" id="2147483649"'),
                       ('missing-id', 'r:id="rId1"'),
                       ('normalized-id', 'id=" +02147483649 " r:id="rId1"'),
                       ('min-id', 'id="2147483648" r:id="rId1"'),
                       ('max-id', 'id="4294967295" r:id="rId1"')]:
        z = change(M, IDS, ids)
        yield label, z, z
    z = change(P, 'id="2147483648" ', '')
    yield 'missing-master-id', z, z
    rel = re.search('<Relationship Id="rId2" [^>]*/>', d[MR]).group()
    left = re.search('<Relationship Id="rId1" [^>]*/>', d[MR]).group()
    yield 'theme-first', change(MR, left + rel, rel + left), d
    yield 'absolute', change(MR, '../theme/theme1.xml', '/' + T), d
    yield 'internal', change(MR, rel, edit(rel, 'Target=', 'TargetMode="Internal" Target=')), d
    # OPC は L2 の構造判定を代行しない。
    broken = change(M, 'bg1="lt1"', '')
    yield 'defer-map', broken, broken
    for name, key, old, new in [
        ('lost-slide', PR, 'slides/slide1.xml', 'slides/missing.xml'),
        ('lost-master', PR, 'slideMaster1.xml', 'missing.xml'),
        ('s-l', SR, 'slideLayout1.xml', 'missing.xml'),
        ('l-m', LR, 'slideMaster1.xml', 'missing.xml'),
        ('m-l', MR, 'slideLayout1.xml', 'missing.xml'),
        ('m-t', MR, 'theme1.xml', 'missing.xml'),
        ('missing-rid', M, IDS, 'id="2147483649"'),
        ('missing-slide-id', P, 'id="256" ', ''),
        ('missing-master-rid', P, ' r:id="rId1"', ''),
        ('wrong-theme-type', MR, '/theme"', '/slide"'),
        ('master-id-low', P, '2147483648', '2147483647'),
        ('rid-theme', M, IDS, 'id="2147483649" r:id="rId2"'),
        ('pointer-to-slide', P, 'r:id="rId1"', 'r:id="rId2"'),
        ('non-xml-whitespace', M, '2147483649', '&#160;2147483649'),
        ('inner-whitespace', M, '2147483649', '2147483 649'),
        ('low-id', M, '2147483649', '2147483647'),
        ('high-id', M, '2147483649', '4294967296'),
        ('duplicate-cSld', M, '<p:cSld>', '<p:cSld/><p:cSld>'),
        ('duplicate-list', M, '<p:sldLayoutIdLst>', '<p:sldLayoutIdLst/><p:sldLayoutIdLst>'),
        ('duplicate-link-id', MR, 'Id="rId2"', 'Id="rId1"'),
        ('duplicate-theme', MR, rel, rel + rel.replace('rId2', 'rId3')),
        ('wrong-type', CT, 'theme+xml', 'themeOverride+xml'),
        ('wrong-role', MR, '../theme/theme1.xml', '../slides/slide1.xml'),
        ('escape', MR, '../theme/theme1.xml', '../../../theme.xml')]:
        yield name, change(key, old, new), 'Invalid'
    yield 'lost-theme', {k:v for k,v in d.items() if k != T}, 'Invalid'
    yield 'orphan-theme', change(MR, rel, ''), 'Unsupported'
    pres = rel.replace('rId2', 'rId3').replace('../theme/', 'theme/')
    moved = change(PR, '</Relationships>', pres + '</Relationships>')
    moved[MR] = d[MR].replace(rel, '')
    yield 'presentation-only', moved, 'Unsupported'
    for label, new in [('external', 'TargetMode="External" Target="../theme/theme1.xml"'),
                       ('url', 'Target="https://example.invalid/theme.xml"')]:
        yield label, change(MR, 'Target="../theme/theme1.xml"', new), 'Forbidden'
    yield 'again', d, d


# package-check.rs と同じ長さ付き連続入力。出力はハッシュにせず合成部品そのものを照合する。
PROBE = r'''
#![forbid(unsafe_code)]
use rebuild_xml::{package, structure, xml, Profile, Role};
use std::io::{self, Read, Write};

fn main() {
    let mut input = io::stdin().lock();
    let mut out = io::stdout().lock();
    let mut size = [0u8; 4];
    while input.read_exact(&mut size).is_ok() {
        let mut bytes = vec![0; u32::from_le_bytes(size) as usize];
        input.read_exact(&mut bytes).unwrap();
        if bytes[0] == b'<' {
            for profile in [Profile::Strict, Profile::Transitional] {
                let parsed = xml::parse(3, &bytes, xml::Limits::default()).unwrap();
                if let Ok(doc) = structure::validate(&parsed, profile, Role::Master, &[]) {
                    let node = doc.root.child("sldLayoutIdLst").unwrap().child("sldLayoutId").unwrap();
                    let rel = node.attributes.iter().find(|a| a.source.name.uri.is_some()).unwrap();
                    assert_eq!(node.attr_ns(None, "id"), node.attr("id"));
                    assert_eq!(node.attr_ns(rel.source.name.uri.as_deref(), "id"), Some(rel.value));
                    writeln!(out, "{:?} {} {} {} {} {}", profile,
                        node.declared_type("id").unwrap(), node.attr("id").unwrap_or("-"),
                        rel.source.name.uri.as_deref().unwrap(), rel.xsd_type, rel.value).unwrap();
                }
            }
            continue
        }
        match package::open_detailed(&bytes) {
            Ok(p) => {
                writeln!(out, "ok {:?} {:?}", p.profile, p.role).unwrap();
                for value in [Some(p.content), p.layout, p.master, p.theme] {
                    if let Some(v) = value {
                        out.write_all(&(v.len() as u32).to_le_bytes()).unwrap();
                        out.write_all(&v).unwrap();
                    } else {
                        out.write_all(&u32::MAX.to_le_bytes()).unwrap();
                    }
                }
            }
            Err(e) => writeln!(out, "{:?}", e.kind).unwrap(),
        }
    }
}
'''


def frame(body):
    return struct.pack('<I', len(body)) + body


def probe_cases(profile):
    m = document(profile)[M]
    uri = ET.fromstring(m.encode()).nsmap['r']
    for label, num in [('rid-first', '2147483649'), ('rid-only', '-')]:
        ids = 'r:id="rId1"' + (f' id="{num}"' if num != '-' else '')
        yield 'Typed', label, edit(m, IDS, ids).encode(), (
            f'{profile} p:ST_SlideLayoutId {num} {uri} r:ST_RelationshipId rId1\n'.encode())
    for label, files, expected in packages(profile):
        if isinstance(expected, str):
            answer = (expected + '\n').encode()
        else:
            answer = f'ok {profile} Slide\n'.encode() + b''.join(
                frame(expected[k].encode()) if k in expected else b'\xff'*4 for k in NAMES)
        yield 'OPC', label, pack(files), answer


def run(args, data):
    result = subprocess.run(args, input=data, capture_output=True, check=True, timeout=15)
    ensure(not result.stderr, 'unexpected diagnostics')
    return result.stdout


def main(root):
    hashes = json.loads((ROOT/'docs/rebuild/xsd-sha256.json').read_text())
    ensure(hashes == {str(f.relative_to(root)): sha256(f.read_bytes()).hexdigest()
                      for f in root.glob('*/*.xsd')}, 'XSD edition mismatch')
    build('--quiet', '--lib', '--example', 'inspect')
    mismatches = []
    totals = {}
    with TemporaryDirectory(dir=CARGO) as tmp:
        probe = Path(tmp)/'check'
        subprocess.run(['rustc', '--edition=2021', '-L', f'dependency={BINS}/deps', '--extern',
                        f'rebuild_xml={BINS}/librebuild_xml.rlib', '-', '-o', probe],
                       input=PROBE.encode(), check=True)
        for profile in PROFILES:
            schema = contracts.schemas((root / ('OfficeOpenXML-XMLSchema-' + profile)).resolve())['p']
            counts = totals[profile] = Counter()
            for role, label, body, expected in structure_cases(profile, schema):
                observed = run([BINS/'examples/inspect', profile, role], body)
                if observed != (expected + '\n').encode():
                    mismatches.append((profile, role, label, expected, observed[:30]))
                counts['L2-' + expected] += 1
            probes = list(probe_cases(profile))
            actual = run([probe], b''.join(frame(body) for _, _, body, _ in probes))
            if actual != b''.join(answer for _, _, _, answer in probes):
                # 連続入力と単体の双方を区別し、失敗した分類だけを示す。
                mismatches.append((profile, 'stream'))
                for kind, label, body, answer in probes:
                    got = run([probe], frame(body))
                    if got != answer:
                        mismatches.append((profile, kind, label, answer.split(b'\n', 1)[0], got.split(b'\n', 1)[0]))
            for kind, _, _, expected in probes:
                counts['Typed' if kind == 'Typed' else 'OPC-' + expected.split()[0].decode()] += 1
    ensure(not mismatches, mismatches[:15])
    print('H1 OK', ' '.join(f'{p} {dict(c)}' for p, c in totals.items()))


if __name__ == '__main__':
    main(Path(sys.argv[1] if len(sys.argv) > 1 else '/workspace/scratch/ecma/ECMA-376'))
