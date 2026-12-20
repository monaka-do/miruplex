"""X2 元の R0 合成資料から一条件ずつ変え、読込と投影を別々に検査する。"""
from io import BytesIO
from math import isclose
from zipfile import ZIP_DEFLATED, ZipFile

from formats import run, unpack, require


BOOK = 'xl/workbook.xml'
FIRST = 'xl/worksheets/sheet1.xml'
LAST = 'xl/worksheets/sheet2.xml'
STYLES = 'xl/styles.xml'
SST = 'xl/sharedStrings.xml'
NO_ZEROS = (FIRST, 'workbookViewId="0"', 'workbookViewId="0" showZeros="0"')
HIDDEN = (BOOK, 'name="集計"', 'name="集計" state="veryHidden"')


def mutate(parts, edits):
    """変異点は一意とし、別の行・列や他の試験に変更を波及させない。"""
    files = parts.copy()
    for path, before, after in edits:
        a, b = before.encode(), after.encode()
        require(a != b and files[path].count(a) == 1, path, before)
        files[path] = files[path].replace(a, b)
    buf = BytesIO()
    with ZipFile(buf, 'w', compression=ZIP_DEFLATED) as z:
        for path, data in files.items():
            z.writestr(path, data)
    return buf.getvalue()


def cell(page, row, col):
    hits = [v for v in page['items'] if (v['row'], v['col']) == (row, col)]
    require(len(hits) == 1, row, col, len(hits))
    return hits[0]


def excel(inputs) -> dict[str, str]:
    tracker = unpack(inputs['examples/tracker.xlsx'])
    quarter = unpack(inputs['quarter/sample.xlsx'])
    variant = unpack(inputs['quarter/variant.xlsx'])
    results = {}

    def test(name, parts, *edits, status='strict', stage='Structure'):
        key = 'X2/' + name
        require(key not in results, key)
        doc = run(mutate(parts, edits))
        require(doc['status'] == status, key, status, doc['status'], doc.get('stage'))
        if status == 'strict':
            require(doc['load'] == 'strict' and doc['kind'] == 'excel', key)
            require(len(doc['pages']) == (1 if parts is tracker else 2), key)
            results[key] = status
            return doc['pages']
        require(doc['stage'] == stage and 'pages' not in doc, key, doc.get('stage'))
        results[key] = status + '/' + stage

    # §18.3.1.87. 0 の値だけを隠す。塗り・罫線・位置はそれぞれ独立した期待値。
    # 既定最大数字幅 7px、行高 pt × 4/3。左上から列幅と行高を加算。
    def zero(name, parts, edit, row, col, expected, fill, border, rect, formula):
        item = cell(test(name, parts, NO_ZEROS, edit)[0], row, col)
        require(item['text'] == expected and item['missing'] is False, name, 'text')
        require(item['fill'] == fill, name, 'fill')
        require(item['border'] is border, name, 'border')
        require(len(item['rect']) == 4 and all(isclose(x, y, abs_tol=1e-7)
                for x, y in zip(item['rect'], rect)), name, 'rect')
        source = item['origin']
        require(source['showZeros'][2] and source['value'][2], name, 'origin')
        require(('formula' in source) == formula and 'missingCache' not in source, name, 'formula')

    zero('zero-fill', tracker, (FIRST, '<c r="D8" s="15"/>', '<c r="D8" s="15"><v>0</v></c>'),
         8, 4, '', '15344B', False, [393, 360, 89, 26*4/3], False)
    zero('zero-border', quarter, (FIRST, 'r="C5" s="3"><v>520', 'r="C5" s="3"><v>0'),
         5, 3, '', 'FFFFFF', True, [227, 97*4/3, 103, 28], False)
    zero('zero-cache', quarter, (FIRST, '<f>D5-C5</f><v>-30', '<f>D5-C5</f><v>0'),
         5, 5, '', 'FFFFFF', True, [433, 97*4/3, 103, 28], True)
    zero('zero-string', variant, (FIRST, '<v>未達</v>', '<v>0</v>'),
         5, 8, '0', 'FFFFFF', True, [742, 97*4/3, 138, 28], True)

    # §§18.3.1.4, 18.3.1.40. 式は実行せず、未保存と保存された空文字を区別。
    cache = '<f>SUM(E3:E7)</f><v>18</v>'
    for label, xml, expected, missing in [
        ('cache-stale', '<f>1+1</f><v>17</v>', '17', False),
        ('cache-missing', '<f>SUM(E3:E7)</f>', '', True),
        ('cache-empty-number', '<f>SUM(E3:E7)</f><v/>', '', True),
    ]:
        pages = test(label, tracker, (FIRST, cache, xml))
        item = cell(pages[0], 8, 5)
        source = item['origin']
        require(item['text'] == expected and source['formula'][2] and item['missing'] is missing, label)
        require(('missingCache' in source) == missing and ('value' in source) != missing, label)
        require('SUM(E3:E7)' not in str(pages) and '1+1' not in str(pages), label)
    empty = cell(test('cache-empty-string', variant, (FIRST, '<v>未達</v>', '<v/>'))[0], 5, 8)
    require(empty['text'] == '' and empty['missing'] is False and empty['origin']['value'][2] and
            'missingCache' not in empty['origin'], 'cache-empty-string')

    # §18.4.9. count と uniqueCount は一対。文字列の保存結果も総数に含む。
    for name, edit in [
        ('sst-no-count', ('count="28"', '')),
        ('sst-no-unique', ('uniqueCount="27"', '')),
        ('sst-wrong-count', ('count="28"', 'count="27"')),
        ('sst-wrong-unique', ('uniqueCount="27"', 'uniqueCount="26"')),
    ]:
        test(name, tracker, (SST, *edit), status='invalid')
    pages = test('sst-both-omitted', tracker, (SST, 'count="28" uniqueCount="27"', ''))
    require(len(pages[0]['items']) == 41, 'sst-both-omitted')
    test('sst-cached-string-count', variant, (SST, 'count="72"', 'count="71"'), status='invalid')

    # §§18.8.1, 18.8.9–10, 18.8.45. 親子が同値でも採用元を区別する。
    master = '<xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    inherited = master.replace('/></cellStyleXfs>',
        '><alignment vertical="center" wrapText="1"/></xf></cellStyleXfs>')
    direct = ('<xf numFmtId="0" fontId="3" fillId="4" borderId="0" xfId="0" '
              'applyFont="1" applyFill="1" applyAlignment="1">'
              '<alignment vertical="center" wrapText="1"/></xf>')
    for name, flag, local, effective, use_parent in [
        ('wrap-master', '0', '1', True, True),
        ('wrap-master-disagree', 'false', '0', True, True),
        ('wrap-cell', '1', '1', True, False),
        ('wrap-cell-disable', 'true', '0', False, False),
        ('wrap-lexical', ' true ', ' true ', True, False),
    ]:
        child = direct.replace('applyAlignment="1"', f'applyAlignment="{flag}"').replace(
            'wrapText="1"', f'wrapText="{local}"')
        edits = [(STYLES, master, inherited)]
        if direct != child:
            edits.append((STYLES, direct, child))
        page = test(name, tracker, *edits)[0]
        styles = tracker[STYLES].decode().replace(master, inherited).replace(direct, child).encode()
        start = styles.index((inherited if use_parent else child).encode())
        pos = styles.index(b'wrapText=', start)
        # B4, B6 use a different style index and stay wrapped.
        for row in [4, 6]:
            require(cell(page, row, 2)['wrap'] is True, name, row)
        for row in [3, 5, 7]:
            item = cell(page, row, 2)
            source = item['origin']
            require(item['wrap'] is effective and item['missing'] is False, name, row)
            require(source['wrapText'] == [source['xf'][0], pos, True], name, row, source['wrapText'])
            require(source['applyAlignment'] ==
                    [source['xf'][0], styles.index(child.encode()) + child.index('applyAlignment='), True],
                    name, row, source['applyAlignment'])
    bad = direct.replace('applyAlignment="1"', 'applyAlignment="0"').replace('wrapText="1"', 'wrapText="2"')
    test('wrap-invalid-ignored', tracker, (STYLES, direct, bad), status='invalid')

    # §18.8.45. 親ありなら明示 false で親から取得。親なしは推測せず停止。
    title = 'fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"'
    parent = title.replace('applyFill="1"', 'applyFill="0"')
    pages = test('xf-parent-fill', tracker, (STYLES, title, parent))
    require(cell(pages[0], 1, 1)['fill'] is None, 'xf-parent-fill')
    test('xf-no-parent', tracker, (STYLES, title, parent.replace(' xfId="0"', '')),
         status='unsupported')
    test('xf-broken-parent', tracker, (STYLES, title, parent.replace('xfId="0"', 'xfId="999"')),
         status='invalid')
    test('xf-broken-inactive-fill', tracker, (STYLES, title, parent.replace('fillId="2"', 'fillId="99"')),
         status='invalid')
    test('xf-hide-format', quarter, (STYLES, 'formatCode="0.0%"', 'formatCode=";;;"'),
         status='unsupported')

    # §§12.3.24, 18.2.19, 18.3.1.54. 後続シートが非表示でも参照・構造を検査。
    pages = test('later-hidden', quarter, HIDDEN)
    require(not pages[0]['hidden'] and len(pages[0]['items']) == 98, 'first')
    require(pages[1]['hidden'] and pages[1]['items'] == [], 'later-hidden')
    for name, before, after in [
        ('style', 'r="A1" s="1"', 'r="A1" s="99"'),
        ('string', 'r="A1" s="1" t="s"><v>24', 'r="A1" s="1" t="s"><v>39'),
        ('owner', "D5/'実績'!D14", "D5/'欠落'!D14"),
        ('address', 'r="B1"', 'r="B0"'),
        ('duplicate', 'r="B1"', 'r="A1"'),
        ('view', 'workbookViewId="0"', 'workbookViewId="1"'),
        ('overlap', 'ref="A2:D2"', 'ref="A1:D2"'),
        ('merge-count', 'mergeCells count="11"', 'mergeCells count="10"'),
        ('sheet-data', '<sheetData>', '<sheetData/><sheetData>'),
    ]:
        test('later-broken-' + name, quarter, HIDDEN, (LAST, before, after), status='invalid')
    test('sheet-relationship', quarter, (BOOK, 'r:id="rId2"', 'r:id="rId1"'), status='invalid')
    test('sheet-local-index', quarter, (BOOK, 'localSheetId="1"', 'localSheetId="2"'), status='invalid')
    # 2枚目の左端が非表示なら、縦結合セルは隣の列に再出現しない。
    pages = test('later-hidden-anchor', quarter, (LAST, 'min="1" max="1"', 'min="1" max="1" hidden="1"'))
    require(all(item['col'] != 1 for item in pages[1]['items']), 'later-hidden-anchor')
    require(cell(pages[1], 5, 2)['rect'][0] == 0, 'later-hidden-anchor', 'column shift')
    return results
