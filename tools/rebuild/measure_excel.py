"""A13. Live SpreadsheetML probes for the two Transitional reader paths.

The two suites differ only in the presence of an empty Shared String Table
and its declaration and relationship. Never read Excel files from disk.
"""
import hashlib
import io
import zipfile

from measure_live import run as run_cli

X = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006'
TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'
SOURCE = 'src/rebuild/src/package/office/'
# SHA-256 of the ordered concatenation of the 54 hex digests, including
# one accepted control per route. This pins the inputs, never the answers.
PIN = '2f2fdfae73775ebaf185cae567f02a9484d6a12c1ad3b6cd73c0a672d7d37996'


def link(kind, target, index=1):
    return f'<Relationship Id="rId{index}" Type="{REL}/{kind}" Target="{target}"/>'


def rels(*links):
    return f'<Relationships xmlns="{PKG}/relationships">{"".join(links)}</Relationships>'


def book(extended=True, name='Sheet', sid=1, prefix='',
         rows='<row r="1"><c r="A1"><v>7</v></c></row>', suffix=''):
    types = (f'<Types xmlns="{PKG}/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             f'<Override PartName="/xl/workbook.xml" ContentType="{TYPE}sheet.main+xml"/>'
             f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{TYPE}worksheet+xml"/>')
    links = [link('worksheet', 'worksheets/sheet1.xml')]
    if extended:
        types += f'<Override PartName="/xl/sharedStrings.xml" ContentType="{TYPE}sharedStrings+xml"/>'
        links.append(link('sharedStrings', 'sharedStrings.xml', 2))
    parts = {
        '[Content_Types].xml': types + '</Types>',
        '_rels/.rels': rels(link('officeDocument', 'xl/workbook.xml')),
        'xl/workbook.xml': (
            f'<workbook xmlns="{X}" xmlns:r="{REL}"><bookViews><workbookView/></bookViews>'
            f'<sheets><sheet name="{name}" sheetId="{sid}" r:id="rId1"/></sheets></workbook>'),
        'xl/_rels/workbook.xml.rels': rels(*links),
        'xl/worksheets/sheet1.xml': (
            f'<worksheet xmlns="{X}">{prefix}<sheetData>{rows}</sheetData>{suffix}</worksheet>'),
    }
    if extended:
        parts['xl/sharedStrings.xml'] = f'<sst xmlns="{X}"/>'
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        for key, value in parts.items():
            archive.writestr(zipfile.ZipInfo(key), value, compress_type=zipfile.ZIP_DEFLATED)
    return stream.getvalue()


def cells(xml):
    return dict(rows=f'<row r="1">{xml}</row>')


def width(w):
    return dict(prefix=f'<cols><col min="1" max="1" width="{w}" customWidth="1"/></cols>')


def margin(v):
    return dict(suffix=f'<pageMargins left="{v}" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>')


def frozen(loc):
    return dict(prefix='<sheetViews><sheetView workbookViewId="0"><pane state="frozen" '
                       f'activePane="bottomRight" xSplit="1" ySplit="1"{loc}/></sheetView></sheetViews>')


def base(w):
    return dict(prefix=f'<sheetFormatPr baseColWidth="{w}" defaultRowHeight="21"/>')


def numbered(r):
    return f'<row r="{r}"><c r="A{r}"><v>{r}</v></c></row>'


def cell_positions(items):
    return ','.join(f"{i['row']}/{i['col']}={i['text']}" for i in items)


def size(n):
    return lambda items: f"{items[0]['rect'][n]:g}px"


def value(items):
    return items[0]['text']


def case(inputs, goal, read=None):
    return inputs, goal, read


def ok(**kw):
    return case(kw, '受理')


def no(**kw):
    return case(kw, '非受理')


# Each entry describes an ISO case followed by the corresponding MS note.
# The Office input tests require both halves of a boundary pair.
addr = cells('<c><v>1</v></c><c r="C1"><v>2</v></c><c><v>3</v></c>')
address = case(addr, '1/1=1,1/3=2,1/4=3', cell_positions)
name32 = dict(name='X' * 32)
RULES = [
    ('sheet-name', 'book.rs:170', 'name',
        ('18.2.19', 'シート名が一意の英字32文字（ST_Xstring）', [ok(**name32)]),
        ('2.1.578', 'a シート名が英字31文字と32文字の順', [ok(name='X' * 31), no(**name32)])),
    ('sheet-id', 'book.rs:175', 'sheetId',
        ('18.2.19', '一意のsheetId=65535（unsignedInt）', [ok(sid=65535)]),
        ('2.1.578', 'b sheetIdが65534と65535の順', [ok(sid=65534), no(sid=65535)])),
    ('cell-address', 'book/grid.rs:299', 'c/@r',
        ('18.3.1.4', 'セル参照を省略、C1、省略の順で指定（行/列=値）', [address]),
        ('2.1.590', 'c 先頭の省略と明示したC1直後の省略（行/列=値）', [address])),
    ('column-width', 'book/grid.rs:196', 'width',
        ('18.3.1.13', '幅8.7109375の列を最大数字幅7pxで換算', [case(width(8.7109375), '61px', size(2))]),
        ('2.1.598', 'c 列幅が255と256の順', [ok(**width(255)), no(**width(256))])),
    ('page-margin', 'book/grid.rs:115', 'left',
        ('18.3.1.62', '左印刷余白49インチ（double）、読込のみ', [ok(**margin(49))]),
        ('2.1.637', 'a 左印刷余白が48.99と49インチの順', [ok(**margin(48.99)), no(**margin(49))])),
    ('frozen-pane', 'book/grid.rs:79', 'topLeftCell',
        ('18.3.1.66', '固定枠で任意属性topLeftCellを省略、読込のみ', [ok(**frozen(""))]),
        ('2.1.640', 'a 固定枠でtopLeftCellをB2指定と省略の順',
         [ok(**frozen(' topLeftCell="B2"')), no(**frozen(""))])),
    ('row-index', 'book/grid.rs:268', 'row/@r',
        ('18.3.1.73', '連続する2行で行番号を省略（行/列=値）',
         [case(dict(rows='<row><c><v>1</v></c></row><row><c><v>2</v></c></row>'), '1/1=1,2/1=2', cell_positions)]),
        ('2.1.644', 'a 行番号が1→2と2→1の順',
         [ok(rows=numbered(1) + numbered(2)), no(rows=numbered(2) + numbered(1))])),
    ('sheet-format', 'book/grid.rs:241', 'baseColWidth',
        ('18.3.1.81', 'baseColWidth=8と既定行高21ptを指定。96dpiの行高', [case(base(8), '28px', size(3))]),
        ('2.1.650', 'b baseColWidthが255と256の順', [ok(**base(255)), no(**base(256))])),
    ('cell-value', 'book/value.rs:189,224', 'v',
        ('18.3.1.96', '式1+1の最終保存値17を再計算せず参照',
         [case(cells('<c r="A1"><f>1+1</f><v>17</v></c>'), '17', value)]),
        ('2.1.660', 'b 真偽値1を表示し、範囲外の2は非受理',
         [case(cells('<c r="A1" t="b"><v>1</v></c>'), 'TRUE', value), no(**cells('<c r="A1" t="b"><v>2</v></c>'))])),
]

ATTRIBUTES = {rule: attribute for rule, _, attribute, _, _ in RULES}


def _run(office, data, compatible):
    return run_cli(office, data, *(('--compatible', ) if compatible else ()))


def _with_diagnostics(office, data, compatible):
    result = _run(office, data, compatible)
    flag = '--excel-diagnostics-compatible' if compatible else '--excel-diagnostics'
    checked = run_cli(office, data, flag)
    observations = checked.pop('office_diagnostics', {})
    if checked != result:
        raise ValueError('Excel diagnostic mode changed reader output')
    return dict(result, office_diagnostics=observations)


def _diagnostic(doc, rule):
    """Independent evidence only. A13 provides no validity oracle in the binary.

    A14 can supply per-rule observations via office_diagnostics. A generic
    rejection, a missing check or a finding on another attribute never counts.
    """
    checks = doc.get('office_diagnostics', {})
    if rule not in checks:
        return 'unimplemented'
    finding = checks[rule]
    if finding.get('attribute') != ATTRIBUTES[rule] or type(finding.get('valid')) is not bool:
        return 'malformed'
    return 'valid' if finding['valid'] else 'invalid'


def _observe(doc, expected, read):
    if doc['status'] != 'strict':
        # Existing A12 probes measure admission, not a specific Office error.
        rejected = doc['stage'] == 'Structure' and doc['status'] in ('invalid', 'unsupported')
        return doc['stage'] + '.' + doc['status'], expected == '非受理' and rejected
    if (doc['kind'] != 'excel' or doc['model']['profile'] != 'Transitional'
            or not doc['retained'] or len(doc['pages']) != 1 or not doc['pages'][0]['items']):
        raise ValueError('missing Excel witness')
    observed = read(doc['pages'][0]['items']) if read else '受理'
    return observed, expected == observed


def _ordered(seq, reverse):
    return reversed(seq) if reverse else iter(seq)


def measure(office, reverse=False, diagnostics_enabled=False):
    """Replay all 27 inputs per path in both modes, retaining canonical order."""
    run = _with_diagnostics if diagnostics_enabled else _run
    rows = []
    diagnostics = []
    digests = []
    for extended in _ordered([True, False], reverse):
        path = 'excel-book' if extended else 'excel-simple'
        probes = [('control', 'baseline', '', '', '', [ok()])]
        for rule, location, _, iso, ms in RULES:
            probes.append(('iso', rule, location, *iso))
            probes.append(('office', rule, location, *ms))

        for axis, rule, location, clause, subject, cases in _ordered(probes, reverse):
            observations = []
            for args, target, read in _ordered(cases, reverse):
                data = book(extended, **args)
                digest = hashlib.sha256(data).hexdigest()
                digests.append(digest)
                pair = {mode: run(office, data, mode) for mode in _ordered([False, True], reverse)}
                if pair[False] != pair[True]:
                    raise ValueError('unexpected Excel mode divergence')
                actual, passed = _observe(pair[False], target, read)
                if axis == 'control':
                    if not passed or cell_positions(pair[False]['pages'][0]['items']) != '1/1=7':
                        raise ValueError('Excel control rejected')
                    continue
                diagnostic = _diagnostic(pair[False], rule) if axis == 'office' else None
                observations.append((digest, target, actual, passed, diagnostic))
            if axis == 'control':
                continue

            inputs, expected, observed, passes, checks = zip(*_ordered(observations, reverse))
            row = dict(path=path, axis=axis, rule=rule, clause=clause, subject=subject,
                       expected=' → '.join(expected), observed=' → '.join(observed),
                       result='pass' if all(passes) else 'gap', inputs=list(inputs),
                       location=SOURCE + (location if extended else 'sheets.rs:65'))
            rows.append(row)
            if axis == 'office':
                wanted = tuple('invalid' if v == '非受理' else 'valid' for v in expected)
                diagnostics.append(dict(path=path, rule=rule, clause=clause, inputs=list(inputs),
                                        attribute=ATTRIBUTES[rule], expected=list(wanted),
                                        observed=list(checks), result='pass' if wanted == checks else 'gap'))

    if hashlib.sha256(''.join(_ordered(digests, reverse)).encode()).hexdigest() != PIN:
        raise ValueError('Excel input drift')
    return list(_ordered(rows, reverse)), list(_ordered(diagnostics, reverse))
