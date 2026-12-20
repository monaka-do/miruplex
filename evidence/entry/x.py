"""X1 independent fixtures for the next stage, no engine imports or user input."""
from hashlib import sha256
import json
from pathlib import Path
import sys

from lxml import etree as ET

ROOT = Path(__file__).resolve().parents[2]
NS = {
    'Strict': 'http://purl.oclc.org/ooxml/{}/',
    'Transitional': 'http://schemas.openxmlformats.org/{}/2006/',
}
OPC = 'http://schemas.openxmlformats.org/package/2006/'
MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'
BOOK = 'xl/workbook.xml'
RELS = 'xl/_rels/workbook.xml.rels'
DATA = 'xl/worksheets/z.xml'
OTHER = 'xl/worksheets/a.xml'


def package(profile):
    ss = NS[profile].format('spreadsheetml') + 'main'
    r = NS[profile].format('officeDocument') + 'relationships'
    sheet = f'<worksheet xmlns="{ss}">'
    # Source order, relation order and sheetId order deliberately disagree.
    return {
        '[Content_Types].xml': f'<Types xmlns="{OPC}content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Override PartName="/{BOOK}" ContentType="{MIME}sheet.main+xml"/>'
            f'<Override PartName="/{DATA}" ContentType="{MIME}worksheet+xml"/>'
            f'<Override PartName="/{OTHER}" ContentType="{MIME}worksheet+xml"/></Types>',
        '_rels/.rels': f'<Relationships xmlns="{OPC}relationships">'
            f'<Relationship Id="shared" Type="{r}/officeDocument" Target="{BOOK}"/></Relationships>',
        BOOK: f'<workbook xmlns="{ss}" xmlns:r="{r}"><bookViews><workbookView/></bookViews>'
            '<sheets><sheet name="Main" sheetId="9" r:id="shared"/>'
            '<sheet name="Other" sheetId="3" r:id="later"/></sheets></workbook>',
        RELS: f'<Relationships xmlns="{OPC}relationships">'
            f'<Relationship Id="later" Type="{r}/worksheet" Target="worksheets/a.xml"/>'
            f'<Relationship Id="shared" Type="{r}/worksheet" Target="worksheets/z.xml"/></Relationships>',
        OTHER: sheet+'<sheetData><row><c><v>731</v></c></row></sheetData></worksheet>',
        DATA: sheet+'<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
            '<sheetData><row r="7"><c r="C7"/><c><v>0</v></c></row>'
            '<row><c><v>9</v></c></row></sheetData></worksheet>',
    }


def edit(files, path, old, new):
    if files[path].count(old) != 1:
        raise ValueError((path, old))
    return {**files, path:files[path].replace(old, new)}


def trials(profile):
    files = package(profile)
    zero, nine, later = 'Main/D7=0', 'Main/A8=9', 'Other/A1=731'
    all_values = [zero, nine, later]
    no_zero = [nine, later]
    yield 'sparse', files, all_values
    for name, path, before, after, expected in [
        ('explicit-zero', DATA, 'workbookViewId="0"', 'workbookViewId="0" showZeros="1"', all_values),
        ('no-zero', DATA, 'workbookViewId="0"', 'workbookViewId="0" showZeros="false"', no_zero),
        ('explicit-cell', DATA, '<c><v>0', '<c r="D7"><v>0', all_values),
        ('explicit-row', DATA, '<row>', '<row r="8">', all_values),
        ('height-inferred', DATA, '<row>', '<row ht="20" customHeight="1">', all_values),
        ('height-explicit', DATA, '<row>', '<row r="8" ht="20" customHeight="1">', all_values),
        ('hidden-row-nine', DATA, '<row>', '<row hidden="1">', [zero,later]),
        ('hidden-col-nine', DATA, '<sheetData>', '<cols><col min="1" max="2" hidden="1"/></cols><sheetData>', [zero,later]),
        ('hidden-row', DATA, '<row r="7">', '<row r="7" hidden="1">', no_zero),
        ('hidden-col', DATA, '<sheetData>', '<cols><col min="4" max="4" hidden="1"/></cols><sheetData>', no_zero),
        ('visible', BOOK, 'sheetId="3"', 'sheetId="3" state="visible"', all_values),
        ('unknown-state', BOOK, 'sheetId="3"', 'sheetId="3" state="unknown"', 'XSD'),
        ('bad-zero', DATA, 'workbookViewId="0"', 'workbookViewId="0" showZeros="no"', 'XSD'),
        ('two-v', DATA, '<v>0</v>', '<v>0</v><v>4</v>', 'XSD'),
        ('bad-view', DATA, 'workbookViewId="0"', 'workbookViewId="1"', 'reference'),
        ('bad-name', BOOK, 'name="Other"', 'name="Main"', 'reference'),
        ('bad-sheet-id', BOOK, 'sheetId="3"', 'sheetId="9"', 'reference'),
        ('dangling-id', BOOK, 'r:id="later"', 'r:id="missing"', 'reference'),
        ('wrong-owner', RELS, 'Id="shared"', 'Id="local"', 'reference'),
        ('mismatch', DATA, 'r="C7"', 'r="C8"', 'reference'),
        ('duplicate-cell', DATA, '<c><v>0', '<c r="C7"><v>0', 'reference'),
        ('duplicate-row', DATA, '<row>', '<row r="7">', 'reference'),
        ('bad-cell', OTHER, '<c>', '<c r="A0">', 'reference'),
        ('offscreen-duplicate', OTHER, '<c>', '<c r="XFD1"/><c r="XFD1">', 'reference'),
    ]:
        yield name, edit(files, path, before, after), expected
    for state in ('hidden', 'veryHidden'):
        hidden = edit(files, BOOK, 'sheetId="3"', f'sheetId="3" state="{state}"')
        yield state, hidden, [zero, nine]
        yield state+'-invalid', edit(hidden, OTHER, '<c>', '<c r="A0">'), 'reference'
    # Multiple workbook views are outside X1. No implicit choice of view.
    two = edit(files, BOOK, '<workbookView/>', '<workbookView/><workbookView/>')
    yield 'two-views', edit(two, DATA, '</sheetViews>',
                            '<sheetView workbookViewId="1" showZeros="0"/></sheetViews>'), 'unsupported'


def generate(root):
    pins = json.loads((ROOT/'docs/rebuild/xsd-sha256.json').read_text())
    for name, digest in pins.items():
        if sha256((root/name).read_bytes()).hexdigest() != digest:
            raise ValueError(name)
    rows = {}
    for profile in NS:
        path = root / ('OfficeOpenXML-XMLSchema-'+profile) / 'sml.xsd'
        schema = ET.XMLSchema(ET.parse(str(path), ET.XMLParser(no_network=True, resolve_entities=False)))
        for name, files, expected in trials(profile):
            key = profile+'/'+name
            parsed = {p: ET.fromstring(s.encode()) for p,s in files.items()}
            bad = [p for p in (BOOK, DATA, OTHER) if not schema.validate(parsed[p])]
            if bool(bad) != (expected == 'XSD') or len(bad)>1 or key in rows:
                raise ValueError((key, bad, schema.error_log.last_error))
            accept = isinstance(expected,list)
            rows[key] = dict(partsHash=sha256(json.dumps(files,sort_keys=True).encode()).hexdigest(),
                             smlXsdErrors=bad, load='strict' if accept else 'stop',
                             stop=None if accept else expected, visible=expected if accept else [])
    if len(rows)!=60 or sum(r['load']=='strict' for r in rows.values())!=28:
        raise ValueError('trial inventory')
    return rows


if __name__ == '__main__':
    print(json.dumps(generate(Path(sys.argv[1])), indent=2))
