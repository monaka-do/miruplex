"""A13: execute the pinned probes. No report or fixture path is accepted as input."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import measure_excel
import measure_live
import measure_pptx
import measure_stops

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import office_variations as word
from office_variations import require

REF = '440523f0a703c8c74555370f481bd157fe68a149'
CRATE = '67959872bfd69957e38db754718b9a4e2d961f0912cece678cdc5b6e3f8803fc'
PIN = '50f22c1b5acf443f44005fe29c69979c57b0ae9cd90f21c86e25682e7a611ffe'
TABLE = ROOT / 'docs/office-variations/roadmap-baseline.tsv'
OUT = ROOT / 'target/measure-office'
CURRENT = ROOT / 'src/rebuild'
EXTENSIONS = ('A18-2', 'A17-1', 'A17-3', 'A18-3', 'A18-1', 'A17-2', 'A18-4')


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def source_id(crate):
    return sha256(b''.join(str(p.relative_to(crate)).encode() + b'\0' + sha256(p.read_bytes()).digest()
                           for p in sorted(crate.rglob('*')) if p.is_file()
                           and 'target' not in p.relative_to(crate).parts)).hexdigest()


def reference(tmp):
    # Also works in a shallow checkout while the two source trees are identical.
    if source_id(CURRENT) == CRATE:
        return CURRENT
    folder = tmp / 'reference'
    ref = REF + ':src/rebuild'
    paths = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', ref], cwd=ROOT, text=True)
    for path in paths.splitlines():
        dest = folder / path
        require(dest.resolve().is_relative_to(folder.resolve()), 'unsafe reference path')
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(subprocess.check_output(['git', 'show', ref + '/' + path], cwd=ROOT))
    require(source_id(folder) == CRATE, 'wrong reference source')
    return folder


def build(crate, target):
    subprocess.run(['cargo', 'build', '--locked', '--example', 'office', '--manifest-path',
                    crate / 'Cargo.toml', '--target-dir', target], cwd=ROOT, check=True)
    return target / 'debug/examples/office'


def key(row):
    return (row['path'], row['axis'], row['rule'])


def baseline():
    require(digest(TABLE) == PIN, 'reference table drift')
    with TABLE.open(encoding='utf8', newline='') as stream:
        return list(csv.DictReader(stream, delimiter='\t'))


def bindings():
    path = TABLE.with_name('a13-inputs.tsv')
    require(digest(path) == '38492e3c4bcacd002e76d2a5399821095648c67d4ec7238109de76b758ffdd86',
            'unreviewed input bindings')
    result = {}
    with path.open(encoding='utf8', newline='') as stream:
        for row in csv.DictReader(stream, delimiter='\t'):
            row['inputs'] = row['inputs'].split(',')
            if not row['test']:
                del row['test']
            require((ROOT / row['location'].split(':')[0].split('#')[0]).is_file(), 'missing source')
            result[row['id']] = row
    require(len(result) == 70, 'binding count')
    return result


def validate_rows(rows, current=False):
    mapping = bindings()
    pending = {key(r): r for r in baseline()}
    require(len(pending) == 70, 'reference count')
    for r in rows:
        k = key(r)
        require(k in pending, 'duplicate or foreign observation')
        identity = '/'.join(k)
        expected = {**pending.pop(k), **mapping[identity]}
        # A18-3 §21.1.2.3.10. Keep the historical observation for 440523f.
        if current and k[0] == 'pptx' and (k[2] == 'unit' or k[1:] == ('iso', 'underline') or
                (k[1] == 'office' and k[2] in ('defaultSize', 'firstSlide', 'conformance', 'rotate'))):
            expected.update(observed=expected['expected'], result='pass')
        if current and k[0].startswith('excel-'):
            if k[1] == 'iso' or k[2] == 'cell-address':
                expected.update(observed=expected['expected'], result='pass')
            elif k[2] in ('cell-value', 'column-width'):
                prefix = 'TRUE' if k[2] == 'cell-value' else '受理'
                expected.update(observed=prefix + ' → Structure.invalid', result='pass')
            else:
                # MS-only limits are measured independently from admission.
                expected.update(observed='受理 → 受理', result='gap')
        require(expected == r, 'different observation: ' + identity)
    require(not pending, 'missing observation')


def word_rows(actual):
    rules = {r['id']: r for r in word.wr.load()['rules']}
    records = word.read()
    word.audit(records)
    rows, _ = word.comparison(records, actual)
    for row in rows:
        spec = rules[row['rule']]
        probe = 'indent' if row['rule'] == 'indent' else 'table'
        row.update(path='word', location='src/rebuild/src/package/office/story/' + spec['file'] + '#' + spec['fn'],
                   inputs=[digest(ROOT / ('tests/office_probes/' + probe + '.rs'))],
                   test='a12_' + row['axis'] + '_' + row['rule'])
    return rows


def cases(rows, axis=None):
    return [h for row in rows if axis is None or row['axis'] == axis for h in row['inputs']]


def collect(binary, actual, reverse, current=False):
    with measure_live.record(binary) as w:
        excel, diagnostics = measure_excel.measure(binary, reverse, diagnostics_enabled=current)
        if current:
            for flag in ('--excel-diagnostics', '--excel-diagnostics-compatible'):
                w.require(cases(excel), flag)
        w.require(cases(excel))
        w.require(cases(excel), '--compatible')
    with measure_live.record(binary) as w:
        pptx = measure_pptx.measure(binary, reverse)
        w.require(cases(pptx, 'iso'))
        w.require(cases(pptx, 'office'), '--compatible')
    with measure_live.record(binary) as w:
        stops = measure_stops.measure(binary, reverse)
        for mode, flag in (('strict', '--summary'), ('compatible', '--summary-compatible')):
            group = [r for r in stops['originals'] + stops['contrasts'] if r['mode'] == mode]
            w.require([r['sha256'] for r in group], flag)
            w.require([r['sha256'] for r in group if r['byte'] is not None],
                      *(['--compatible'] if mode == 'compatible' else []))
    rows = sorted(word_rows(actual) + excel + pptx, key=key)
    for row in rows:
        row['id'] = '/'.join(key(row))
    return dict(observations=rows, diagnostics=diagnostics, **stops)


def validate(report, current=False):
    validate_rows(report['observations'], current)
    measure_stops.validate({k: report[k] for k in ('originals', 'contrasts')}, current=current)
    office = {(r['path'], r['rule']): r for r in report['observations']
              if r['path'].startswith('excel-') and r['axis'] == 'office'}
    contract = []
    for d in report['diagnostics']:
        k = d['path'], d['rule']
        require(k in office and d['inputs'] == office.pop(k)['inputs'], 'diagnostic identity')
        if current:
            require(d['result'] == 'pass' and d['observed'] == d['expected'], 'Excel diagnostic failure')
            d = dict(d, result='gap', observed=['unimplemented'] * len(d['inputs']))
        contract.append(d)
        require(d['result'] == 'gap' and d['observed'] == ['unimplemented'] * len(d['inputs']),
                'Excel diagnostic baseline drift')
    require(not office, 'missing independent diagnostics')
    require(sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest() ==
            'db2d46f294750c094302e1454778a65557138bbdd521acbc17293b5d3384e97d',
            'Excel diagnostic contract drift')


def execute(crate, binary):
    normal, reverse = word.probes.measure(crate=crate, both_orders=True)
    first = collect(binary, normal, False, crate == CURRENT)
    second = collect(binary, reverse, True, crate == CURRENT)
    require(first == second, 'order-dependent measurements')
    return first


def geometry(binary):
    records = {}
    for case in measure_pptx.cases():
        if case.rule not in ('sizeLimit', 'unit', 'defaultSize', 'firstSlide', 'conformance'):
            continue
        data = measure_pptx.package(case.parts)
        doc = measure_pptx.invoke(binary, case.axis, data)
        page = (doc.get('pages') or [{}])[0]
        title = (page.get('items') or [{}])[0]
        records[case.axis + '/' + case.rule] = dict(
            sha256=sha256(data).hexdigest(), size=page.get('size'), rect=title.get('rect'),
            off=title.get('origin', {}).get('off'), stage=doc.get('stage'), status=doc['status'])
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task', required=True, choices=['A13', 'A14', 'A15', 'A16', 'A19', *EXTENSIONS])
    if parser.parse_args().task == 'A19':
        import a19
        # The gate measures A13 including all extensions in the same build.
        a19.RESULT.unlink(missing_ok=True)
        subprocess.run([sys.executable, 'tools/verify.py', 'rebuild', 'spec'], cwd=ROOT, check=True)
        decision = a19.read(a19.RESULT)
        print('A19',decision['status'],decision['loading']['unique'],'/12',a19.RESULT.relative_to(ROOT))
        if decision['status'] != 'pass':
            raise SystemExit(2)
        return
    OUT.mkdir(parents=True, exist_ok=True)
    for name in ('reference', 'current'):
        (OUT / (name + '.json')).unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT) as folder:
        ref = reference(Path(folder))
        head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        for label, crate, revision in [('reference', ref, REF), ('current', CURRENT, head)]:
            src = source_id(crate)
            binary = build(crate, OUT / ('cargo-' + src))
            report = execute(crate, binary)
            require(src == source_id(crate), 'source changed during measurement')
            validate(report, label == "current")
            controls = subprocess.check_output(
                [sys.executable, '-B', 'tests/rebuild/a16.py', '--binary', binary,
                 *(['--reference'] if label == 'reference' else [])], cwd=ROOT)
            report['opc'] = json.loads(controls)

            if label == 'current':
                subprocess.run([sys.executable, '-B', 'tests/rebuild/test_a15.py',
                                '--binary', binary], cwd=ROOT, check=True)
                report['slide_geometry'] = geometry(binary)
                subprocess.run([sys.executable, '-B', 'tests/rebuild/a14.py', binary], cwd=ROOT, check=True)
                for task in EXTENSIONS:
                    test = task.lower().replace('-', '_')
                    subprocess.run([sys.executable, '-B', f'tests/rebuild/{test}.py', binary],
                                   cwd=ROOT, check=True)
                require(src == source_id(crate), 'source changed during controls')
            report.update(revision=revision, source=src, binary=digest(binary), role=label)
            staged = Path(folder) / (label + '.json')
            staged.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + '\n',
                              encoding='utf8')
            opened = {mode: sum(r['stage'] == 'Read' for r in report['originals'] if r['mode'] == mode)
                      for mode in ('strict', 'compatible')}
            print(label, '70/70 matched, originals opened /12', opened,
                  '4 contrasts, reverse order identical')
            for path, axis in sorted({key(r)[:2] for r in report['observations']}):
                items = [r for r in report['observations'] if key(r)[:2] == (path, axis)]
                print(path, axis, sum(r['result'] == 'pass' for r in items), '/', len(items))
            print('Excel diagnostics', sum(d['result'] == 'pass' for d in report['diagnostics']), '/ 18')
        for label in ('reference.json', 'current.json'):
            (Path(folder) / label).replace(OUT / label)


if __name__ == '__main__':
    main()
