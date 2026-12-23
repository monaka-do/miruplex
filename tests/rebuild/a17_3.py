"""A17-3. Synthetic SpreadsheetML controls. No recalculation, no Office automation."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
import measure_excel as x

BOOK, FIRST, SECOND = 'xl/workbook.xml', 'xl/worksheets/sheet1.xml', 'xl/worksheets/sheet2.xml'
STYLES = 'xl/styles.xml'
MC = 'http://schemas.openxmlformats.org/markup-compatibility/2006'
DATA = ('<dataValidations count="1"><dataValidation type="whole" operator="between" sqref="A1:A3">'
        '<formula1>1</formula1><formula2>10</formula2></dataValidation></dataValidations>')
LOCAL = '<definedName name="Rate" localSheetId="0">Sheet!$A$1</definedName>'
GLOBAL = '<definedName name="Rate">Other!$B$1</definedName>'
BASIC = '<c r="A1"><v>1234</v></c>'


def package(*, cell=BASIC, styles='', names='', second='', extra='', attrs='', before=''):
    raw = x.book(False, rows=f'<row r="1">{cell}</row>', suffix=extra)
    with ZipFile(BytesIO(raw)) as z:
        parts = {k:z.read(k).decode() for k in z.namelist()}
    parts[FIRST] = parts[FIRST].replace('><sheetData>', attrs + '>' + before + '<sheetData>')
    ct = '[Content_Types].xml'
    links = 'xl/_rels/workbook.xml.rels'

    def add(key, kind, body, no):
        parts[ct] = parts[ct].replace('</Types>', f'<Override PartName="/{key}" ContentType="{x.TYPE}{kind}+xml"/></Types>')
        parts[links] = parts[links].replace('</Relationships>', x.link(kind, key[3:], no) + '</Relationships>')
        parts[key] = body

    if second:
        parts[BOOK] = parts[BOOK].replace('</sheets>', '<sheet name="Other" sheetId="7" r:id="rId2"/></sheets>')
        add(SECOND, 'worksheet', f'<worksheet xmlns="{x.X}"><sheetData><row r="1">{second}</row></sheetData></worksheet>', 2)
    if names:
        parts[BOOK] = parts[BOOK].replace('</workbook>', f'<definedNames>{names}</definedNames></workbook>')
    if styles:
        add(STYLES, 'styles', styles, 3)
    data = BytesIO()
    with ZipFile(data, 'w') as z:
        for path, body in parts.items():
            z.writestr(ZipInfo(path), body, compress_type=ZIP_DEFLATED)
    return data.getvalue()


def style(code='', inherited=False, align='', reference=164):
    fmt = f'<numFmts count="1"><numFmt numFmtId="164" formatCode="{code}"/></numFmts>' if code else ''
    idx = reference if code else 0
    parent, direct = (idx, 0) if inherited else (0, idx)
    return (f'<styleSheet xmlns="{x.X}">{fmt}'
            '<fonts count="1"><font><sz val="11"/></font></fonts>'
            '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
            '<borders count="1"><border/></borders>'
            f'<cellStyleXfs count="1"><xf numFmtId="{parent}"/></cellStyleXfs>'
            f'<cellXfs count="1"><xf xfId="0" numFmtId="{direct}" applyNumberFormat="{int(not inherited)}">'
            f'{align}</xf></cellXfs></styleSheet>')


def name_case(names=GLOBAL + LOCAL, formula='Rate'):
    return package(names=names, cell=f'<c r="A1"><v>3</v></c><c r="B1"><f>{formula}</f><v>57</v></c>',
                   second='<c r="A1"><f>rate</f><v>67</v></c><c r="B1"><v>4</v></c>', styles=style())


def aligned(indent):
    return style(align=f'<alignment horizontal="left" indent="{indent}"/>')


def small_font(n, mixed=False):
    xml = aligned(n).replace('val="11"', 'val="8"')
    if mixed:
        xml = xml.replace('fonts count="1"', 'fonts count="2"').replace(
            '</fonts>', '<font><sz val="11"/></font></fonts>').replace(
            '<xf xfId="0"', '<xf xfId="0" fontId="1" applyFont="1"')
    return xml


def display_cases():
    for fmt, number, value, name in (('#,##0', '1234', '1,234', 'group'), ('0.0%', '0.125', '12.5%', 'percent')):
        for parent in (False, True):
            cell = f'<c r="A1"><v>{number}</v></c>'
            yield name + ('-parent' if parent else '-direct'), package(styles=style(fmt, parent), cell=cell), value
    for n in (0, 1):
        yield f'indent-{n}', package(styles=aligned(n)), '1234'
    for n in (0, 1):
        yield f'indent-small-{n}', package(styles=small_font(n)), '1234'


def cases():
    yield from display_cases()
    yield 'indent-mixed-1', package(styles=small_font(1, mixed=True)), '1234'
    normal = small_font(1, mixed=True).replace(
        '<xf numFmtId="0"', '<xf fontId="1" numFmtId="0"').replace(
        '</styleSheet>', '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    yield 'indent-normal-1', package(styles=normal), '1234'
    yield 'name', name_case(), ['3', '57', '67', '4']
    yield 'name-reversed', name_case(LOCAL + GLOBAL), ['3', '57', '67', '4']
    yield 'validation', package(extra=DATA), '1234'
    yield 'validation-styled', package(extra=DATA, styles=style()), '1234'
    ns = f' xmlns:mc="{MC}" xmlns:u="urn:a173"'
    yield 'ignored-extension', package(attrs=ns + ' mc:Ignorable="u"', before='<u:omit/>', styles=style()), '1234'
    yield 'unknown-mandatory', package(attrs=ns + ' mc:MustUnderstand="u"', before='<u:omit/>', styles=style()), None
    yield 'duplicate', name_case(GLOBAL + LOCAL + LOCAL.replace('Rate','RATE')), None
    yield 'external', name_case(GLOBAL + LOCAL.replace('Sheet!', '[file]Sheet!')), None
    yield 'external-formula', name_case(formula='[file]Sheet!A1'), None
    yield 'bad-reference', package(styles=style('#,##0', reference=166)), None
    yield 'unsupported-format', package(styles=style('0.000')), None
    yield 'bad-whole', package(extra=DATA.replace('>1<','>run()<'), styles=style()), None
    yield 'indent-invalid', package(styles=aligned(-1)), None
    yield 'scope-only', name_case(LOCAL), None
    yield 'scope-range', name_case(GLOBAL + LOCAL.replace('Id="0"', 'Id="2"')), None
    yield 'missing-sheet', name_case(GLOBAL + LOCAL.replace('Sheet!', 'Unknown!')), None
    yield 'validation-reference', package(extra=DATA.replace('A1:A3', 'A0:A3')), None
    yield 'validation-count', package(extra=DATA.replace('count="1"', 'count="2"')), None
    yield 'group-builtin', package(styles=style().replace('numFmtId="0" apply', 'numFmtId="3" apply')), '1,234'
    yield 'group-round', package(styles=style('#,##0'), cell=BASIC.replace('1234','-999999.5')), '-1,000,000'


def check(office):
    failures = []
    for name, data, expected in cases():
        pair = [x._run(office, data, mode) for mode in (False, True)]
        doc = pair[0]
        try:
            assert pair[0] == pair[1]
            if expected is None:
                invalid = {'duplicate','bad-reference','indent-invalid','scope-only','scope-range',
                           'missing-sheet','validation-reference','validation-count'}
                assert doc['stage'] == ('Mce' if name == 'unknown-mandatory' else 'Structure')
                assert doc['status'] == ('invalid' if name in invalid else 'unsupported')
                assert not doc.get('pages')
            else:
                assert doc['status'] == 'strict'
                items = [i for page in doc['pages'] for i in page['items']]
                assert [i['text'] for i in items] == ([expected] if isinstance(expected,str) else expected)
                if name.startswith('name'):
                    with ZipFile(BytesIO(data)) as z:
                        xml = z.read(BOOK)
                    for index, definition in [(1, LOCAL), (2, GLOBAL)]:
                        assert items[index]['origin']['definedName'] == [3, xml.index(definition.encode()), True]
                elif name.startswith('indent-'):
                    assert items[0]['rect'] == [0,0,64,20]
                    if name.endswith('-1'):
                        size = 8 if 'small' in name or 'mixed' in name else 11
                        assert items[0]['indent'] == [size * 4 / 3, False, False]
                    else:
                        assert 'indent' not in items[0]
                elif name.startswith(('group','percent')):
                    assert items[0]['origin']['format'][2]
        except (AssertionError, KeyError, IndexError):
            failures.append(name)
        print(name, sha256(data).hexdigest(), doc.get('stage'), doc['status'], 'FAIL' if name in failures else 'OK')
    assert not failures, failures


if __name__ == '__main__':
    if not __debug__:
        sys.exit('A17-3 requires assertions')
    check(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'target/rebuild-vertical/debug/examples/office')
