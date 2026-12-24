"""A8: development-only, pinned synthetic packages. No input paths or display API."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

from load_summary import ROOT, OFFICE, diagnostic
from a8_controls import replay

FIXTURES = ROOT/'tests/fixtures/office-testset'
# Freeze identities independently of file names and order.
# The A8 Python diagnostics retain their own 48-entry cap. The engine
# now reaches OPC for this pinned 51-entry input.
DIAGNOSTIC_ONLY_SKIP = '6875b1047d670902470878404008fe2f22925376610e9ce358d34597a486b0d1'
PINS = {
    '189e01f6f957162068da542ca195aa401a87e9888fd23bf4e2be01b02737ae5d': ('DOCX', 'document-background'),
    '28e617cdca7170d2d2ca08d233ac06e0be5e7481e8e39b45437e66456369a021': ('XLSX', 'chart-xml-limit'),
    '31dd0f6cb4c952828d82b64c52dcadb0a9a111ab2a0b3fb9b37d0f6021b82fa0': ('XLSX', 'strict'),
    DIAGNOSTIC_ONLY_SKIP: ('PPTX', 'override-without-part'),
    '6cb576b86c98b94f9c57b25c3fd0ba929de45f55feef3dcddfb4d7c73d0dbc72': ('PPTX', 'override-without-part'),
    '7cf89562cb8952b5fbd1d1d63d1e8534d89ce4833f055fe698e14aff96097978': ('XLSX', 'external-target'),
    '8042790fd584d8ab29f4db2f6120d5da7998e3d77816ad2bca0090365c4b3916': ('PPTX', 'override-without-part'),
    '824202517372f54384ef88da5d40f7680611702433f34f52a74030e5194699e6': ('DOCX', 'external-target'),
    'a214c5e35e1ab9f9518924e6daa04431065276c23b822bac120d468e5b84dc1a': ('XLSX', 'strict'),
    'af4dfc3a897766feb72ede9fe997baee47261c140f0e8d31f38e2d508cebbb11': ('PPTX', 'override-without-part'),
    'b0b9c633ebbc077a81969257270a51d52ac9cfd26e5971854f4ee1388078bf79': ('DOCX', 'strict'),
    'ce752afd93cfe085193537a5824d3bc0b8845bdcb78b35dcf2034abaa7294de7': ('DOCX', 'update-fields'),
}
INPUT = 16 << 20
MAX_PART = 2 << 20
MAX_TOTAL = 24 << 20


def inputs():
    if FIXTURES.is_symlink():
        raise ValueError
    for path in FIXTURES.rglob('*'):
        if path.is_symlink():
            raise ValueError
        if path.suffix.lower() in ('.docx', '.xlsx', '.pptx'):
            if not path.is_file():
                raise ValueError
            with path.open('rb') as stream:
                yield stream.read(INPUT + 1)


def pinned(source):
    blobs = {}
    for data in source:
        h = sha256(data).hexdigest()
        if len(data) > INPUT or h not in PINS or h in blobs:
            raise ValueError
        blobs[h] = data
    if blobs.keys() != PINS.keys():
        raise ValueError
    return blobs


def unpack(data):
    # Only after full SHA verification. In particular never extract a 51-member package.
    if len(data) > INPUT:
        return None
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 48 or sum(i.file_size for i in entries) > MAX_TOTAL:
            return None
        if len({i.filename.lower() for i in entries}) != len(entries):
            raise ValueError
        for info in entries:
            if info.file_size > MAX_PART or len(info.filename.encode()) > 192:
                return None
            if info.flag_bits & ~0x800 or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                raise ValueError
        return {i.filename: archive.read(i) for i in entries}


def pack(parts):
    out = BytesIO()
    with ZipFile(out, 'w') as archive:
        for name, data in parts.items():
            archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    return out.getvalue()


def native(args, data):
    return subprocess.run(args, input=data, capture_output=True, check=True, timeout=15).stdout


def observe(data):
    result = json.loads(native([OFFICE, '--summary'], data))
    stage, reason, part = diagnostic(result)
    detail = result.get('detail') or {}
    return dict(stage=stage, reason=reason, part=part or detail.get('ordinal'),
                part_name=detail.get('part_name'), a0=detail.get('a0'),
                rule=detail.get('rule'), relationship=detail.get('relationship'))


def word_stop(data, parts, row):
    # A9: fixed Transitional serializer only. Confirm the byte offset using
    # the host's strict error witness; never copy source text into a report.
    if row['stage'] != 'Structure' or row['a0'] or not row['part']:
        return
    path = list(parts)[row['part'] - 1]
    if path not in ('word/document.xml', 'word/settings.xml', 'word/numbering.xml'):
        return
    error = json.loads(native([OFFICE], data))
    if (set(error) != {'stage', 'status', 'part', 'byte'} or
            diagnostic(error) != (row['stage'], row['reason'], row['part'])):
        raise ValueError
    row['part_name'] = path
    for part, tag, code, rule in [
            ('word/document.xml', b'<w:background ', 'U14', 'document-background'),
            ('word/document.xml', b'<w:ind ', 'U15', 'paragraph-indent'),
            ('word/settings.xml', b'<w:updateFields', 'U10', 'update-fields')]:
        if path == part and parts[path].startswith(tag, error['byte']):
            row.update(a0=code, rule=rule, byte=error['byte'])
            break


def contrast(kind, parts):
    data = pack(parts)
    row = observe(data)
    if kind == 'DOCX':
        word_stop(data, parts, row)
    elif kind == 'PPTX' and row['stage'] == 'Structure' and row['part'] and not row['a0']:
        path = 'ppt/presentation.xml'
        if list(parts)[row['part'] - 1] == path:
            error = json.loads(native([OFFICE], data))
            if (set(error) != {'stage', 'status', 'part', 'byte'} or
                    diagnostic(error) != (row['stage'], row['reason'], row['part'])):
                raise ValueError
            for name in ('p:notesMasterIdLst', 'p:notesMasterId'):
                if parts[path].startswith((f'<{name}>'.encode(), f'<{name} '.encode()), error['byte']):
                    row.update(part_name=path, element=name, byte=error['byte'])
                    break
    return row


def structures(parts, findings):
    # Independent L2 checks. This stricter profile is not an office::read verdict.
    from a8_scan import label
    blocked = {x['part'] for x in findings if x['a0'] in {'S06', 'K03'}}
    roles = {'word/document.xml': 'Document', 'worksheets': 'Worksheet', 'slides': 'Slide',
             'slideLayouts': 'Layout', 'slideMasters': 'Master', 'theme': 'Theme'}
    result = []
    for index, (path, data) in enumerate(parts.items(), 1):
        if label(path, index) in blocked:
            continue
        role = roles.get(path) or roles.get(path.split('/')[-2] if '/' in path else '')
        if role and path.endswith('.xml') and len(data) <= 1 << 20:
            value = native([OFFICE.with_name('inspect'), 'Transitional', role], data).decode().strip()
            if value not in ('ok', 'invalid', 'unsupported', 'forbidden', 'limit'):
                raise ValueError
            result.append(dict(part=label(path, index), role=role, result=value))
    return result


# A read alone never establishes the model or the rendered result.
DISPLAY_EVIDENCE = {
    'a214c5e35e1ab9f9518924e6daa04431065276c23b822bac120d468e5b84dc1a': 'A7-positive',
    'b0b9c633ebbc077a81969257270a51d52ac9cfd26e5971854f4ee1388078bf79': 'A10-positive',
}


def audit(source=None):
    from a8_scan import scan
    from measure_stops import expected_row, classify
    blobs = pinned(inputs() if source is None else source)
    positive, = (blobs[h] for h, evidence in DISPLAY_EVIDENCE.items() if evidence == 'A7-positive')
    theme = unpack(positive)['xl/theme/theme1.xml']
    rows = []
    counts = Counter()
    layers = {k: Counter() for k in ('original', 'static', 'controls')}
    opened = 0
    for h, (kind, expected) in PINS.items():
        original = observe(blobs[h])
        parts = unpack(blobs[h])
        if kind == 'DOCX' and parts is not None:
            word_stop(blobs[h], parts, original)
        # Compare exactly the fields available to A8. A13 also checks XML offsets,
        # direct vs inferred evidence and compatible reads on its own run.
        baseline = expected_row(h, 'strict', 'originals', current=True)
        if (baseline['rule'] or baseline['reason']) != expected:
            raise ValueError
        for key in ('mode', 'element', 'source', 'position_note'):
            del baseline[key]
        if baseline['byte'] is None or not (kind == 'DOCX' and baseline['stage'] == 'Structure'):
            del baseline['byte']
        change = classify(baseline, dict(original, sha256=h))
        success = original['stage'] == 'Read'
        opened += success
        if (parts is None) != (h == DIAGNOSTIC_ONLY_SKIP):
            raise ValueError
        findings = scan(parts) if parts else []
        isolated = structures(parts, findings) if parts else []
        controls = []
        # Keep the Word controls for comparison after the original opens.
        if (parts and change == 'unchanged' and
                ((success and (kind == 'DOCX' or h.startswith('31dd0f6c'))) or (not success and not original['a0'].startswith('S')))):
            controls = replay(kind, parts, lambda d: contrast(kind, d), theme)
        if not success:
            for name, group in [('original', [original]), ('static', findings), ('controls', controls)]:
                layers[name].update({item['a0'] for item in group if item['a0']})
            counts.update({v['a0'] for v in [original, *findings, *controls] if v['a0']})
        positive_id = DISPLAY_EVIDENCE.get(h, 'unassessed') if change == 'unchanged' else 'unassessed'
        rows.append(dict(sha256=h, format=kind, original=original, static=findings, change=change,
                         members=len(parts) if parts else None,
                         xml_parts=sum(k.endswith(('.xml', '.rels')) for k in parts) if parts else 0,
                         isolated=isolated, controls=controls,
                         model=positive_id if success else 'blocked',
                         layout_and_display=positive_id if success else 'unassessed'))
    changes = {row['change'] for row in rows} - {'unchanged'}
    verdict = 'reject' if changes & {'lost-read', 'safety-regression'} else 'review' if changes else 'pass'
    return dict(total=len(rows), opened=opened, verdict=verdict, affected=dict(sorted(counts.items())),
                by_evidence=layers, documents=rows)


if __name__ == '__main__':
    try:
        if len(sys.argv) != 1:
            raise ValueError
        result = audit()
        print(json.dumps(result, indent=2, sort_keys=True))
        sys.exit({'pass': 0, 'review': 2, 'reject': 1}[result['verdict']])
    except Exception:
        sys.exit('A8 unavailable: check pinned fixtures and native examples.')
