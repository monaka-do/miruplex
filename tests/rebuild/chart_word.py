"""H20. Word inline ChartML must not vanish behind an apparently successful read."""
import json
import unittest
from xml.etree import ElementTree as ET

from a17_2 import NS, axis, invoke, series, zip_parts
from formats import BIN, table, unpack, word
from diagnose import scan
from measure_excel import REL, link, rels

MAIN = 'word/document.xml'
CHART = 'word/charts/chart1.xml'
MARKER = 'H20PrivateSeries'


def base():
    return word('Transitional', table('d')['Transitional']['space'])


def inline_chart():
    # ISO/IEC 29500-1 §§17.3, 20.4, 21.2. Use literal points, no external workbook.
    parts = unpack(base())
    drawing = (
        f'<w:drawing xmlns:wp="{NS}wordprocessingDrawing" xmlns:a="{NS}main" '
        f'xmlns:c="{NS}chart" xmlns:r="{REL}"><wp:inline>'
        '<wp:extent cx="3810000" cy="1905000"/><wp:docPr id="1" name="Chart"/>'
        f'<a:graphic><a:graphicData uri="{NS}chart"><c:chart r:id="rId1"/>'
        '</a:graphicData></a:graphic></wp:inline></w:drawing>'
    )
    parts[MAIN] = parts[MAIN].replace(b'<w:p/>', f'<w:p><w:r>{drawing}</w:r></w:p>'.encode())
    parts['word/_rels/document.xml.rels'] = rels(link('chart', 'charts/chart1.xml'))
    parts['[Content_Types].xml'] = parts['[Content_Types].xml'].replace(
        b'</Types>', b'<Override PartName="/word/charts/chart1.xml" '
        b'ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/></Types>')
    parts[CHART] = (
        f'<c:chartSpace xmlns:c="{NS}chart"><c:chart><c:plotArea>'
        + series('bar', 0, [2, 5, 8]).replace('>A<', f'>{MARKER}<')
        + axis(11, 12, 'b', True) + axis(12, 11, 'l')
        + '</c:plotArea></c:chart></c:chartSpace>'
    )
    return parts


class WordCharts(unittest.TestCase):
    def test_without_chart(self):
        for flag in (None, '--compatible'):
            doc = invoke(BIN, base(), flag)
            self.assertEqual((doc['kind'], doc['load']), ('word', 'strict'))
            page, = doc['pages']
            self.assertEqual([i['text'] for i in page['items']], [' 😀  A \nB', '', '後'])

    def check_stop(self, parts, status, part, byte, rule, code):
        raw = zip_parts(parts)
        self.assertIn(MARKER, parts[CHART])
        for flag in (None, '--compatible'):
            with self.subTest(mode=flag):
                result = invoke(BIN, raw, flag)
                report = scan(raw, flag is not None)
                output = json.dumps([result, report])
                self.assertNotIn(MARKER, output)
                self.assertNotIn('example.invalid', output)
                self.assertNotIn('pages', result)
                self.assertNotIn('model', result)
                for stop in (result, report['primary']):
                    self.assertEqual((stop['stage'], stop['status'], stop['part'], stop['byte']),
                                     ('Opc', status, part, byte))
                self.assertEqual((report['primary']['rule'], report['primary']['a0']), (rule, code))
                self.assertEqual(report['visited']['charts'], 0)
                self.assertEqual(report['load'], 'rejected')
                self.assertEqual(report['fatal'], status == 'forbidden')

    def test_inline_chart_before_scale(self):
        # Current boundary in relationships.rs: the Word main part is not a chart owner.
        # This is no claim of Office compatibility or successful axis evaluation.
        parts = inline_chart()
        # OPC stops before ChartML. Ensure the inline reference and both axes
        # survive fixture changes even when the rejection itself stays the same.
        body = ET.fromstring(parts[MAIN])
        chart, = body.findall(f'.//{{{NS}chart}}chart')
        edge, = ET.fromstring(parts['word/_rels/document.xml.rels'])
        self.assertEqual(chart.attrib[f'{{{REL}}}id'], edge.attrib['Id'])
        self.assertEqual(edge.attrib['Type'], REL + '/chart')
        self.assertEqual('word/' + edge.attrib['Target'], CHART)
        plot = ET.fromstring(parts[CHART]).find('.//{*}plotArea')
        self.assertEqual([a.attrib['val'] for a in plot.findall('{*}barChart/{*}axId')], ['11', '12'])
        for tag, own, other in [('catAx', '11', '12'), ('valAx', '12', '11')]:
            node = plot.find('{*}' + tag)
            self.assertEqual(node.find('{*}axId').attrib['val'], own)
            self.assertEqual(node.find('{*}crossAx').attrib['val'], other)
        self.check_stop(parts, 'invalid', 0, 0, 'read', None)

    def test_external_chart_forbidden(self):
        parts = inline_chart()
        path = 'word/_rels/document.xml.rels'
        parts[path] = parts[path].replace('Target="charts/chart1.xml"',
                                         'TargetMode="External" Target="https://example.invalid/chart"')
        self.check_stop(parts, 'forbidden', list(parts).index(path)+1,
                        parts[path].index('<Relationship '), 'external-target', 'S04')


if __name__ == '__main__':
    unittest.main()
