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

RULE = 'P-MASTER-OVERRIDE-01/1.0'


def master_controls(data):
    parts = unpack(data)
    path = b'ppt/slideMasters/slideMaster99.xml'
    tag = (b'<Override PartName="/' + path + b'" ContentType="application/vnd.openxmlformats-'
           b'officedocument.presentationml.slideMaster+xml"/>')

    def insert(tags, source=parts):
        return pack({**source, CT: source[CT].replace(b'</Types>', tags + b'</Types>')})

    check(insert(b'<Override PartName="/' + path + b'"/>'), MISSING)
    baseline = run_cli(load_summary.OFFICE, data)
    for count, tags in enumerate((tag, tag + tag.replace(b'99', b'98')), 1):
        changed = insert(tags)
        strict, = load_summary.summarize([changed])['documents']
        assert strict['rule'] == MISSING[2]
        result = run_cli(load_summary.OFFICE, changed, '--compatible')
        assert result.get('load') == 'compatible', result.get('status')
        detail = result.pop('compatibility')
        assert detail['rule'] == RULE and detail['notice'] and detail['original']['a0'] == 'U03'
        assert detail['original']['part'] == strict['part']
        assert detail['changes'] == [m.start() for m in re.finditer(b'<Override PartName="/ppt/slideMasters/slideMaster9[89].xml"', unpack(changed)[CT])]
        assert len(detail['changes']) == count
        assert result == dict(baseline, load='compatible', status='compatible', retained=True)
        assert load_summary.summarize([changed], compatible=True)['opened'] == 1

    root = '_rels/.rels'
    rels = 'ppt/_rels/presentation.xml.rels'
    ref = parts[rels].replace(b'Target="slideMasters/slideMaster1.xml"', b'Target="slideMasters/slideMaster99.xml"')
    assert ref != parts[rels]
    strict = parts[root].replace(b'schemas.openxmlformats.org/officeDocument/2006', b'purl.oclc.org/ooxml/officeDocument')
    for bad in (insert(tag + tag), insert(tag + tag.replace(path, path.upper())),
                insert(tag.replace(b'99', b'09')), insert(tag.replace(b'99', b'../9')),
                insert(tag.replace(b'slideMaster+xml', b'slideLayout+xml')),
                insert(tag, unpack(book(extended=False))), insert(tag, {**parts, root: strict}),
                insert(tag, {**parts, rels: ref})):
        assert run_cli(load_summary.OFFICE, bad, '--compatible')['status'] == 'invalid'
    return RULE


AFTER = {
    '6cb576b8': (3, ('Opc.unsupported', 'U05', 'unsupported-edge'), 'notesMaster'),
    '8042790f': (3, EXTERNAL, 'hyperlink'),
    'af4dfc3a': (2, INVALID, None),
}


def check(data, expected, follow=None):
    normal = load_summary.summarize([data])['documents'][0]
    compatible = load_summary.summarize([data], compatible=True)['documents'][0]
    if follow is None:
        assert normal == compatible, (normal, compatible)
    else:
        assert normal['sha256'] == compatible['sha256']
        assert tuple(compatible.get(k) for k in ('reason', 'part', 'a0', 'relationship', 'rule')) == follow, compatible
        normal['compatible'] = compatible['reason']
        if follow[0] == 'Structure.limit':
            normal['compatible_part'] = compatible['part']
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


def check_recovery(data, parts, count):
    # A21. The original has both defects. Only the copy without dangling
    # declarations should need the order rule alone.
    path = 'ppt/presentation.xml'
    assert list(parts)[6] == path
    assert parts[path].startswith(b'<p:sldIdLst>', 411)
    assert parts[path].startswith(b'<p:notesMasterIdLst>', 560)
    order_error = dict(stage='Structure', status='unsupported', part=7, byte=560)
    result = run_cli(load_summary.OFFICE, data, '--compatible')
    assert result['status'] == result['load'] == 'compatible' and result['retained']
    assert len(result['pages']) == 4
    assert sum(len(page['items']) for page in result['pages']) == 64
    detail = result['compatibility']
    if count:
        assert detail['rule'] == RULE and detail['original']['a0'] == 'U03'
        assert detail['notice'] and len(detail['changes']) == count
        order, = detail['additional']
    else:
        assert run_cli(load_summary.OFFICE, data) == order_error
        order = detail
    assert order['rule'] == 'P-NOTES-ORDER-01/1.0' and order['original'] == order_error
    assert order['changes'] == [411, 560] and order['notice'] and not order.get('additional')


def subsets(reference):
    rows = {}
    for digest, data in pinned(inputs()).items():
        if PINS[digest][0] != 'PPTX':
            continue
        follow = None if reference else {
            '6875b104': ('compatible', None, None, None, None),
            '6cb576b8': ('compatible', None, None, None, None),
            '8042790f': ('Structure.limit', 33, None, None, None),
            'af4dfc3a': ('Structure.limit', 29, None, None, None),
        }[digest[:8]]
        original = check(data, MISSING, follow)
        parts = unpack(data)
        if digest == DIAGNOSTIC_ONLY_SKIP:
            assert parts is None
            rows[digest] = dict(original=original, subsets=None)
            continue
        count, final, edge = AFTER[digest[:8]]
        notes = not reference and digest.startswith('6cb576b8')
        media = not reference and digest.startswith(('8042790f', 'af4dfc3a'))
        if notes:
            check_recovery(data, parts, count)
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
            # A28-24/25 still require strict refusal after the last removal.
            # The current compatible reader alone reaches the media budget.
            obs = check(data, final if last else MISSING, follow if notes or media or not last else None)
            if media and last:
                if digest.startswith('8042790f'):
                    path = 'ppt/slides/_rels/slide4.xml.rels'
                    assert (obs['part'],obs['part_name']) == (26,path)
                    assert parts[path].startswith(b'<Relationship ',141)
                    assert run_cli(load_summary.OFFICE, data) == dict(
                        stage='Opc', status='forbidden', part=26, byte=141)
                else:
                    assert obs['part'] is None
                    assert run_cli(load_summary.OFFICE, data) == dict(
                        stage='Opc', status='invalid', part=0, byte=0)
            if notes:
                check_recovery(data, parts, count - mask.bit_count())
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
        modes_equal=args.reference,
        master_rule=None if args.reference else master_controls(truth["examples/meeting.pptx"]),
        xlsx=controls(book(extended=False), b'xl/workbook.xml'),
        pptx=controls(truth['examples/meeting.pptx'], b'ppt/presentation.xml'),
        diagnostics=subsets(args.reference),
    ), indent=2))
