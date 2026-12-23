"""A16. OPC controls and exhaustive diagnostic subsets on pinned synthetic inputs."""
import argparse
import json
import re
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
from a8_controls import CT
from audit_stops import DIAGNOSTIC_ONLY_SKIP, PINS, inputs, pack, pinned, unpack
import load_summary
from measure_live import run as run_cli
from measure_excel import book

MISSING = ('Opc.invalid', 'U03', 'override-without-part')
EXTERNAL = ('Opc.forbidden', 'S04', 'external-target')
INVALID = ('Opc.invalid', None, None)
STRICT = ('strict', None, None)
AFTER = {
    '6cb576b8': (3, ('Opc.unsupported', 'U05', 'unsupported-edge'), 'notesMaster'),
    '8042790f': (3, EXTERNAL, 'hyperlink'),
    'af4dfc3a': (2, INVALID, None),
}


def check(data, expected):
    normal = load_summary.summarize([data])['documents'][0]
    compatible = load_summary.summarize([data], compatible=True)['documents'][0]
    assert normal == compatible, (normal, compatible)
    assert tuple(normal.get(k) for k in ('reason', 'a0', 'rule')) == expected, normal
    return normal


def controls(data, main):
    parts = unpack(data)
    manifest = parts[CT]
    root = '_rels/.rels'
    target = b'Target="' + main + b'"'
    assert parts[root].count(target) == manifest.count(b'</Types>') == 1
    declaration, = re.findall(rb'<Override PartName="/' + re.escape(main) + rb'" [^>]*/>', manifest)
    assert main.upper() != main
    wrong = re.sub(rb'ContentType="[^"]+"', b'ContentType="application/xml"', declaration)

    def add(tag):
        return manifest.replace(b'</Types>', tag + b'</Types>')

    def change(path, old, new):
        assert parts[path].count(old) == 1 and old != new
        return parts[path].replace(old, new)

    probes = {
        'match': (CT, manifest, STRICT),
        'unused-default': (CT, add(b'<Default Extension="zpq" ContentType="application/x-test"/>'), STRICT),
        'dangling-override': (CT, add(b'<Override PartName="/missing.xml" ContentType="application/xml"/>'), MISSING),
        'missing-target': (root, change(root, target, b'Target="missing.xml"'), INVALID),
        'duplicate': (CT, add(declaration.replace(main, main.upper())), INVALID),
        'wrong-type': (CT, change(CT, declaration, wrong), INVALID),
        'external': (root, change(root, target, b'TargetMode="External" Target="https://example.invalid/"'), EXTERNAL),
    }
    return {name: check(pack({**parts, path: content}), expected)
            for name, (path, content, expected) in probes.items()}


def subsets(reference):
    rows = {}
    for digest, data in pinned(inputs()).items():
        if PINS[digest][0] != 'PPTX':
            continue
        original = check(data, MISSING)
        parts = unpack(data)
        if digest == DIAGNOSTIC_ONLY_SKIP:
            assert parts is None
            rows[digest] = dict(original=original, subsets=None)
            continue
        count, final, edge = AFTER[digest[:8]]
        # A18-1 §§13.3.4–5, 19.3.1.27. Only the diagnostic copy with
        # all dangling declarations removed reaches the notes master style.
        notes = not reference and digest.startswith('6cb576b8')
        if notes:
            final, edge = ('Structure.unsupported', None, None), None
        keys = {name.lower() for name in parts}
        missing = [m[0] for m in re.finditer(rb'<Override [^>]*PartName="/([^"]+)"[^>]*/>', parts[CT])
                   if m[1].decode().lower() not in keys]
        assert len(set(missing)) == len(missing) == count
        observations = []
        # Bit i removes exactly the i-th dangling declaration in manifest order.
        for mask in range(1 << count):
            manifest = parts[CT]
            for i, tag in enumerate(missing):
                if mask & (1 << i):
                    manifest = manifest.replace(tag, b'', 1)
            last = mask == (1 << count) - 1
            data = pack({**parts, CT: manifest})
            obs = check(data, final if last else MISSING)
            if last and notes:
                path = 'ppt/notesMasters/notesMaster1.xml'
                assert list(parts)[obs['part'] - 1] == path
                assert obs['part'] == 31 and parts[path].startswith(b'<p:notesStyle>', 4870)
                for flags in ([], ['--compatible']):
                    error = run_cli(load_summary.OFFICE, data, *flags)
                    assert error == dict(stage='Structure', status='unsupported', part=31, byte=4870)
            if last:
                assert obs.get('relationship') == edge
            else:
                assert {**obs, 'sha256': digest} == original
            observations.append(dict(mask=mask, **obs))
        assert len({row['sha256'] for row in observations}) == 1 << count
        rows[digest] = dict(original=original, subsets=observations)
    assert len(rows) == 4 and sum(len(row['subsets'] or []) for row in rows.values()) == 20
    return rows


if __name__ == '__main__':
    if not __debug__:
        sys.exit('A16 requires assertions')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, default=load_summary.OFFICE)
    parser.add_argument('--reference', action='store_true', help='verify the 440523f reader')
    args = parser.parse_args()
    load_summary.OFFICE = args.binary.resolve(strict=True)
    truth = runpy.run_path(str(ROOT / 'tests/fixtures/rc0/truth.py'))['inputs']
    print(json.dumps(dict(
        modes_equal=True,
        xlsx=controls(book(extended=False), b'xl/workbook.xml'),
        pptx=controls(truth['examples/meeting.pptx'], b'ppt/presentation.xml'),
        diagnostics=subsets(args.reference),
    ), indent=2))
