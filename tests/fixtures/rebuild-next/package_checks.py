"""独立 ZIP 審査。ルートから python3 -B evidence/rebuild-next/package_checks.py を実行。
対象は tools/rebuild/verify.py の合成部品。型検査以後は別に照合する。
"""
import collections
from pathlib import Path
import struct
import subprocess
import sys
import zlib
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / 'tools/rebuild'))
import verify as v
out = root / 'target/rebuild-next/package-audit'
libs = out / 'debug/deps'
exe = out / 'package-check'
subprocess.run(['cargo', 'build', '--quiet', '--offline', '--locked', '--target-dir', out, '--manifest-path', root / 'src/rebuild/Cargo.toml'], check=True)
subprocess.run(['rustc', '--edition=2021', '-L', f'dependency={libs}', '--extern', f'rebuild_xml={out}/debug/librebuild_xml.rlib', '--extern', f"crc32fast={next(libs.glob('libcrc32fast-*.rlib'))}", Path(__file__).with_name('package-check.rs'), '-o', exe], check=True)
R = '_rels/.rels'
W = 'word/document.xml'
S = 'xl/workbook.xml'
P = 'ppt/presentation.xml'
PR = 'ppt/_rels/presentation.xml.rels'
M = 'ppt/slideMasters/slideMaster1.xml'
MP = 'ppt/slideMasters/_rels/slideMaster1.xml.rels'
L = 'ppt/slideLayouts/_rels/slideLayout1.xml.rels'
SL = 'ppt/slides/_rels/slide1.xml.rels'
cases = []

def test(name, data, expect):
    if isinstance(data, dict):
        data = v.pack(data)
    cases.append((name, bytes(data), expect))

def checksum(b):
    return str(zlib.crc32(b.encode()))

def mutate(d, key, a, b):
    assert a in d[key]
    return {**d, key: d[key].replace(a, b)}

# 部品ごとの ID、型、参照先、Master と Layout の往復、機密を含まない診断。
for profile in ['Strict', 'Transitional']:
    for kind, role in v.ROLES.items():
        t = v.components(profile + '/' + kind + '/x', ['a-secret', 'b-secret'])
        ok = 'ok ' + profile + ' ' + role + ' ' + checksum('a-secret') + ' ' + (checksum('b-secret') if kind == 'p' else '0')
        test('ok_' + profile + kind, t, ok)
        test('root rel broken', mutate(t, R, 'officeDocument"', 'slide"'), 'Unsupported')
        test('unreachable', mutate(t, R, '.xml"', 'x.xml"'), 'Invalid')
        test('external', mutate(t, R, 'Target=', 'TargetMode="External" Target='), f"Forbidden 1 {t[R].index('<Relationship ')}")
        test('DTD', {**t, R: '  <!DOCTYPE Relationships>' + t[R]}, 'Forbidden 1 2')
        test('extra', {**t, 'extra.xml': 'secret'}, 'Unsupported')
        if kind == 'p':
            test('non-root external', mutate(t, MP, 'Target=', 'TargetMode="External" Target='), f"Forbidden {list(t).index(MP) + 1} {t[MP].index('<Relationship ')}")
            test('master target', mutate(t, MP, '../slideLayouts/slideLayout1.xml', '/ppt/slideLayouts/slideLayout1.xml'), ok)
            test('layout target', mutate(t, L, '../slideMasters/slideMaster1.xml', '/ppt/slideMasters/slideMaster1.xml'), ok)
            test('wrong layout master', mutate(t, L, 'slideMaster1.xml', 'slideMaster9.xml'), 'Invalid')
            test('wrong master layout', mutate(t, MP, 'slideLayout1.xml', 'slideLayout2.xml'), 'Invalid')
            test('wrong layout type', mutate(t, SL, '/slideLayout"', '/slideMaster"'), 'Invalid')
            test('id reused', mutate(t, PR, 'Id="rId2"', 'Id="rId1"'), 'Invalid')
            test('id missing', mutate(t, P, 'r:id="rId1"', 'r:id="other"'), 'Invalid')
            test('wrong role', mutate(t, PR, '"slides/slide1.xml"', '"slideMasters/slideMaster1.xml"'), 'Invalid')
            test('extra layout', mutate(t, SL, '</Relationships>', t[SL][t[SL].index('<Relationship '):].replace('rId1', 'rId2')), 'Invalid')
            test('unexpected master child', mutate(t, M, '<p:cSld>', '<p:cSld><p:unknown/></p:cSld><p:cSld>'), 'Invalid')
        if kind == 's':
            test('hidden sheet', mutate(t, S, '<sheet name', '<sheet state="hidden" name'), 'Unsupported')
            test('foreign ws', mutate(t, S, 'r:id="rId1"', 'r:id="rId2"'), 'Invalid')
        if kind == 'w':
            w = t
            w_ok = ok

# 以降は Transitional の Word で部品名・ZIP32 の上限を確認。
for name in ['../word/document.xml', '/word/document.xml', 'word//document.xml', 'word\\document.xml', 'word/%64ocument.xml', 'word./document.xml']:
    test('name ' + name, {**w, name: 'x'}, 'Unsupported')
test('alias', {**w, W.upper().replace('.XML', '.xml'): 'x'}, 'Invalid')
test('escape', mutate(w, R, W, '../' + W), 'Invalid')
test('absolute', mutate(w, R, W, '/' + W), w_ok)
test('parent path segment', mutate(w, R, W, 'old/../' + W), w_ok)
test('external', mutate(w, R, W, 'http://example.org/' + W), 'Forbidden')
test('network path', mutate(w, R, W, '//example.org/' + W), 'Forbidden')
test('empty', b'', 'Invalid')

# 上限未満・一致では後続の構造違反まで進める入力も含む。超過時は上限で停止。
for d in [-1, 0, 1]:
    test('input' + str(d), b'.' * ((1 << 20) + d), 'Limit' if d > 0 else 'Invalid')
    test('entries' + str(d), {**w, **{f'f{i}.xml': '' for i in range(9 + d)}}, 'Limit' if d > 0 else 'Unsupported')
    body = '.' * ((256 << 10) + d)
    test('file' + str(d), {**w, W: body}, 'Limit' if d > 0 else f'ok Transitional Document {checksum(body)} 0')
    test('total' + str(d), {'f1.xml': '.' * (256 << 10), 'f2.xml': '.' * (256 << 10), 'f3.xml': '.' * ((256 << 10) - 10 + d), 'f4.xml': '.' * 10}, 'Limit' if d > 0 else 'Invalid')
    x = 'w' * (188 + d) + '.xml'
    test('name bound' + str(d), {k if k != W else x: y.replace(W, x) for k, y in w.items()}, 'Limit' if d > 0 else w_ok)
    test('metadata' + str(d), {**w, R: w[R].ljust((64 << 10) + d)}, 'Limit' if d > 0 else w_ok)

# 局所と中央の片側を書き換える対照と、両側の CRC・展開量を書き換える対照。
a = v.pack(w)
c = a.index(b'PK\x01\x02')
for off in [30, c + 47, c + 42, c + 16, c + 20, c + 24, 6, 8, 10, -6, -10, -14, 0, 14, 22]:
    t = bytearray(a)
    t[off] ^= 1
    test('header' + str(off), t, 'Invalid')
for off in [14, 22]:
    t = bytearray(a)
    for j in [off, off + 2 + c]:
        t[j] ^= 1
    test('both headers' + str(off), t, 'Invalid')
test('again', w, w_ok)

# 失敗時は分類、部品番号、位置だけ。出力が増えても失敗。
payload = b''.join((struct.pack('<I', len(d)) + d for _, d, _ in cases))
proc = subprocess.run([exe], input=payload, capture_output=True, check=True, timeout=30)
assert not proc.stderr
res = proc.stdout.decode().splitlines()
assert len(res) == len(cases)
for (name, _, expect), observed in zip(cases, res):
    if ' ' in expect:
        assert observed == expect, name
    else:
        kind, part_id, byte = observed.split()
        assert kind == expect and part_id.isdecimal() and byte.isdecimal(), name
print(len(res), dict(collections.Counter((a.split()[0] for a in res))))
