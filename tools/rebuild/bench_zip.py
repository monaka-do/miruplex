"""A11 isolated ZIP load study. No changes to the selected checkout or live assets."""
import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
from statistics import median
import subprocess
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

ROOT = Path(__file__).resolve().parents[2]
BASE = 'a677c2c11210dd7e118d6cfa856f7c839f8bba24'
OUT = ROOT / 'target/a11/bench'
BUILD = OUT / 'build'
COUNTS = (48, 128, 256, 512, 1024, 2048)
MIB = 1 << 20


def build(profile):
    manifest = ROOT / 'src/rebuild/Cargo.toml'
    if profile != 'product':
        data = subprocess.check_output(['git', 'archive', BASE, 'src/rebuild'], cwd=ROOT)
        with tempfile.TemporaryDirectory(dir=OUT) as tmp:
            subprocess.run(['tar', '-x', '-C', tmp], input=data, check=True)
            path = Path(tmp) / 'src/rebuild/src/package/archive.rs'
            original = path.read_text()
            assert original.count('entries: 48,') == 1
            if profile == 'candidate':
                path.write_text(original.replace('entries: 48,', 'entries: 2048,'))
            return compile_pair(Path(tmp) / 'src/rebuild/Cargo.toml')
    return compile_pair(manifest)


def compile_pair(manifest):
    base = ['cargo', 'build', '--offline', '--locked', '--release', '--manifest-path',
            str(manifest), '--target-dir', str(BUILD)]
    subprocess.run([*base, '--target', 'wasm32-unknown-unknown', '--example', 'wasm'],
                   env=dict(os.environ, RUSTFLAGS='-C link-arg=--max-memory=67108864'), check=True)
    subprocess.run([*base, '--example', 'office'], check=True)
    return BUILD/'wasm32-unknown-unknown/release/examples/wasm.wasm', BUILD/'release/examples/office'


def layouts(files, extra):
    # Keep layout -> master back-edges and master -> layout identifiers unique.
    master = 'ppt/slideMasters/slideMaster1.xml'
    rel = 'ppt/slideMasters/_rels/slideMaster1.xml.rels'
    for i in range(12, 12+extra):
        source = f'ppt/slideLayouts/slideLayout{i}.xml'
        files[source] = files['ppt/slideLayouts/slideLayout11.xml']
        files[f'ppt/slideLayouts/_rels/slideLayout{i}.xml.rels'] = files[
            'ppt/slideLayouts/_rels/slideLayout11.xml.rels']
        files['[Content_Types].xml'] = files['[Content_Types].xml'].replace(
            b'</Types>', f'<Override PartName="/{source}" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/></Types>'.encode())
        files[rel] = files[rel].replace(b'</Relationships>',
            f'<Relationship Id="test{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout{i}.xml"/></Relationships>'.encode())
        files[master] = files[master].replace(b'</p:sldLayoutIdLst>',
            f'<p:sldLayoutId id="{2147483648+i}" r:id="test{i}"/></p:sldLayoutIdLst>'.encode())


def generate(src, count, kind):
    with ZipFile(BytesIO(src)) as archive:
        files = {k: archive.read(k) for k in archive.namelist()}
    if kind == 'original':
        return src
    size = count - len(files)
    assert size > 0
    if kind == 'layouts':
        assert size % 2 == 0
        layouts(files, size // 2)
    if kind in ('links', 'mixed'):
        rows = ''.join(f'<Relationship Id="i{j}" Type="urn:a" Target="x.xml"/>' for j in range(127))
        rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + rows + '</Relationships>').encode()
        for i in range((size - (24 if kind == "mixed" else 0)) // 2):
            directory = 'z' * 171
            files[f'{directory}/n{i:04}.xml'] = b'<x/>'
            files[f'{directory}/_rels/n{i:04}.xml.rels'] = rels
    for i in range(count - len(files)):
        width = 192 if kind == 'long' else 12
        files[f'n{i:05}.xml'.rjust(width, 'z')] = b'<x/>'
    if kind in ('large', 'mixed'):
        # Combine stored and deflated members, near both byte ceilings.
        extras = list(files)[-min(size, 24):]
        left = 23 * MIB - sum(map(len, files.values()))
        for i, name in enumerate(extras):
            take = min((2 * MIB) - 4, left // (len(extras)-i))
            files[name] += b' ' * take
            left -= take
    stream = BytesIO()
    stored = 15 * MIB if kind in ('large', 'mixed') else 0
    with ZipFile(stream, 'w') as archive:
        for name, content in files.items():
            method = ZIP_STORED if stored >= len(content) else ZIP_DEFLATED
            if method == ZIP_STORED:
                stored -= len(content)
            archive.writestr(ZipInfo(name), content, compress_type=method)
    return stream.getvalue()


def run(profile, wasm, native, repeats):
    fixtures = runpy.run_path(str(ROOT/'tests/fixtures/rc0/truth.py'))['inputs']
    result = dict(profile=profile, wasm=hashlib.sha256(wasm.read_bytes()).hexdigest(),
                  node=subprocess.check_output(['node', '-v'], text=True).strip(),
                  repeats=repeats, rows=[])
    path = OUT / (profile + '.json')
    with tempfile.TemporaryDirectory(dir=OUT) as folder, subprocess.Popen(
        ['node', str(Path(__file__).with_suffix('.mjs')), str(wasm)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as js:
        for key, src in fixtures.items():
            if not key.startswith('examples/'):
                continue
            groups = {'original': [None], 'small': COUNTS, 'long': COUNTS, 'large': COUNTS,
                      'links': COUNTS, 'mixed': COUNTS[1:]}
            if key.endswith('.pptx'):
                groups['layouts'] = (48, 50, 128, 234)
            for kind, counts in groups.items():
                for count in counts:
                    data = generate(src, count, kind)
                    with ZipFile(BytesIO(data)) as z:
                        members = z.infolist()
                    assert not count or count == len(members)
                    summary = json.loads(subprocess.check_output([native,'--summary'], input=data))
                    stage = summary.get('stage','Read')
                    expected = summary.get('status', summary.get('load'))
                    if profile == 'baseline' and count and count > 48:
                        assert (stage, expected) == ('Zip', 'limit'), summary
                    elif kind in ('original', 'layouts'):
                        assert expected == 'strict', summary
                    elif profile == 'product' and count > 512:
                        assert (stage, expected) == ('Zip', 'limit'), summary
                    elif profile == 'product' and kind in ('links', 'mixed') and count >= 128:
                        assert (stage, expected) == ('Opc', 'limit'), summary
                    else:
                        assert (stage, expected) == ('Opc', 'invalid'), summary
                    file = Path(folder) / 'probe.zip'
                    file.write_bytes(data)
                    js.stdin.write(json.dumps(dict(file=str(file), expected=expected, repeats=repeats))+'\n')
                    js.stdin.flush()
                    sample = json.loads(js.stdout.readline())
                    row = dict(format=Path(key).suffix, kind=kind, count=len(members), stage=stage,
                               status=expected, source=hashlib.sha256(data).hexdigest(),
                               size=len(data), expanded=sum(i.file_size for i in members),
                               names=sum(len(i.filename) for i in members),
                               rel_bytes=sum(i.file_size for i in members if i.filename.endswith('.rels')),
                               **sample)
                    result['rows'].append(row)
                    path.write_text(json.dumps(result, indent=2))
                    if sample['traps'] and (profile, kind, count) != ('candidate', 'mixed', 2048):
                        raise ValueError((stage,kind,count,'trap'))
        js.stdin.close()
        assert js.wait() == 0
    assert len(result['rows']) == 94
    source = hashlib.sha256(''.join(r['source'] for r in result['rows']).encode()).hexdigest()
    print(profile, result['wasm'], 'cases', len(result['rows']), 'source', source)
    print('max pages', max(max(r['pages']) for r in result['rows']),
          'traps', sum(r['traps'] for r in result['rows']))

    for count in sorted(set(COUNTS) | {50,234}):
        for kind in ['small','long','large','links','mixed','layouts']:
            rows = [r for r in result['rows'] if (r['count'],r['kind']) == (count,kind)]
            if not rows:
                continue
            times = [median(r['times']) for r in rows if r['times']]
            print(count, kind, {r['stage'] for r in rows}, max(max(r['pages']) for r in rows),
                  round(max(times), 2) if times else 'trap',
                  sum(r['traps'] for r in rows))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('profile', choices=['baseline','candidate','product'])
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    run(args.profile, *build(args.profile), repeats=5)
