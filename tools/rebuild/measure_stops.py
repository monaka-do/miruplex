"""A13. Pinned original outcomes and independent byte-level contrasts for 440523f."""
from hashlib import sha256
from io import BytesIO
import re
from zipfile import ZipFile, ZipInfo

from audit_stops import DIAGNOSTIC_ONLY_SKIP, PINS, inputs, pinned, unpack
from load_summary import ROOT, diagnostic
from measure_live import run as run_cli

# Keep the A8 identity check, independently of future changes to A8 expected stops.
IDENTITY = '7e41f9f84e0a185322994ab463a792919003740b9a5cf6fcd50edc81a844841a'
FIXTURES = ROOT / 'tests/fixtures'
X = '40cc3a87dccce8c681e8c4071d1d70e453a6ec8f6c3ea1d114e9e9a0f7109775'
P = 'a3ae9e37ccd771862eb68796ce2c7343dad6cf68d3f3a6fd765216d8471bdc96'
X_EDIT = '00370a1d909a00c02b3e422a5947852b4b8f23c1c80d675478eca4cc4534d4a8'
P_EDIT = 'a5345e89228b7af3b23990cc6491f3fd249b66f13fd9eb2cdef15205360756fc'

# reason, part number, part name, relationship type, byte, tag, A0, rule, origin.
# Null location for a package-level diagnostic never means byte zero of XML.
U03 = ('Opc.invalid', 1, '[Content_Types].xml', None, None, None,
       'U03', 'override-without-part', 'direct')
READ = ('strict', None, None, None, None, None, None, None, 'direct')
ORIGINALS = {
    '189e01f6': ('Structure.unsupported', 2, 'word/document.xml', None, 2352, 'w:background',
                 'U14', 'document-background', 'inferred'),
    '28e617cd': ('Opc.unsupported', 9, 'xl/drawings/drawing1.xml', 'drawing', None, None,
                 'U05', 'drawing-without-picture', 'direct'),
    '31dd0f6c': ('Zip.unsupported', 10, 'xl/drawings/vmlDrawing1.vml', None, None, None,
                 'U02', 'vml-part', 'direct'),
    '6875b104': U03,
    '6cb576b8': U03,
    '7cf89562': ('Zip.unsupported', 11, 'xl/drawings/vmlDrawing1.vml', None, None, None,
                 'U02', 'vml-part', 'direct'),
    '8042790f': U03,
    '82420251': ('Opc.forbidden', 1, 'word/_rels/document.xml.rels', 'hyperlink', 1165,
                 'Relationship', 'S04', 'external-target', 'direct'),
    'a214c5e3': READ,
    'af4dfc3a': U03,
    'b0b9c633': READ,
    'ce752afd': ('Structure.unsupported', 16, 'word/settings.xml', None, 1287,
                 'w:updateFields', 'U10', 'update-fields', 'inferred'),
}
CONTRASTS = {
    X: ('Structure.unsupported', 8, 'xl/styles.xml', None, 2078, 'alignment',
        'U18', 'cell-xf', 'direct'),
    X_EDIT: ('Structure.unsupported', 4, 'xl/worksheets/sheet1.xml', None, 7271,
             'dataValidations', 'U17', 'sheet-data-validations', 'inferred'),
    P: ('Structure.unsupported', 36, 'ppt/slides/slide1.xml', None, 288, 'p:bgPr',
        'U21', 'slide-background', 'inferred'),
    P_EDIT: ('Structure.unsupported', 36, 'ppt/slides/slide1.xml', None, 430, 'p:cNvSpPr',
             'U21', 'nonvisual-shape-properties', 'inferred'),
}


def require(ok):
    if not ok:
        raise ValueError('A13 stop evidence mismatch')


def contrasts():
    # Only these two known serializer outputs can be modified, never a testset original.
    for path, before, after, part, pattern, n in (
        ('iso-refresh/W6-intake.xlsx', X, X_EDIT, 'xl/styles.xml', b' indent="1"', 8),
        ('compat/gradients.pptx', P, P_EDIT, 'ppt/slides/slide1.xml', b'<p:bg>.*?</p:bg>', 1),
    ):
        data = (FIXTURES / path).read_bytes()
        require(sha256(data).hexdigest() == before)
        yield data
        parts = unpack(data)
        require(parts is not None)
        parts[part], count = re.subn(pattern, b'', parts[part], flags=re.S)
        require(count == n)
        # Fixed timestamps and STORE make the input ID independent of time and zlib.
        out = BytesIO()
        with ZipFile(out, 'w') as archive:
            for name, raw in parts.items():
                archive.writestr(ZipInfo(name), raw)
        require(sha256(out.getvalue()).hexdigest() == after)
        yield out.getvalue()


def observe(office, data, mode):
    compatible = mode == 'compatible'
    summary = run_cli(office, data, '--summary-compatible' if compatible else '--summary')
    stage, reason, index = diagnostic(summary, compatible)
    detail = summary.get('detail') or {}
    digest = sha256(data).hexdigest()
    row = dict(sha256=digest, mode=mode, stage=stage, reason=reason, part=index or detail.get('ordinal'),
               part_name=detail.get('part_name'), relationship=detail.get('relationship'),
               a0=detail.get('a0'), rule=detail.get('rule'), source='direct', byte=None, element=None,
               position_note='read-success' if stage == 'Read' else 'package-before-xml-location')
    if reason == 'compatible':
        row['rule'] = summary['compatibility']['rule']
    if stage == 'Read' or index is None:
        return row

    # Bind the native XML offset to the original bytes. No XML text enters the report.
    full = run_cli(office, data, *(['--compatible'] if compatible else []))
    require(set(full) == {'stage', 'status', 'part', 'byte'})
    require(diagnostic(full, compatible) == (stage, reason, index))
    parts = unpack(data)
    if parts is None and digest == DIAGNOSTIC_ONLY_SKIP and compatible:
        # A8 still skips this archive. Verify only the indicated XML member
        # of the hash-pinned original, never unpack the whole 51-entry file.
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            require(len(entries) == 51 and index in (7,13,15,17,21,29,48))
            info = entries[index - 1]
            part = info.filename
            if index == 7:
                # A21: preserve historical observations without inferring a tag.
                require(part == 'ppt/presentation.xml' and info.file_size == 4236)
                require(full['byte'] == 0 and not detail and archive.read(info).startswith(b'<?xml '))
                row.update(part_name=part, byte=0, position_note='xml-declaration')
                return row
            expected = {13: ('ppt/slideLayouts/slideLayout2.xml', 2109),
                        15: ('ppt/slideLayouts/slideLayout3.xml', 2921),
                        17: ('ppt/slides/slide1.xml', 2423),
                        21: ('ppt/slides/slide2.xml', 9257),
                        29: ('ppt/slides/slide4.xml', 30114),
                        48: ('ppt/charts/chart1.xml', 7186)}
            require((part, info.file_size) == expected[index])
            parts = {part:archive.read(info)}
    else:
        require(parts is not None and 1 <= index <= len(parts))
        part = list(parts)[index-1]
    offset = full['byte']
    require(type(offset) is int and 0 <= offset < len(parts[part]))
    require(not detail or (detail['part_name'], detail['ordinal']) == (part, index))
    # A28-24/25: binary media have no XML tag at offset zero. Restrict
    # this evidence to the original archives and exact, verified media.
    media = {
        '8042790fd584d8ab29f4db2f6120d5da7998e3d77816ad2bca0090365c4b3916':
            (33, 'ppt/media/Slide-1-image-1.png', 93536, bytes.fromhex('89504e470d0a1a0a')),
        'af4dfc3a897766feb72ede9fe997baee47261c140f0e8d31f38e2d508cebbb11':
            (29, 'ppt/media/image-1-1.jpg', 66194, bytes.fromhex('ffd8ff')),
    }
    if compatible and reason == 'Structure.limit' and digest in media:
        ordinal, name, size, signature = media[digest]
        require((index, part, offset, len(parts[part])) == (ordinal, name, 0, size))
        require(parts[part].startswith(signature))
        row.update(part_name=part, byte=offset, position_note='binary-media')
        return row
    match = re.compile(rb'<([a-zA-Z0-9:]+)(?=[\s/>])').match(parts[part], offset)
    require(match is not None)
    tag = match[1].decode('ascii')
    row.update(part_name=part, byte=offset, element=tag, position_note=None)
    # Only infer for exact pinned inputs and verified part/tag pairs, never from a
    # generic unsupported status or a missing expected direct diagnostic.
    if not detail and reason == 'Structure.unsupported':
        expected = CONTRASTS.get(digest) or ORIGINALS[digest[:8]]
        if expected[-1] == 'inferred' and (part, tag) == (expected[2], expected[5]):
            row.update(a0=expected[6], rule=expected[7], source='inferred')
    return row


def measure(office, reverse=False):
    blobs = pinned(inputs())
    require(sha256(''.join(sorted(blobs)).encode()).hexdigest() == IDENTITY)
    jobs = [('originals', blobs[h], mode) for mode in ('strict', 'compatible') for h in sorted(blobs)]
    jobs.extend(('contrasts', data, 'strict') for data in contrasts())
    report = {'originals': [], 'contrasts': []}
    for group, data, mode in reversed(jobs) if reverse else jobs:
        report[group].append(observe(office, data, mode))
    for rows in report.values():
        rows.sort(key=lambda r: (r['sha256'], r['mode']))
    return report


# Approved current-only observations. Keep the 440523f contracts above intact.
CURRENT_STOPS = {
    # A21. txBox now reaches wrap="none" in the pinned background-free copy.
    P_EDIT: ('Structure.unsupported', 36, 'ppt/slides/slide1.xml', None, 637,
             'a:bodyPr', None, None, 'direct'),
    # A17-1. Part 1 §§12.3.3, 12.3.24 and Part 4:2026 §19.5.2.12.
    # A17-2 §§18.3.1.36, 20.5.2.33. Drawing edges now lead to the
    # actual chart XML budget or a sheet extension, never a substituted image.
    '28e617cd': ('Xml.limit', 7, 'xl/charts/chart1.xml', None, 106344, 'c:pt',
                 'S06', 'chart-xml-limit', 'direct'),
    '31dd0f6c': READ,  # A24. Historical ORIGINALS remain pinned.
    '7cf89562': ('Opc.forbidden', 17, 'xl/worksheets/_rels/sheet1.xml.rels', 'hyperlink',
                 140, 'Relationship', 'S04', 'external-target', 'direct'),
    # A17-3. §§18.8.1 and 18.3.1.32–33. Both reach the list rule directly.
    X: ('Structure.unsupported', 4, 'xl/worksheets/sheet1.xml', None, 7271,
        'dataValidations', 'U17', 'sheet-data-validations', 'direct'),
    X_EDIT: ('Structure.unsupported', 4, 'xl/worksheets/sheet1.xml', None, 7271,
             'dataValidations', 'U17', 'sheet-data-validations', 'direct'),
}


# A16-1. Only current compatible reads. No inferred safety ID for an opaque error.
MASTER_STOPS = {
    '6875b104': ('compatible', None, None, None, None, None, None,
                 'P-MASTER-OVERRIDE-01/1.0', 'direct'),
    '6cb576b8': ('compatible', None, None, None, None, None, None,
                 'P-MASTER-OVERRIDE-01/1.0', 'direct'),
    '8042790f': ('Structure.limit', 33, 'ppt/media/Slide-1-image-1.png', None,
                 0, None, None, None, 'direct'),
    'af4dfc3a': ('Structure.limit', 29, 'ppt/media/image-1-1.jpg', None,
                 0, None, None, None, 'direct'),
}


def expected_row(h, mode, group, *, current):
    identity = h[:8] if group == 'originals' else h
    expected = ORIGINALS[identity] if group == 'originals' else CONTRASTS[identity]
    if current:
        expected = CURRENT_STOPS.get(identity, expected)
        if group == 'originals' and mode == 'compatible':
            expected = MASTER_STOPS.get(identity, expected)
    reason, part, name, link, byte, element, code, rule, source = expected
    stage = 'Read' if reason in ('strict', 'compatible') else reason.split('.')[0]
    note = 'read-success' if stage == 'Read' else 'package-before-xml-location'
    if byte is not None:
        note = 'xml-declaration' if byte == 0 and element is None else None
    if reason == 'Structure.limit' and identity in ('8042790f', 'af4dfc3a'):
        note = 'binary-media'
    return dict(sha256=h, mode=mode, stage=stage, reason=reason, part=part,
                part_name=name, relationship=link, byte=byte, element=element,
                a0=code, rule=rule, source=source, position_note=note)


def classify(expected, observed):
    """Classify an exact mismatch. Neither more reads nor a later stop approves it."""
    if expected == observed:
        return 'unchanged'
    # Both new media stops are hard refusals, even without an A0 ID.
    if (expected['reason'] == 'Structure.limit' or (expected['a0'] or '').startswith('S') or
            (expected['sha256'].startswith('8042790f') and observed.get('stage') == 'Read')):
        return 'safety-regression'
    if expected['stage'] == 'Read':
        if observed.get('reason') != expected['reason'] or observed.get('stage') != 'Read':
            return 'lost-read'
        return 'evidence-changed'
    if observed.get('stage') == 'Read':
        return 'new-read'
    return 'stop-changed'


def validate(report, *, current=True):
    """Apply the reference expectations separately from collecting observations."""
    require(sha256(''.join(sorted(PINS)).encode()).hexdigest() == IDENTITY)
    require(set(report) == {'originals', 'contrasts'})
    for group, hashes, modes in [('originals', PINS, ('strict', 'compatible')),
                                  ('contrasts', CONTRASTS, ('strict',))]:
        remaining = {(h, mode) for h in hashes for mode in modes}
        for row in report[group]:
            key = (row['sha256'], row['mode'])
            require(key in remaining)
            remaining.remove(key)
            h = key[0]
            expected = expected_row(h, key[1], group, current=current)
            if current and row != expected:
                raise ValueError(f'A13 stop evidence mismatch: {h} {key[1]} {classify(expected, row)}')
            require(row == expected)
        require(not remaining)
