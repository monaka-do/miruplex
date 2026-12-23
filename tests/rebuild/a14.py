"""Replay A13's pinned Excel pairs and check more than admission."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
import measure_excel as excel


def projection(doc):
    return (doc['status'] == 'strict',
            [(i['row'], i['col'], i['text'], i['rect'])
             for page in doc.get('pages', []) for i in page['items']])


def nonempty_sst(office):
    # A real shared string selects the original X2 geometry even without styles.
    failures = []
    for cell, row, col, size in [('AZ1', 1, 52, [3328, 24]), ('A171', 171, 1, [64, 3420])]:
        rows = f'<row r="{row}"><c r="{cell}" t="s"><v>0</v></c></row>'
        stream = BytesIO()
        with ZipFile(BytesIO(excel.book(True, rows=rows))) as source, ZipFile(stream, 'w') as target:
            for item in source.infolist():
                data = source.read(item)
                if item.filename == 'xl/sharedStrings.xml':
                    data = f'<sst xmlns="{excel.X}"><si><t>x</t></si></sst>'.encode()
                target.writestr(item, data)
        rect = [(col - 1) * 64, (row - 1) * 20, 64, 20]
        for compatible in (False, True):
            doc = excel._with_diagnostics(office, stream.getvalue(), compatible)
            if (projection(doc) != (True, [(row, col, 'x', rect)])
                    or doc['pages'][0]['size'] != size):
                failures.append((cell, compatible, doc.get('stage'), doc['status']))
    assert not failures, failures


def controls(office):
    nonempty_sst(office)
    for extended in (False, True):
        def inspect(**kw):
            return excel._with_diagnostics(office, excel.book(extended, **kw), False)

        longer = inspect(name='X' * 33)
        assert longer['status'] == 'strict' and excel._diagnostic(longer, 'sheet-name') == 'invalid'
        for args, stage, status in [
            (excel.base(-1), 'Structure', 'invalid'),
            (excel.base(4294967295), 'Layout', 'unsupported'),
            (excel.cells('<c><f>[book]Sheet!A1</f><v>17</v></c>'), 'Structure', 'unsupported'),
            (excel.cells('<c r="XFD1"><v>7</v></c><c t="b"><v>0</v></c>'), 'Structure', 'invalid'),
        ]:
            doc = inspect(**args)
            assert (doc['stage'], doc['status']) == (stage, status) and not doc.get('pages')
        assert excel._diagnostic(doc, 'cell-address') == 'invalid'
        assert excel._diagnostic(doc, 'cell-value') == 'valid'
        hidden = inspect(rows='<row hidden="1"><c><v>7</v></c></row>'
                              '<row><c t="b"><v>0</v></c></row>')
        assert projection(hidden) == (True, [(2, 1, 'FALSE', [0, 0, 80, 24])])
        assert projection(inspect(**excel.base(8))) == (True, [(1, 1, '7', [0, 0, 61, 28])])
        multiple = inspect(sid=65535, **excel.margin(49), **excel.base(256))
        assert multiple['status'] == 'strict'
        assert all(excel._diagnostic(multiple, key) == 'invalid'
                   for key in ('sheet-id', 'page-margin', 'sheet-format'))


def check(office):
    controls(office)
    rows, diagnostics = excel.measure(office, diagnostics_enabled=True)
    for path in ('excel-simple', 'excel-book'):
        iso = [r['rule'] for r in rows if r['path'] == path and r['axis'] == 'iso' and r['result'] == 'pass']
        admission = [r['rule'] for r in rows if r['path'] == path and r['axis'] == 'office' and r['result'] == 'pass']
        passed = [r['rule'] for r in diagnostics if r['path'] == path and r['result'] == 'pass']
        print(path, 'ISO', len(iso), 'Office diagnosis', len(passed), 'admission', admission)
    inputs = [{}] + [args for _, _, _, iso, ms in excel.RULES
                     for args, _, _ in iso[2] + ms[2]]
    assert len(inputs) == 27
    differing = []
    for n, args in enumerate(inputs):
        simple, detail = [excel._run(office, excel.book(extended, **args), False)
                          for extended in (False, True)]
        if projection(simple) != projection(detail):
            differing.append(n)
    assert not differing, differing
    assert all(r['result'] == 'pass' for r in rows if r['axis'] == 'iso' or
               r['rule'] in {'cell-address', 'column-width', 'cell-value'})
    names = [r for r in rows if r['axis'] == 'office' and r['rule'] == 'sheet-name']
    assert len(names) == 2 and all(r['result'] == 'gap' and r['observed'] == '受理 → 受理' for r in names)
    assert len(diagnostics) == 18 and all(r['result'] == 'pass' for r in diagnostics)


if __name__ == '__main__':
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'target/rebuild-vertical/debug/examples/office')
