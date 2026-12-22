"""R2 native document controls. Uses only the pinned synthetic R0 inputs."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile
import json
from pathlib import Path
import runpy
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
R0 = ROOT / 'tests/fixtures/rc0'
REPORT = ROOT / 'target/rc2/load.json'
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
from release_baseline import early
from verify import CARGO, build, components, ensure, fixtures, pack, unique

CLI = CARGO / 'debug/examples/load'
EARLY = {'early/plan.docx': 'w', 'early/tracker.xlsx': 's', 'early/meeting.pptx': 'p'}
COMPACT = {f'{profile}/{case}': case[0]
           for profile in ('Strict', 'Transitional')
           for case in ('w/implicit', 's/implicit', 'p/inherit')}
DOCUMENT = 'word/document.xml'
WORKSHEET = 'xl/worksheets/sheet1.xml'
SLIDE = 'ppt/slides/slide1.xml'
MANIFEST = '[Content_Types].xml'
MC = 'http://schemas.openxmlformats.org/markup-compatibility/2006'


def digest(raw):
    return sha256(raw).hexdigest()


def fixed_controls():
    controls = json.loads((R0 / 'controls.json').read_bytes(), object_pairs_hook=unique)['controls']
    ensure(controls.keys() == EARLY.keys() | COMPACT.keys(), 'control IDs')
    corpus = fixtures()
    samples = {}
    for key in controls:
        if key in EARLY:
            files = early(EARLY[key])
        else:
            files = {k: v.encode() for k, v in components(key, corpus[key]['parts']).items()}
        fixed = controls[key]
        ensure(fixed['expected'] == 'strict' and fixed['sha256'] == digest(pack(files)), key)
        ensure({p: digest(v) for p, v in files.items()} == fixed['retained'], key)
        samples[key] = files
    return samples, controls


def change(files, name, before, after):
    ensure(files[name].count(before) == 1 and before != after, 'mutation drift: ' + name)
    return {**files, name: files[name].replace(before, after)}


def alternate(files, kind):
    # Wrap a required subtree. An unselected, unknown element must not reach XSD.
    name, tag = {'w': (DOCUMENT, 'w:tbl'), 's': (WORKSHEET, 'sheetData'),
                 'p': (SLIDE, 'p:cSld')}[kind]
    open_tag, close_tag = f'<{tag}>'.encode(), f'</{tag}>'.encode()
    start = (f'<mc:AlternateContent xmlns:mc="{MC}" xmlns:u="urn:unknown">'
             '<mc:Choice Requires="u"><u:ignored/></mc:Choice>').encode()
    end = b'</mc:AlternateContent>'
    fallback = change(files, name, open_tag, start + b'<mc:Fallback>' + open_tag)
    fallback = change(fallback, name, close_tag, close_tag + b'</mc:Fallback>' + end)
    yield 'fallback', 'strict', fallback
    yield 'unbound', 'invalid', change(fallback, name, b'Requires="u"', b'Requires="unbound"')
    yield 'broken-skipped', 'invalid', change(fallback, name, b'<u:ignored/>', b'<u:ignored>')
    yield 'broken-selected', 'invalid', change(fallback, name, open_tag, open_tag + b'<u:bad/>')
    yield 'unselectable', 'unsupported', change(files, name, open_tag, start + end + open_tag)
    required = f'<{tag} xmlns:mc="{MC}" xmlns:u="urn:unknown" mc:MustUnderstand="u">'.encode()
    yield 'must-understand', 'unsupported', change(files, name, open_tag, required)


def adversarial(samples):
    for key, kind in COMPACT.items():
        for label, status, files in alternate(samples[key], kind):
            yield key, label, status, files
    for key, kind in (EARLY | COMPACT).items():
        files = samples[key]
        name = {'w': DOCUMENT, 's': WORKSHEET, 'p': SLIDE}[kind]
        yield key, 'malformed', 'invalid', {**files, name: files[name] + b'<bad/>'}
        yield key, 'dtd', 'forbidden', {**files, name: b'<!DOCTYPE bad>' + files[name]}
    for profile in ('Strict', 'Transitional'):
        word, sheet, ppt = (f'{profile}/{k}' for k in ('w/implicit','s/implicit','p/inherit'))
        w, s, p = samples[word], samples[sheet], samples[ppt]
        opposite = 'Transitional' if profile == 'Strict' else 'Strict'
        yield word, 'mixed-vocabulary', 'invalid', {
            **w, DOCUMENT: samples[f'{opposite}/w/implicit'][DOCUMENT]}
        yield word, 'external', 'forbidden', change(
            w, '_rels/.rels', b'Target="word/document.xml"',
            b'TargetMode="External" Target="https://example.invalid/document.xml"')
        yield word, 'mime', 'invalid', change(
            w, MANIFEST, b'wordprocessingml.document.main', b'spreadsheetml.sheet.main')
        yield sheet, 'missing-part', 'invalid', {k: v for k, v in s.items() if k != WORKSHEET}
        yield sheet, 'dangling-id', 'invalid', change(s, 'xl/workbook.xml', b'rId1', b'rId2')
        yield sheet, 'relation-role', 'invalid', change(
            s, 'xl/_rels/workbook.xml.rels', b'/worksheet"', b'/styles"')
        yield ppt, 'duplicate-id', 'invalid', change(
            p, 'ppt/_rels/presentation.xml.rels', b'Id="rId2"', b'Id="rId1"')
        yield ppt, 'wrong-owner-role', 'invalid', change(
            p, 'ppt/presentation.xml', b'r:id="rId2"', b'r:id="rId1"')
        yield ppt, 'master-cycle-broken', 'invalid', change(
            p, 'ppt/slideMasters/slideMaster1.xml', b'rId1', b'rId2')
        yield ppt, 'layout-root', 'invalid', {
            **p, 'ppt/slideLayouts/slideLayout1.xml': p[SLIDE]}
    # These edges are present only in the larger graphs. Layout 7 is used by slide 1.
    key = 'early/meeting.pptx'
    p = samples[key]
    rel = 'ppt/slides/_rels/slide1.xml.rels'
    edge = p[rel].split(b'<Relationship Id=')[1].split(b'/>')[0]
    second = b'<Relationship Id=' + edge.replace(b'rId1"', b'rId2"').replace(
        b'slideLayout7.xml', b'slideLayout11.xml') + b'/>'
    yield key, 'ambiguous-layout', 'invalid', change(
        p, rel, b'</Relationships>', second + b'</Relationships>')
    yield key, 'unused-layout-structure', 'invalid', change(
        p, 'ppt/slideLayouts/slideLayout11.xml', b'<p:cSld>', b'<p:cSld><p:bad/>')
    yield key, 'unused-layout-edge', 'invalid', change(
        p, 'ppt/slideLayouts/_rels/slideLayout11.xml.rels', b'slideMaster1.xml', b'slideMaster2.xml')
    yield key, 'late-external', 'forbidden', change(
        p, 'ppt/slideLayouts/_rels/slideLayout11.xml.rels', b'Target="../slideMasters/slideMaster1.xml"',
        b'TargetMode="External" Target="https://example.invalid/master.xml"')
    yield key, 'duplicate-shape-id', 'invalid', change(p, SLIDE, b'id="2"', b'id="1"')
    printer = 'ppt/printerSettings/printerSettings1.bin'
    ensure(p[printer], 'empty printer settings in control')
    yield key, 'empty-printer-settings', 'invalid', {**p, printer: b''}
    key = 'early/tracker.xlsx'
    for label, before, after in [
        ('duplicate-cell', b'<c><v>0', b'<c r="C7"><v>0'),
        ('wrong-row', b'C7', b'C8'),
        ('invalid-cell-reference', b'C7', b'INVALID'),
        ('duplicate-row', b'<row>', b'<row r="7">'),
    ]:
        yield key, label, 'invalid', change(samples[key], WORKSHEET, before, after)
    yield key, 'sheet-refers-to-style', 'invalid', change(
        samples[key], 'xl/workbook.xml', b'rId1', b'rId3')
    key = 'early/plan.docx'
    w = samples[key]
    jpeg = 'docProps/thumbnail.jpeg'
    ensure(w[jpeg].startswith(b'\xff\xd8\xff\xe0') and w[jpeg].endswith(b'\xff\xd9\x00'), 'JPEG control')
    yield key, 'bad-jpeg-start', 'invalid', {**w, jpeg: b'<bad' + w[jpeg][4:]}
    yield key, 'bad-jpeg-end', 'invalid', {**w, jpeg: w[jpeg][:-3] + b'??\x00'}
    yield key, 'retained-xml', 'invalid', {**w, 'customXml/item1.xml': b'<broken>'}
    yield key, 'wrong-styles-target', 'invalid', change(
        w, 'word/_rels/document.xml.rels', b'Target="styles.xml"', b'Target="settings.xml"')


def observe(rows, key, data, expected, parts, relations, stage=None):
    ensure(key not in rows, 'duplicate measurement: ' + key)
    proc = subprocess.run([CLI], input=data, capture_output=True, timeout=10)
    ensure(proc.returncode == 0 and not proc.stderr and len(proc.stdout.splitlines()) == 1,
           'CLI failure or extra output: ' + key)
    result = json.loads(proc.stdout, object_pairs_hook=unique)
    status = result['status']
    row = dict(sha256=digest(data), expected=expected, status=status)
    if status == 'strict':
        ensure(result.get('retained') is True and result == dict(
            status='strict', parts=sorted(parts), relationships=relations, retained=True),
            'incomplete strict load: ' + key)
    else:
        ensure(status in ('invalid', 'unsupported', 'limit', 'forbidden') and
               set(result) == {'status', 'stage', 'part', 'byte'} and result['stage'] in ('ZIP', 'OPC', 'XML', 'MCE', 'XSD', 'structure'),
               'unclassified or partial output: ' + key)
        part, offset = result['part'], result['byte']
        with ZipFile(BytesIO(data)) as package:
            members = package.infolist()
        ensure(type(part) is int and type(offset) is int and 0 <= part <= len(members)
               and 0 <= offset <= (members[part - 1].file_size if part else 0), 'invalid location: ' + key)
        row.update(stage=result['stage'], part=part, byte=offset)
    if stage is not None:
        row['expected_stage'] = stage
    rows[key] = row
    return row


def selected_layouts(rows, samples, controls):
    """The R0 layouts have identical contents. Make a wrong projection observable."""
    base = 'early/meeting.pptx'
    files = samples[base]
    rel = 'ppt/slides/_rels/slide1.xml.rels'
    for number in range(1, 12):
        path = f'ppt/slideLayouts/slideLayout{number}.xml'
        files = change(files, path, b'name="group"', f'name="group-{number}"'.encode())

    edges = controls[base]['relationships']
    role, target = edges[SLIDE]['rId1']
    ensure(target == 'ppt/slideLayouts/slideLayout7.xml', 'R0 slide layout changed')
    for number in (7, 11):
        path = f'ppt/slideLayouts/slideLayout{number}.xml'
        if path != target:
            files = change(files, rel, b'../slideLayouts/slideLayout7.xml',
                           b'../slideLayouts/slideLayout11.xml')
        data = pack(files)
        expected = {**edges, SLIDE: {'rId1': [role, path]}}
        key = base + '/selected-' + str(number)
        row = observe(rows, key, data, 'strict', files, expected)
        result = subprocess.run([CLI, '--selected-layout'], input=data, capture_output=True, timeout=10)
        ensure(result.returncode == 0 and not result.stderr and result.stdout == files[path],
               'wrong layout projection: ' + key)
        row['layout'] = digest(result.stdout)


def originals(rows):
    inputs = runpy.run_path(str(R0 / 'truth.py'))['inputs']
    truth = json.loads((R0 / 'truth.json').read_bytes(), object_pairs_hook=unique)
    ensure(len(inputs) == len(truth) == 10 and inputs.keys() == {item['id'] for item in truth},
           'initial inventory')
    totals = dict(T=8, A=0, B=0, P=0, X=0, U=0, expected_reject=2, confirmed=0)
    reject = {'quarter/sample.pptx', 'quarter/variant.pptx'}
    for item in truth:
        key = item['id']
        expected = 'reject' if key in reject else 'strict'
        ensure(item['load'] == expected and digest(inputs[key]) == item['sha256'], key)
        graph = item['graph']
        edges = {owner: {rid: [rel['type'], rel['target']] for rid, rel in by_id.items()}
                 for owner, by_id in graph['relationships'].items()}
        row = observe(rows, key, inputs[key], expected, [MANIFEST, *graph['parts']], edges)
        if expected == 'reject':
            # A broad failure code cannot prove the chart axis ID check.
            row.update(reason=item['reason'], confirmed=False)
            ensure(row['status'] != 'strict', 'accepted negative axis ID: ' + key)
        else:
            totals['A' if row['status'] == 'strict' else 'X'] += 1
        print(key, row.get('stage', '-'), row['status'])
    ensure(totals['A'] + totals['X'] == totals['T'], 'initial denominator')
    return totals


def main():
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.unlink(missing_ok=True)
    build('--example', 'load')
    rows = {}
    samples, controls = fixed_controls()
    for key, files in samples.items():
        observe(rows, key, pack(files), 'strict', files, controls[key]['relationships'])

    opc = {'external', 'mime', 'missing-part', 'relation-role', 'duplicate-id',
           'ambiguous-layout', 'unused-layout-edge', 'late-external', 'wrong-styles-target'}
    selected_layouts(rows, samples, controls)
    selected = {row['layout'] for row in rows.values() if 'layout' in row}
    ensure(len(selected) == 2, 'distinct selected layouts')
    counts = Counter()
    for base, label, expected, files in adversarial(samples):
        key = base + '/' + label
        relations = controls[base]['relationships']
        if expected == 'strict':
            observe(rows, key, pack(files), expected, files, relations)
            counts['mce'] += 1
        else:
            stage = next((stage for stage, names in [
                ('OPC', opc), ('XML', {'broken-skipped', 'malformed', 'dtd', 'retained-xml'}),
                ('MCE', {'unbound', 'unselectable', 'must-understand'}),
                ('XSD', {'broken-selected','mixed-vocabulary','layout-root','unused-layout-structure'})
            ] if label in names), 'structure')
            row = observe(rows, key, pack(files), expected, files, relations, stage)
            if stage != 'OPC':
                changed = [i for i, name in enumerate(files, 1) if files[name] != samples[base][name]]
                ensure(changed == [row.get('part')], 'wrong diagnostic part: ' + key)
            counts['negative'] += 1
            # A fresh CLI, not evidence for same-worker recovery or another document.
            normal = samples[base]
            observe(rows, key + '/retry', pack(normal), 'strict', normal, relations)
            counts['recovered'] += 1

    ensure(counts == {'mce': 6, 'negative': 83, 'recovered': 83}, 'control counts')
    for key, row in rows.items():
        ensure(row['status'] == row['expected'] and row.get('stage') == row.get('expected_stage'),
               f'{key}: {row}')
    initial = originals(rows)
    report = dict(loader=digest(CLI.read_bytes()), early=len(EARLY), compact=len(COMPACT),
                  **counts, selected=len(selected), initial=initial, measurements=rows)
    REPORT.write_text(json.dumps(report, indent=2) + '\n')
    print('R2: early 3, compact 6, MCE 6, selected 2, rejected 83, fresh CLI retries 83')
    print('Initial:', initial)


if __name__ == '__main__':
    main()
