"""Single-factor Word controls on the frozen synthetic quarter report."""
from io import BytesIO
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from formats import require, run, unpack

MAIN = 'word/document.xml'
STYLES = 'word/styles.xml'
HEADER = 'word/header1.xml'
FOOTER = 'word/footer1.xml'
THEME = 'word/theme/theme1.xml'
TITLE = '<w:rStyle w:val="ReportTitle"/>'
NAME = '第2四半期　直営店の営業報告'


def replace(parts, path, before, after, start=''):
    src = parts[path].decode()
    offset = src.index(start)
    require(before in src[offset:], path, before)
    parts[path] = (src[:offset] + src[offset:].replace(before, after, 1)).encode()


def evaluate(parts, key, status='strict', pages=2, location=None):
    archive = BytesIO()
    with ZipFile(archive, 'w', ZIP_DEFLATED) as dst:
        for name, data in parts.items():
            dst.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    result = run(archive.getvalue())
    require(result['status'] == status, key, result.get('stage'), result['status'])
    if location:
        path, at = location
        require(result['stage'] == 'Structure' and result['part'] == list(parts).index(path) + 1 and
                result['byte'] == at, key, result)
    if status != 'strict':
        require('pages' not in result and 'model' not in result, key)
        return []
    require(len(result['pages']) == pages, key)
    return [item for page in result['pages'] for item in page['items']]


def toggles(base, checks):
    # §17.7.3. Nearest explicit value inside a chain, not cumulative XOR.
    def flag(v):
        return '' if v is None else f'<w:vanish w:val="{v}"/>'

    for key, child, default, direct, hidden in [
        ('inherit', None, 0, None, True),
        ('repeat', 1, 0, None, True),
        ('cancel', 0, 0, None, False),
        ('defaults', 1, 1, None, True),
        ('direct-false', 1, 1, 0, False),
        ('direct-true', 0, 0, 1, True),
    ]:
        parts = base.copy()
        style = '<w:style w:type="character" w:customStyle="1" w:styleId="ReportTitle">'
        parent = '<w:style w:type="character" w:styleId="Parent"><w:rPr><w:vanish/></w:rPr></w:style>'
        replace(parts, STYLES, style, parent + style)
        replace(parts, STYLES, '<w:rPr>', '<w:basedOn w:val="Parent"/><w:rPr>' + flag(child), style)
        if default:
            slot = '<w:rPrDefault><w:rPr>'
            replace(parts, STYLES, slot, slot + flag(default))
        if direct is not None:
            replace(parts, MAIN, TITLE, TITLE + flag(direct))
        items = evaluate(parts, key, pages=1 if default else 2)
        require(sum(i['text'] == NAME for i in items) == int(not hidden), key)
        checks['vanish-' + key] = 'hidden' if hidden else 'shown'

    # §17.7.6. At the intersection, firstCol supersedes firstRow.
    for row, col in [(1, 0), (0, 1)]:
        parts = base.copy()
        key = f'corner-row{row}-col{col}'
        for rule, value in [('firstRow', row), ('firstCol', col)]:
            src = parts[STYLES].decode()
            index = src.index(f'<w:tblStylePr w:type="{rule}">', src.index('w:styleId="LightShading-Accent1"'))
            slot = src[index:src.index('<w:rPr>', index) + len('<w:rPr>')]
            replace(parts, STYLES, slot, slot + flag(value), 'w:styleId="LightShading-Accent1"')
        items = evaluate(parts, key)
        cells = [i['text'] for i in items if i['row'] == 1]
        require(cells[:2] == ['' if col else '対象月', '' if row else '計画'], key)
        checks[key] = 'firstCol precedence'


def drawing_ids(base, checks):
    """IDs are unique in a document per domain, regardless of which story owns an image."""
    frame, picture = '<wp:docPr ', '<pic:cNvPr '
    main = base[MAIN].decode()
    pos = main.index('<w:drawing>')
    block = main[main.rindex('<w:p>', 0, pos):main.index('</w:p>', pos) + 6]

    def slot(path, tag):
        return re.search(tag + r'id="[0-9]+"', base[path].decode()).group()

    for key, tag in [('frame', frame), ('picture', picture)]:
        parts = base.copy()
        replace(parts, HEADER, slot(HEADER, tag), slot(MAIN, tag))
        at = parts[HEADER].index(tag.encode()) + len(tag)
        evaluate(parts, key, 'invalid', location=(HEADER, at))
        checks['cross-story-' + key] = 'invalid at header id'

    # Two draws of the same resource are valid with distinct shape IDs.
    ids = [int(slot(path, tag).split('"')[1]) for path in (MAIN, HEADER, FOOTER)
           for tag in (frame, picture)]
    for key, duplicate in [('distinct-draws', None), ('duplicate-frame', frame), ('duplicate-picture', picture)]:
        parts = base.copy()
        extra = block
        for index, tag in enumerate((frame, picture), 1):
            if tag != duplicate:
                extra = extra.replace(slot(MAIN, tag), f'{tag}id="{max(ids) + index}"')
        replace(parts, MAIN, block, block + extra)
        if duplicate:
            at = parts[MAIN].rindex(duplicate.encode()) + len(duplicate)
            evaluate(parts, key, 'invalid', location=(MAIN, at))
            checks[key] = 'invalid at second id'
        else:
            items = evaluate(parts, key)
            require(len(items) == 70 and sum(bool(i['image']) for i in items) == 6, key)
            checks[key] = '6 visible images'


def word(inputs) -> dict[str, str]:
    base = unpack(inputs['quarter/sample.docx'])
    paths = [''] + list(base)
    checks = {}
    toggles(base, checks)

    for key, path, before, after, status in [
        ('embed-owner', HEADER, 'r:embed="rId1"', 'r:embed="rId11"', 'invalid'),
        ('wrong-kind', MAIN, 'w:type="default" r:id="rId10"', 'w:type="default" r:id="rId9"', 'invalid'),
        ('section-mode', MAIN, 'w:type="default" r:id="rId10"', 'w:type="even" r:id="rId10"', 'unsupported'),
        ('orphan-merge', MAIN, '<w:vMerge w:val="restart"/>', '<w:vMerge/>', 'invalid'),
        ('grid-overflow', MAIN, '<w:gridSpan w:val="3"/>', '<w:gridSpan w:val="4"/>', 'invalid'),
        ('style-kind', MAIN, TITLE, '<w:rStyle w:val="TableNormal"/>', 'invalid'),
        ('style-cycle', STYLES, '<w:name w:val="ReportTitle"/>', '<w:basedOn w:val="ReportTitle"/>', 'invalid'),
        ('deletion', MAIN, '<w:p>', '<w:p><w:del><w:r><w:delText>secret</w:delText></w:r></w:del>', 'unsupported'),
        ('instruction', MAIN, '<w:p>', '<w:p><w:r><w:instrText>secret</w:instrText></w:r>', 'unsupported'),
    ]:
        parts = base.copy()
        replace(parts, path, before, after)
        evaluate(parts, key, status)
        checks[key] = status

    for key, path, before, after in [
        ('hidden-drawing', HEADER, '<wp:docPr ', '<wp:docPr hidden="true" '),
        ('hidden-picture', HEADER, '<pic:cNvPr ', '<pic:cNvPr hidden="1" '),
        ('hidden-run', FOOTER, '<w:r><w:drawing>', '<w:r><w:rPr><w:vanish/></w:rPr><w:drawing>'),
    ]:
        parts = base.copy()
        replace(parts, path, before, after)
        items = evaluate(parts, key)
        owners = [paths[i['sources'][0]] for i in items if i['image']]
        other = FOOTER if path == HEADER else HEADER
        require(len(items) == 67 and sorted(owners) == sorted([other, other, MAIN]), key)
        checks[key] = '3 visible images'

    drawing_ids(base, checks)

    # §17.3.2.6. Alter the palette independently of the cached red.
    for key, rgb in [('theme', '4F81BD'), ('theme-change', '116622')]:
        parts = base.copy()
        replace(parts, MAIN, TITLE, TITLE + '<w:color w:val="FF0000" w:themeColor="accent1"/>')
        if rgb != '4F81BD':
            replace(parts, THEME, '4F81BD', rgb, '<a:accent1>')
        title, = [i for i in evaluate(parts, key) if i['text'] == NAME]
        origin = title['origin']['colorTheme']
        require(title['ink'] == rgb and paths[origin[0]] == THEME and origin[0] in title['sources'], key)
        checks[key] = rgb

    for key, sample, count in [('mixed', 'quarter/sample.docx', 2), ('uniform', 'examples/plan.docx', 0)]:
        parts = unpack(inputs[sample])
        at = [i['origin']['mixedRun'] for i in evaluate(parts, key) if 'mixedRun' in i['origin']]
        require(len(at) == count and all(list(parts)[part - 1] == MAIN and explicit and
                parts[MAIN][offset:].startswith(b'<w:t ') for part, offset, explicit in at), key)
        checks[key] = f'{count} mixed paragraphs'
    return checks
