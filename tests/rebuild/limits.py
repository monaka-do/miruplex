"""R2. Build synthetic, recognizable ZIP boundary inputs for the one-shot WASM."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/rebuild'))
from release_baseline import early, pack, SOURCES, ensure

REPORT = ROOT/'target/rc2/limits.json'
PART, INPUT, TOTAL = 512 << 10, 1 << 20, 2 << 20
LAYOUT = 'ppt/slideLayouts/slideLayout{}.xml'


def layouts(count):
    """Add real layout/master pairs, omit the optional thumbnail at odd counts."""
    files = early('p')
    if count % 2:
        files.pop('docProps/thumbnail.jpeg')
        files['_rels/.rels'] = re.sub(rb'<Relationship [^>]*thumbnail.jpeg"/>', b'', files['_rels/.rels'])
    for i in range(12, 12 + (count-len(files))//2):
        for name in [LAYOUT, 'ppt/slideLayouts/_rels/slideLayout{}.xml.rels']:
            files[name.format(i)] = files[name.format(11)]
        for path, pattern in [
                ('[Content_Types].xml', rb'<Override [^>]*slideLayout11.xml"[^>]*/>'),
                ('ppt/slideMasters/_rels/slideMaster1.xml.rels', rb'<Relationship Id="rId11"[^>]*/>'),
                ('ppt/slideMasters/slideMaster1.xml', rb'<p:sldLayoutId id="2147483659"[^>]*/>')]:
            row = re.search(pattern, files[path])[0]
            new = row.replace(b'rId11', f'rIdL{i}'.encode()).replace(b'2147483659', str(2**31+i).encode())
            new = new.replace(b'slideLayout11.', f'slideLayout{i}.'.encode())
            files[path] = files[path].replace(row, row+new)
    ensure(len(files) == count, 'entries')
    return files


def mixed(files):
    buffer = BytesIO()
    with ZipFile(buffer, 'w') as z:
        for name, body in files.items():
            method = ZIP_STORED if name in (LAYOUT.format(1), LAYOUT.format(2)) else ZIP_DEFLATED
            z.writestr(ZipInfo(name), body, compress_type=method)
    return buffer.getvalue()


def boundary(axis, delta):
    if axis == 'entries':
        return pack(layouts(48+delta))
    files = layouts(48)
    a, b, c, d = (LAYOUT.format(i) for i in range(1, 5))
    # XML permits trailing spaces. The 2 MiB probe also reaches 48 files and
    # 512 KiB per part, with two stored members to strain input simultaneously.
    files[a] = files[a].ljust(PART + (delta if axis == 'part' else 0))
    if axis == 'input':
        files[b] += b' ' * (INPUT + delta - len(mixed(files)))
    if axis == 'total':
        files[b] = files[b].ljust(PART - (64 << 10))
        files[c] = files[c].ljust(PART)
        files[d] += b' ' * (TOTAL + delta - sum(map(len, files.values())))
        # Use a fifth deflated member if the fourth would exceed its own limit.
        if len(files[d]) > PART:
            files[LAYOUT.format(5)] += files[d][PART:]
            files[d] = files[d][:PART]
    data = mixed(files)
    sizes = {'input': len(data)-INPUT, 'total': sum(map(len, files.values()))-TOTAL,
             'part': max(map(len, files.values()))-PART}
    ensure(sizes[axis] == delta and all(v <= 0 for k,v in sizes.items() if k != axis), sizes)
    return data


def probes():
    frozen = json.loads((ROOT/'tests/fixtures/rc0/early.json').read_text())
    for key, name in SOURCES.items():
        data = pack(early(key))
        ensure(sha256(data).hexdigest() == frozen[name]['sha256'], name)
        yield name, 'strict', data
    for axis in ('entries', 'input', 'part', 'total'):
        for delta in (-1, 0, 1):
            yield axis+f'{delta:+}', 'strict' if delta <= 0 else 'rejected', boundary(axis, delta)
    files = early('w')
    yield 'truncated', 'rejected', pack(files)[:-1]
    yield 'duplicate', 'rejected', pack({**files, 'Word/document.xml': files['word/document.xml']})
    files['_rels/.rels'] = files['_rels/.rels'].replace(b' Target=', b' TargetMode="External" Target=', 1)
    yield 'external', 'rejected', pack(files)
    yield 'recover-rejection', 'strict', pack(early('s'))
    yield 'cancel-input', 'cancelled', boundary('input', 0)
    yield 'recover-cancellation', 'strict', pack(early('p'))
    yield 'recover-last', 'strict', pack(early('w'))


def main():
    REPORT.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory() as folder:
        cases = []
        for name, expected, data in probes():
            (Path(folder)/name).write_bytes(data)
            cases.append(dict(name=name, expected=expected, size=len(data)))
        result = subprocess.run(['node', Path(__file__).with_suffix('.mjs'), folder],
                                cwd=ROOT, input=json.dumps(cases).encode(), stdout=subprocess.PIPE,
                                check=True, timeout=60)
    report = json.loads(result.stdout)
    ensure(report['summary'] == dict(strict=14, rejected=7, cancelled=1, exited=22), report['summary'])
    REPORT.write_bytes(result.stdout)
    print('R2 WASM', report['summary'], 'peak bytes', report['peakLinearBytes'], report['peakRssBytes'])


if __name__ == '__main__':
    main()
