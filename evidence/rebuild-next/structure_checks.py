"""L2 1.2 追加対照。合成部品限定。MCE・型付き出力の内容・L3 以降は別検査。"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

DOCS = Path(__file__).resolve().parents[2] / 'docs/rebuild'
sys.path.insert(0, str(DOCS))
import contracts as ref

ROOTS = {'Document': ('w', 'document'), 'Worksheet': ('s', 'worksheet'),
         'Slide': ('p', 'sld'), 'Layout': ('p', 'sldLayout')}
ROLES = {'w': ['Document'], 's': ['Worksheet'], 'p': ['Slide', 'Layout']}


def controls(profile, fixtures):
    """基本範囲は XSD と完全一致。周辺機能は範囲外なら unsupported に限り別計上。"""
    def parts(key):
        return fixtures[profile + '/' + key]['parts']

    def ns(k, version=profile):
        return ref.VOCAB[version].format(ref.NAMES[k])

    other, = set(ref.VOCAB) - {profile}
    document, = parts('w/explicit')
    sheet, = parts('s/implicit')
    slide, layout = parts('p/explicit')
    for role, xml in zip(ROOTS, [document, sheet, slide, layout], strict=True):
        k, _ = ROOTS[role]
        yield role, 'other-edition', xml.replace(ns(k), ns(k, other))
        yield role, 'unknown-root', xml.replace(ns(k), 'urn:other')
    yield 'Slide', 'role-swap', layout
    yield 'Layout', 'role-swap', slide

    def changes(role, xml, *edits):
        for label, old, new in edits:
            if old not in xml or old == new:
                raise ValueError((role, label))
            yield role, label, xml.replace(old, new, 1)

    def values(role, xml, label, old, candidates):
        head, _ = old.split('=')
        for index, value in enumerate(candidates):
            yield from changes(role, xml, (f'{label}-{index}', old, f'{head}="{value}"'))

    # Word. ST_DecimalNumber は整数。意味上の範囲はここで制限しない。
    span = '<w:gridSpan w:val="1"/>'
    yield from changes('Document', document,
        ('missing-pr', '<w:tblPr/>', ''),
        ('order', '<w:tblPr/><w:tblGrid>' + '<w:gridCol w:w="1000"/>' * 3 + '</w:tblGrid>',
                  '<w:tblGrid>' + '<w:gridCol w:w="1000"/>' * 3 + '</w:tblGrid><w:tblPr/>'),
        ('empty-cell', '<w:tc><w:p>', '<w:tc/><w:tc><w:p>'),
        ('repeat-span', span, span * 2),
        ('missing-val', span, '<w:gridSpan/>'),
        ('bare-val', 'w:val', 'val'),
        ('alias-val', 'w:val', f'xmlns:q="{ns("w")}" q:val'),
        ('mixed-val', 'w:val', f'xmlns:q="{ns("w", other)}" q:val'),
        ('mixed-span', '<w:gridSpan', f'<w:gridSpan xmlns:w="{ns("w", other)}"'),
        ('extension/space', '<w:t>L', '<w:t xml:space="preserve"> L '),
        ('extension/invalid-space', '<w:t>L', '<w:t xml:space="yes">L'),
        ('many-runs', '</w:r>', '</w:r><w:r/><w:r><w:t/><w:t>文</w:t></w:r>'),
        ('nested-table', '<w:tc><w:p>', '<w:tc><w:tbl><w:tblPr/><w:tblGrid/></w:tbl><w:p>'),
        ('empty-space', span, '<w:gridSpan w:val="1"> </w:gridSpan>'),
        ('optional-width', ' w:w="1000"', ''),
        ('extension/paragraph-properties', '<w:p>', '<w:p><w:pPr/>'))
    yield 'Document', 'empty-document', f'<doc:document xmlns:doc="{ns("w")}"/>'
    yield from values('Document', document, 'span', 'w:val="1"',
                      ['0', '-2', ' +002&#9;', '9' * 45, '', '1.0', '1 0', '２', '+', '1\u00a0'])
    yield from values('Document', document, 'width', 'w:w="1000"',
                      ['0', '-0', '-1', str(2**64 - 1), str(2**64),
                       '12.5pt', '-2cm', '2.px', ' 1pt '])

    # Excel. CT_Row.r と CT_Cell.r は同名の別型。t は token ではなく string。
    yield from changes('Worksheet', sheet,
        ('repeat-data', '<sheetData>', '<sheetData/> <sheetData>'),
        ('content', '<sheetData>', '<sheetData>1'),
        ('non-xml-space', '<sheetData>', '<sheetData>&#160;'),
        ('alias', '<c r="C7"/>', f'<z:c xmlns:z="{ns("s")}" r="C7"/>'),
        ('qualified-address', 'r="C7"', f'xmlns:z="{ns("s")}" z:r="C7"'),
        ('mixed-row', '<row>', f'<row xmlns="{ns("s", other)}">'),
        ('reset', '<c r="C7"/>', '<c xmlns="" r="C7"/>'),
        ('unknown', '<row>', '<row xmlns="urn:other">'),
        ('unknown-attribute', '<row>', '<row xmlns:q="urn:other" q:r="8">'),
        ('repeat-value', '<v>0</v>', '<v>0</v><v>1</v>'),
        ('child-of-value', '<v>0</v>', '<v><c/></v>'),
        ('empty-value', '<v>0</v>', '<v/>'),
        ('non-numeric', '<v>0</v>', '<v>NaN &amp; 文字</v>'),
        ('extension/formula', '<v>0</v>', '<f>1</f><v>0</v>'),
        ('extension/reversed-formula', '<v>0</v>', '<v>0</v><f>1</f>'))
    yield 'Worksheet', 'missing-data', f'<worksheet xmlns="{ns("s")}"/>'
    yield 'Worksheet', 'empty-data', f'<worksheet xmlns="{ns("s")}"><sheetData/></worksheet>'
    unsigned = ['0', ' +0004&#10;', '-0', str(2**32 - 1), str(2**32), '-1', '1.0', '0' * 48 + '7']
    yield from values('Worksheet', sheet, 'row', 'r="7"', unsigned)
    yield from values('Worksheet', sheet, 'address', 'r="C7"', ['A0', '', ' Z ', 'Q9'])
    for index, value in enumerate(['b', 'd', 'e', 'inlineStr', 'n', 's', 'str', ' n ', 'N', 'number']):
        yield from changes('Worksheet', sheet, (f'type-{index}', '<c>', f'<c t="{value}">'))
    for value in ['255', '256']:
        yield from changes('Worksheet', sheet,
            ('outline-' + value, '<row>', f'<row outlineLevel="{value}">'))

    for attr, candidates in [
        ('ht', ['0', '-.5', '1.', '+1.3E-5', 'NaN', 'INF', '-INF', 'inf', '+INF', '1E--1', '1_2']),
        ('spans', ['', '1:3 5:6', 'none']),
    ]:
        for index, value in enumerate(candidates):
            yield from changes('Worksheet', sheet, (f'{attr}-{index}', '<row>', f'<row {attr}="{value}">'))

    # XML Schema Part 2 §3.2.5.1。libxml2 2.13.8 は指数数字なしを受理する。
    for index, value in enumerate(['1e', '1e+', '1e-']):
        yield from changes('Worksheet', sheet, (f'empty-exponent-{index}', '<row>', f'<row ht="{value}">'))

    # Presentation / Drawing. 役割の取り違えは単体 XSD だけでは検出できない。
    yield 'Slide', 'renamed-prefix', slide.replace('<p:', '<pp:').replace('</p:', '</pp:').replace('xmlns:p=', 'xmlns:pp=')
    yield from changes('Slide', slide,
        ('empty-shape-props', '<p:spPr><a:solidFill><a:srgbClr val="CC0000"/></a:solidFill></p:spPr>', '<p:spPr/>'),
        ('missing-nvpr', '<p:nvPr/>', ''),
        ('missing-id', ' id="1"', ''),
        ('missing-name', ' name="group"', ''),
        ('missing-ph', '<p:ph type="ctrTitle" idx="4"/>', ''),
        ('implicit-ph', ' type="ctrTitle" idx="4"', ''),
        ('explicit-ph', 'type="ctrTitle" idx="4"', 'type="obj" idx="0"'),
        ('missing-body', '<a:bodyPr/>', ''),
        ('empty-text', '<a:t>TITLE</a:t>', '<a:t/>'),
        ('missing-text', '<a:t>TITLE</a:t>', ''),
        ('mixed-dml', ns('a'), ns('a', other)),
        ('wrong-text-uri', '<a:t>TITLE</a:t>', '<p:t>TITLE</p:t>'),
        ('empty-fill', '<a:srgbClr val="CC0000"/>', ''),
        ('duplicate-color', '</a:solidFill>', '<a:srgbClr val="0000FF"/></a:solidFill>'),
        ('empty-nofill-space', '<a:solidFill><a:srgbClr val="CC0000"/></a:solidFill>', '<a:noFill> </a:noFill>'),
        ('no-fill', '<a:solidFill><a:srgbClr val="CC0000"/></a:solidFill>', '<a:noFill/>'),
        ('choice-fill', '<a:solidFill>', '<a:noFill/><a:solidFill>'),
        ('repeat-fill', '</a:solidFill>', '</a:solidFill><a:solidFill><a:srgbClr val="111111"/></a:solidFill>'))
    for index, value in enumerate(['true', 'false', ' 0 ', '1', 'on', 'FALSE', '2']):
        yield from changes('Slide', slide, (f'show-{index}', '<p:sld ', f'<p:sld show="{value}" '))
    for value in [0, 1, 16, 17]:
        yield from changes('Slide', slide, (f'columns-{value}', '<a:bodyPr/>', f'<a:bodyPr numCol="{value}"/>'))
    yield from values('Slide', slide, 'color', 'val="CC0000"',
                      [' aAbBcC ', '00fF09', '#ffffff', '123', '00000000', '00 11 22', 'ZZ1122'])
    yield from values('Slide', slide, 'idx', 'idx="4"', unsigned)
    yield from values('Slide', slide, 'placeholder', 'type="ctrTitle"', [' title ', 'body', 'obj', 'bad'])
    yield from changes('Layout', layout,
        ('wrong-attribute', '<p:sldLayout ', '<p:sldLayout show="0" '),
        ('group-transform', '<p:grpSpPr/>',
         '<p:grpSpPr><a:xfrm><a:chExt cx="10" cy="10"/></a:xfrm></p:grpSpPr>'),
        ('shape-transform', '</a:xfrm>', '<a:chExt cx="10" cy="10"/></a:xfrm>'),
        ('missing-off-y', ' y="457200"', ''),
        ('missing-ext-cy', ' cy="914400"', ''),
        ('missing-prst', ' prst="rect"', ''),
        ('unknown-prst', 'prst="rect"', 'prst="rectangle"'),
        ('optional-avlst', '<a:avLst/>', ''),
        ('reverse-transform', '<a:off x="914400" y="457200"/><a:ext cx="3657600" cy="914400"/>',
                              '<a:ext cx="3657600" cy="914400"/><a:off x="914400" y="457200"/>'),
        ('repeat-geom', '</a:prstGeom>', '</a:prstGeom><a:prstGeom prst="rect"/>'),
        ('nonrect', 'prst="rect"', 'prst="ellipse"'))
    yield from values('Layout', layout, 'offset', 'x="914400"',
                      ['-27273042329601', '-27273042329600', '27273042316900', '27273042316901',
                       '-1.5cm', '+1pt', '2px', '1.0', ' +23 ', ' -1pt '])
    yield from values('Layout', layout, 'extent', 'cx="3657600"',
                      ['-1', '0', '27273042316900', '27273042316901', '1cm'])


def run(binary, profile, role, xml):
    proc = subprocess.run([binary, profile, role], input=xml.encode(), capture_output=True, timeout=5)
    status = proc.stdout.strip().decode('ascii')
    if proc.returncode or proc.stderr or status not in ('ok', 'invalid', 'unsupported', 'limit', 'forbidden'):
        raise RuntimeError('Unexpected CLI output or failure')
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path, nargs='?', help='省略時は補助 XSD と対照自体だけを検査')
    parser.add_argument('xsd_root', type=Path)
    args = parser.parse_args()
    hashes = {str(f.relative_to(args.xsd_root)): sha256(f.read_bytes()).hexdigest()
              for f in sorted(args.xsd_root.glob('*/*.xsd'))}
    if hashes != json.loads((DOCS / 'xsd-sha256.json').read_text()):
        raise ValueError('Unreviewed schema files')
    raw = (DOCS / 'fixtures.json').read_bytes()
    if sha256(raw).hexdigest() != 'b5999ce991f065d52a67e8be7bb45fa4774b2a8902937b86318f1dcd860fdd0d':
        raise ValueError('Unreviewed fixtures')
    fixtures = json.loads(raw)
    groups, extra, excluded = Counter(), Counter(), Counter()
    differences = []
    oracle_differences = Counter()
    matched = Counter()
    for profile in ref.VOCAB:
        schemas = ref.schemas((args.xsd_root / ('OfficeOpenXML-XMLSchema-' + profile)).resolve())

        def check(role, name, xml):
            k, local = ROOTS[role]
            _, result = ref.inspect([xml], schemas[k])
            expected_root = '{' + ref.VOCAB[profile].format(ref.NAMES[k]) + '}' + local
            if ref.ET.fromstring(xml.encode()).tag != expected_root:
                if name == 'role-swap' and result != 'ok':
                    raise ValueError('Swap must pass the standalone schema')
                result = 'invalid'
            if name.startswith('empty-exponent-') and result == 'ok':
                oracle_differences[name] += 1
                result = 'invalid'
            if args.binary:
                actual = run(args.binary.resolve(), profile, role, xml)
                if actual == 'unsupported' and name.startswith('extension/'):
                    excluded[role + '/' + name[10:] + '/' + result] += 1
                elif actual != result:
                    differences.append((profile, role, name, result, actual))
                elif not name.startswith('empty-exponent-') or name not in oracle_differences:
                    matched['fixture-parts' if name.startswith('fixture/') else 'extra-' + actual] += 1
            return result

        for key, fixture in fixtures.items():
            version, k, name = key.split('/')
            if profile != version or fixture['expected']['xml'] != 'ok':
                continue
            statuses = [check(role, 'fixture/' + name, xml)
                        for role, xml in zip(ROLES[k], fixture['parts'], strict=True)]
            result = 'invalid' if 'invalid' in statuses else 'ok'
            if result != fixture['expected']['structure']:
                raise ValueError(key)
            groups[result] += 1
        seen = set()
        for role, name, xml in controls(profile, fixtures):
            if (role, name) in seen:
                raise ValueError((role, name))
            seen.add((role, name))
            extra[check(role, name, xml)] += 1
    if groups != {'ok': 22, 'invalid': 6}:
        raise ValueError(groups)
    print('libxml2', '.'.join(map(str, ref.ET.LIBXML_VERSION)), 'groups', dict(groups),
          'extra expected', dict(extra), 'oracle ok vs spec invalid', dict(oracle_differences))
    if args.binary:
        print('CLI matched', dict(matched), 'excluded', dict(excluded), 'unexpected', len(differences))
    for item in differences:
        print(*item)
    return int(bool(differences))


if __name__ == '__main__':
    sys.exit(main())
