"""H20. Compare numeric axes at the native output, before browser geometry."""
import re
import unittest
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET

import a24_chart as excel
import a28 as slides


# A28-3 clustered columns. The same points feed Excel's primary axis.
CATEGORIES = ('検針', '転記', '照合', '報告')
BARS = ((30, 25, 18, 12), (26, 2, 6, 11))
# A25 first four points retain both extrema of the PDF's six-point line.
LINE = (12663, 11952, 12162, 11699)


def workbook(columns):
    # Keep A24's axis declarations and styling. The cached Excel profile
    # expects a combination chart, so a second axis must not affect the bars.
    template = excel.unpack(excel.pinned(excel.inputs())[excel.BOOK])[excel.PART].decode()
    doc = excel.control()
    # Move the chart below the extra two rows of source cells.
    doc[excel.DRAW] = doc[excel.DRAW].replace('<xdr:row>2<', '<xdr:row>4<').replace(
        '<xdr:row>12<', '<xdr:row>14<')
    rows = []
    for i, (label, *values) in enumerate(zip(CATEGORIES, *columns, LINE), 1):
        cells = ''.join(f'<c r="{col}{i}"><v>{v}</v></c>' for col, v in zip('BCD', values))
        rows.append(f'<row r="{i}"><c r="A{i}" t="inlineStr"><is><t>{label}</t></is></c>{cells}</row>')
    doc[excel.SHEET] = re.sub(r'<sheetData>.*?</sheetData>',
                              '<sheetData>' + ''.join(rows) + '</sheetData>', doc[excel.SHEET])

    def ref(tag, kind, col, values):
        points = ''.join(f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>' for i, v in enumerate(values))
        return (f'<c:{tag}><c:{kind}Ref><c:f>Sheet!${col}$1:${col}$4</c:f>'
                f'<c:{kind}Cache><c:ptCount val="4"/>{points}</c:{kind}Cache></c:{kind}Ref></c:{tag}>')

    def series(i, col, values, style=''):
        return (f'<c:ser><c:idx val="{i}"/><c:order val="{i}"/><c:tx><c:v>{col}</c:v></c:tx>'
                + style + ref('cat', 'str', 'A', CATEGORIES) + ref('val', 'num', col, values)
                + '</c:ser>')

    bars = ''.join(series(i, col, values) for i, (col, values) in enumerate(zip('BC', columns)))
    left, right = template.split('<c:lineChart>')
    style = re.search(r'<c:spPr>.*?</c:marker>', right).group()
    doc[excel.PART] = (re.sub(r'<c:ser>.*</c:ser>', bars, left)
                       + '<c:lineChart>' + re.sub(r'<c:ser>.*?</c:ser>', series(2, 'D', LINE, style), right))
    return excel.zip_parts(doc)


def higher_second_series():
    # Force a different step and maximum. Keep the source cell and chart
    # cache in sync and preserve the embedded archive's original entry flags.
    doc = slides.control()
    key = 'ppt/embeddings/Microsoft_Excel_Worksheet1.xlsx'
    buf = BytesIO()
    with ZipFile(BytesIO(doc[key])) as src, ZipFile(buf, 'w') as dst:
        for entry in src.infolist():
            data = src.read(entry)
            if entry.filename == excel.SHEET:
                data = data.replace(b'<v>26</v>', b'<v>81</v>', 1)
            dst.writestr(entry, data)
    doc[key] = buf.getvalue()
    doc[slides.BAR] = doc[slides.BAR].replace(b'<c:v>26</c:v>', b'<c:v>81</c:v>', 1)
    return doc


def secondary_slide():
    # Move the second bar to a line on a second pair of reciprocal axes.
    # Its references and the embedded workbook stay byte-for-byte unchanged.
    doc = slides.control()
    chart = doc[slides.BAR]
    _, second = re.findall(rb'<c:ser>.*?</c:ser>', chart, re.S)
    # CT_LineSer cannot carry CT_BarSer's invertIfNegative.
    line_series = second.replace(b'<c:invertIfNegative val="0"/>', b'')
    line = (b'<c:lineChart><c:grouping val="standard"/>' + line_series
            + b'<c:axId val="101"/><c:axId val="102"/></c:lineChart>')
    axes = (b'<c:catAx><c:axId val="101"/><c:scaling/><c:delete val="1"/><c:axPos val="b"/>'
            b'<c:crossAx val="102"/></c:catAx><c:valAx><c:axId val="102"/><c:scaling/>'
            b'<c:axPos val="r"/><c:crossAx val="101"/></c:valAx>')
    doc[slides.BAR] = chart.replace(second, b'').replace(
        b'</c:barChart>', b'</c:barChart>' + line).replace(b'</c:valAx>', b'</c:valAx>' + axes)
    return doc


class ChartScale(unittest.TestCase):
    def test_primary_and_secondary(self):
        self.check_charts(BARS, slides.control(), [10, 0, 30])
        self.check_charts((BARS[0], (81, 2, 6, 11)), higher_second_series(), [20, 0, 100])

    def check_charts(self, columns, deck, axis):
        book = workbook(columns)
        for flag in (None, '--compatible'):
            with self.subTest(flag=flag, axis=axis):
                sheet = excel.invoke(excel.OFFICE, book, flag)
                slide = slides.n.read(deck, [flag] if flag else [])
                self.assertEqual((sheet['status'], slide['status']), ('strict', 'strict'))
                combo, = [i['chart'] for i in sheet['pages'][0]['items'] if 'chart' in i]
                bars = slide['pages'][0]['items'][0]['chart']
                self.assertEqual((combo[0], bars[:2]), ('cache', ['ppt-cache', 2]))
                for i, values in enumerate(columns):
                    a, b = 4 + 19*i, 8 + 19*i
                    for chart, start in ((combo, a), (bars, b)):
                        self.assertEqual(chart[start:start+3], ['bar', i, i])
                        self.assertEqual(chart[start+6:start+10], [*axis, 4])
                        self.assertEqual(tuple(chart[start+11:start+19:2]), CATEGORIES)
                        self.assertEqual(tuple(chart[start+12:start+19:2]), values)
                    self.assertEqual(combo[a+6:a+9], bars[b+6:b+9])
                self.assertEqual(combo[42:52], ['line', 2, 2, 60010001, 60010002, 0, 200, 11200, 12800, 4])
                self.assertEqual(tuple(combo[54::2]), LINE)

    def test_slide_secondary_unsupported(self):
        doc = secondary_slide()
        chart = doc[slides.BAR]
        plot = ET.fromstring(chart).find('.//{*}plotArea')
        line, = plot.findall('{*}lineChart')
        self.assertIsNone(line.find('.//{*}invertIfNegative'))
        self.assertEqual([n.get('val') for n in line.findall('{*}axId')], ['101', '102'])
        for tag, own, other in [('catAx', '101', '102'), ('valAx', '102', '101')]:
            axis, = [n for n in plot.findall('{*}'+tag) if n.find('{*}axId').get('val') == own]
            self.assertEqual(axis.find('{*}crossAx').get('val'), other)
        for mode in ([], ['--compatible']):
            with self.subTest(mode=mode):
                stop = slides.n.read(doc, mode)
                self.assertEqual((stop['stage'], stop['status']), ('Structure', 'unsupported'))
                self.assertEqual(stop['part'], list(doc).index(slides.BAR)+1)
                self.assertEqual(stop['byte'], chart.index(b'<c:externalData'))
                self.assertNotIn('pages', stop)


if __name__ == '__main__':
    unittest.main()
