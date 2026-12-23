"""A17-1: private Transitional notes. Do not print the contents of the package."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/rebuild'))
from measure_excel import book, X, REL, TYPE, rels, link

AUTHOR = 'A171PrivateAuthor'
BODY = 'A171PrivateText'
SHEET = 'xl/worksheets/sheet1.xml'
RELS = 'xl/worksheets/_rels/sheet1.xml.rels'
VML = 'xl/drawings/vmlDrawing1.vml'
COMMENTS = 'xl/comments1.xml'
CT = '[Content_Types].xml'
LEGACY = '<legacyDrawing r:id="rId1"/>'
MIME = 'application/vnd.openxmlformats-officedocument.vmlDrawing'
BINARY = ROOT/'target/rebuild-vertical/debug/examples/office'


def check(ok, label):
    if not ok:
        raise ValueError(label)


def digest(data):
    return sha256(data).hexdigest()


def pack(files):
    out = BytesIO()
    with ZipFile(out, 'w') as archive:
        for name, payload in files.items():
            archive.writestr(ZipInfo(name), payload, compress_type=ZIP_DEFLATED)
    return out.getvalue()


def fixture(count, notes=True, shared=False):
    rows = '<row r="1"><c r="A1"><v>7</v></c></row>'
    if count == 2:
        rows += '<row r="3"><c r="C3"><v>9</v></c></row>'
    with ZipFile(BytesIO(book(shared, rows=rows))) as package:
        files = {n: package.read(n).decode() for n in package.namelist()}
    files[SHEET] = files[SHEET].replace('<worksheet ', f'<worksheet xmlns:r="{REL}" ')
    if not notes:
        return files
    files[CT] = files[CT].replace('</Types>',
        f'<Default Extension="vml" ContentType="{MIME}"/>'
        f'<Override PartName="/{COMMENTS}" ContentType="{TYPE}comments+xml"/></Types>')
    files[SHEET] = files[SHEET].replace(
        '</worksheet>', LEGACY + '</worksheet>')
    files[RELS] = rels(link('vmlDrawing', '../drawings/vmlDrawing1.vml'),
                       link('comments', '../comments1.xml', 2))
    comments = shapes = authors = ''
    for i, ref in enumerate(('A1', 'C3')[:count]):
        authors += f'<author>{AUTHOR}{i}</author>'
        comments += f'<comment ref="{ref}" authorId="{i}"><text><t>{BODY}{i}</t></text></comment>'
        shapes = (f'<v:shape id="s{i}" style="visibility:hidden">'
                  f'<x:ClientData ObjectType="Note"><x:Row>{2*i}</x:Row>'
                  f'<x:Column>{2*i}</x:Column></x:ClientData></v:shape>') + shapes
    files[COMMENTS] = (f'<comments xmlns="{X}"><authors>{authors}</authors>'
                       f'<commentList>{comments}</commentList></comments>')
    files[VML] = ('<xml xmlns:v="urn:schemas-microsoft-com:vml" '
                  f'xmlns:x="urn:schemas-microsoft-com:office:excel">{shapes}</xml>')
    return files


def rejected():
    files = fixture(2)
    for name, part, before, after in [
        ('coordinate', VML, '2</x:Column>', '1</x:Column>'),
        ('missing-link', SHEET, 'rId1', 'rId9'),
        ('author', COMMENTS, 'authorId="1"', 'authorId="2"'),
        ('button', VML, '"Note"', '"Button"'),
        ('script', VML, '</xml>', '<script>globalThis.a171=1</script></xml>'),
        ('external', RELS, 'Target="../comments1.xml"', 'TargetMode="External" Target="https://example.invalid/"'),
        ('visible', VML, 'visibility:hidden', 'visibility:visible'),
        ('visible-element', VML, '</x:ClientData>', '<x:Visible/></x:ClientData>'),
        ('ambiguous', VML, 'visibility:hidden', 'visibility:hidden;visibility:visible'),
        ('unmarked', VML, ' style="visibility:hidden"', ''),
        ('duplicate-shape', VML, 'id="s1"', 'id="s0"'),
        ('duplicate-cell', COMMENTS, 'ref="C3"', 'ref="A1"'),
        ('duplicate-drawing', SHEET, LEGACY, LEGACY*2),
        ('unused', SHEET, LEGACY, ''),
        ('inside-sheetData', SHEET, '</sheetData>' + LEGACY, LEGACY + '</sheetData>'),
        ('type', CT, MIME, TYPE + 'comments+xml'),
        ('fake-namespace', VML, 'office:excel', 'office:word'),
        ('element', COMMENTS, '</text>', '<script/></text>'),
        ('event', VML, '<v:shape ', '<v:shape onclick="globalThis.a171=1" '),
        ('overflow', VML, '2</x:Row>', '1048576</x:Row>'),
    ]:
        check(before in files[part], name)
        yield name, pack({**files, part: files[part].replace(before, after, 1)})
    yield 'wrong-order', pack({**files, SHEET: files[SHEET].replace(LEGACY, '').replace(
        '<sheetData>', LEGACY + '<sheetData>')})
    yield 'no-pair', pack({k: v for k, v in files.items() if k not in (RELS, COMMENTS, VML, CT)}
                          | {CT: fixture(2, False)[CT]})
    misplaced = files.copy()
    misplaced['xl/_rels/workbook.xml.rels'] = misplaced['xl/_rels/workbook.xml.rels'].replace(
        '</Relationships>', link('comments', 'comments1.xml', 3) + '</Relationships>')
    misplaced[RELS] = rels(link('vmlDrawing', '../drawings/vmlDrawing1.vml'))
    yield 'wrong-owner', pack(misplaced)
    yield 'orphan', pack({**files, 'xl/drawings/extra.vml': files[VML]})


def invoke(binary, payload, *args):
    result = subprocess.run([binary, *args], input=payload, capture_output=True, timeout=12)
    check(result.returncode == 0 and not result.stderr, 'native failure')
    doc = json.loads(result.stdout)
    check(not any(marker in json.dumps(doc) for marker in (AUTHOR, BODY)), 'private value in report')
    return doc


def run(binary):
    records = {}
    for count in (1, 2):
        for shared in (False, True):
            key = f'cells-{count}-shared-{int(shared)}'
            base, data = (pack(fixture(count, notes, shared)) for notes in (False, True))
            for args in ([], ['--compatible']):
                before = invoke(binary, base, *args)
                check(before['status'] == 'strict', 'control')
                doc = invoke(binary, data, *args)
                check(doc['status'] == 'strict' and doc['load'] == 'strict' and doc['retained'],
                      (key, doc.get('stage'), doc['status']))
                check(doc['pages'] == before['pages'], key)
                check([i['text'] for i in doc['pages'][0]['items']] == ['7', '9'][:count], key)
            records[key] = [digest(data), digest(base)]
    for name, data in rejected():
        for args in ([], ['--compatible']):
            doc = invoke(binary, data, *args)
            check(not doc.get('pages') and 'load' not in doc, name)
            if name in ('visible', 'visible-element'):
                check(doc['status'] == 'unsupported', name)
            if name == 'external':
                summary = invoke(binary, data, '--summary')
                check(summary['detail']['a0'] == 'S04', name)
        records[name] = [digest(data), doc['stage'], doc['status']]
    return records


if __name__ == '__main__':
    print(json.dumps(run(Path(sys.argv[1]) if len(sys.argv) > 1 else BINARY), indent=2))
