"""E5. Differential probes of synthetic Office save shapes through office::read."""
import sys
from xml.etree import ElementTree

from formats import ROOT, PROFILES, require, run, trials, unpack
from load import MC
from rich import controls, distinct, pack

sys.path.insert(0, str(ROOT/'tools'))
from harness import observations

X = 'xl/worksheets/a.xml'
P = 's1.xml'
W = 'word/document.xml'
BASES = {'X1/sparse': X, 'P1/base': P, 'D1/space': W}
AC = 'http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac'
W14 = 'http://schemas.microsoft.com/office/word/2010/wordml'


def change(xml, old, new):
    require(old in xml and old != new, old, new)
    return xml.replace(old, new, 1)


def probes(path, xml, rich):
    if rich and path == P:
        xml = change(xml, '<a:r>', '<a:r><a:rPr></a:rPr>')
        xml = change(xml, '<p:spPr/>', '<p:spPr></p:spPr>')
    if path == X:
        fmt = '<sheetFormatPr defaultRowHeight="15"/>'
        margins = ('<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" '
                   'header="0.3" footer="0.3"/>')
        if rich:
            xml = change(change(xml, fmt, ''), margins, '')
        xml = change(xml, '<worksheet ', f'<worksheet xmlns:mc="{MC}" xmlns:x14ac="{AC}" ')
        yield 'X0', xml
        mc = change(xml, '<worksheet ', '<worksheet mc:Ignorable="x14ac" ')
        yield 'X1', mc
        yield 'X2', change(mc, '<row', '<row x14ac:dyDescent="0.25"')
        before = '<cols>' if rich else '<sheetData>'
        after = '<pageSetup' if rich else '</worksheet>'
        yield 'X3', change(xml, before, fmt + before)
        yield 'X4', change(xml, after, margins + after)
        if rich:
            with_fmt = change(mc, before, fmt + before)
            yield 'X5', with_fmt
            yield 'X6', change(with_fmt, 'Height="15"', 'Height="15" x14ac:dyDescent="0.25"')
    elif path == P:
        yield 'P0', xml
        yield 'P1', change(xml, '</a:p>', '<a:endParaRPr/></a:p>')
        yield 'P2', change(xml, '<a:rPr>', '<a:rPr lang="ja-JP">')
        yield 'P3', change(xml, '</p:spPr>', '<a:extLst/></p:spPr>')
        yield 'P4', change(xml, '</a:rPr>', '<a:extLst/></a:rPr>')
    elif path == W:
        if rich:
            # Keep section settings and all header/footer relationships intact.
            xml = change(xml, ' mc:Ignorable="w14 wp14"', '')
        else:
            xml = change(xml, '>', f' xmlns:mc="{MC}" xmlns:w14="{W14}">')
        yield 'W0', xml
        mc = change(xml, '<w:document ', '<w:document mc:Ignorable="w14" ')
        yield 'W1', mc
        yield 'W2', change(mc, '<w:p>', '<w:p w14:paraId="12345678">')
        for i, suffix in enumerate(('R', 'RPr', 'RDefault', 'P', 'Del'), 3):
            yield f'W{i}', change(xml, '<w:p>', f'<w:p w:rsid{suffix}="00123456">')
        yield 'W8', change(xml, '<w:r>', '<w:r w:rsidR="00123456">')
        if rich:
            return
        yield 'W9', change(xml, '</w:body>', '<w:sectPr/></w:body>')
        section = ('<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
                   '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" '
                   'w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>')
        yield 'W10', change(xml, '</w:body>', section + '</w:body>')


def inputs():
    for key, data, status, _ in trials():
        group, profile, case = key.split('/')
        path = BASES.get(group + '/' + case)
        if path:
            require(status == 'strict', key)
            yield profile, path, unpack(data), path
    packages = controls()[0]
    for key, path, part in (
        ('quarter/sample.xlsx', X, 'xl/worksheets/sheet1.xml'),
        ('CT-176/title.pptx', P, 'ppt/slides/slide1.xml'),
        ('quarter/sample.docx', W, W),
    ):
        data = packages[key][0]
        yield 'rich', path, unpack(distinct(data) if path == W else data), part


def visible(result):
    return [[item['text'] for item in page['items']] for page in result['pages']]


def main():
    # Snapshot of observed behavior, not a claim that a refusal is correct.
    common = 'X0 X1 X2 P0 P3 W0 W1 W2'.split()
    other = 'W3 W4 W5 W6 W7 W8 P4'.split()
    expected = {}
    for route in (*PROFILES, 'rich'):
        rich = route == 'rich'
        accepted = common + ('X3 X4 X5 X6 P1 P2'.split() if rich else [])
        refused = other + ([] if rich else 'X3 X4 P1 P2 W9 W10'.split())
        expected.update({(route, case): 'strict' for case in accepted})
        expected.update({(route, case): 'unsupported' for case in refused})

    # A14: only Transitional X3/X4 now have a verified projection.
    for case in ('X3', 'X4'):
        expected['Transitional', case] = 'strict'

    observations.apply(ROOT, expected)
    for route, path, files, part in inputs():
        base = None
        for case, xml in probes(path, files[part].decode(), route == 'rich'):
            key = route, case
            ElementTree.fromstring(xml)
            result = run(pack({**files, part: xml.encode()}))
            status = result['status']
            print(route, case, status, result.get('load'), result.get('stage'))
            require(status == expected.pop(key), key, status)
            if status == 'strict':
                profile = 'Transitional' if route == 'rich' else route
                require(result.get('load') == 'strict' and result['model']['profile'] == profile,
                        key, result.get('load'))
                text = visible(result)
                if case in ('X0', 'W0', 'P0'):
                    require(any(t for page in text for t in page), key)
                    base = text
                require(text == base, key)
                if route == 'Transitional' and case in ('X3', 'X4'):
                    actual = [[(i['row'], i['col'], i['text'], i['rect'])
                               for i in page['items']] for page in result['pages']]
                    # Only sheet a.xml (second in book order) gets sheetFormatPr.
                    size = [61, 20] if case == 'X3' else [80, 24]
                    require(result['retained'] and actual == [
                        [(7, 4, '0', [240, 144, 80, 24]), (8, 1, '9', [0, 168, 80, 24])],
                        [(1, 1, '731', [0, 0, *size])],
                    ], key, actual)
                if case in ('X2', 'X6', 'W2'):
                    require(result['retained'], key)
            else:
                require(result.get('stage') == 'Structure' and not result.get('load')
                        and not result.get('pages') and not result.get('model'), key, result)
    require(not expected, list(expected))


if __name__ == '__main__':
    main()
