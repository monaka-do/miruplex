"""A24: bounded formats, stored formulas and sheet cells. No Office automation."""
import re
import unittest

from a17_2 import invoke
from a17_3 import package, style, LOCAL, GLOBAL, BOOK as WORKBOOK
from audit_stops import inputs, pinned, unpack, pack
from a8_controls import drop, SHEET
from load_summary import OFFICE
import measure_excel as excel

YEN = '&quot;¥&quot;#,##0;[Red]-&quot;¥&quot;#,##0'
TAB = '<sheetPr><tabColor rgb="FF1F4E79"/></sheetPr>'
EDGE = '<border>' + ''.join(
    f'<{k} style="{s}"><color auto="1"/></{k}>'
    for k, s in [('left', 'thin'), ('right', 'thin'), ('top', 'medium'), ('bottom', 'thin')]
) + '</border>'


class CellFormats(unittest.TestCase):
    def check(self, data, accept=True):
        normal = invoke(OFFICE, data, None)
        self.assertEqual(normal, invoke(OFFICE, data, '--compatible'))
        if accept == 'limit':
            self.assertEqual(normal['status'], 'limit')
            self.assertFalse(normal.get('pages'))
            return
        if accept:
            self.assertEqual(normal['status'], 'strict', (normal.get('part'), normal.get('byte')))
            return [i for page in normal['pages'] for i in page['items']]
        self.assertIn(normal['status'], ('invalid', 'unsupported'))
        self.assertFalse(normal.get('pages'))

    def test_yen(self):
        for n, text, ink in [('999.5', '¥1,000', '000000'), ('-1250', '-¥1,250', 'FF0000'), ('0', '¥0', '000000')]:
            with self.subTest(n=n):
                item, = self.check(package(styles=style(YEN), cell=f'<c r="A1"><v>{n}</v></c>'))
                self.assertEqual((item['text'], item['ink']), (text, ink))
        self.check(package(styles=style(YEN.replace('[Red]', '[Green]'))), False)

    def test_private_font(self):
        xml = style().replace('fonts count="1"', 'fonts count="2"').replace(
            '</fonts>', '<font><color indexed="81"/></font></fonts>')
        item, = self.check(package(styles=xml))
        self.assertEqual(item['ink'], '000000')
        self.check(package(styles=xml.replace('xf xfId="0"', 'xf xfId="0" fontId="1"')), False)
        self.check(package(styles=xml.replace('indexed="81"', 'indexed="-1"')), False)

    def test_medium(self):
        xml = style().replace('<border/>', EDGE)
        item, = self.check(package(styles=xml))
        self.assertTrue(item['mediumTop'] and item['autoBorder'] and item['border'])
        self.check(package(styles=xml.replace('left style="thin"', 'left style="medium"')), False)
        self.check(package(styles=xml.replace('auto="1"', 'auto="0"')), False)

    def test_auto_height(self):
        xml = style().replace('val="11"', 'val="16"')
        item, = self.check(package(styles=xml, before='<sheetFormatPr defaultRowHeight="15"/>'))
        self.assertGreaterEqual(item['rect'][3], 16*4/3)

    def test_tab_color(self):
        self.check(package(styles=style(), before=TAB))
        self.check(package(styles=style(), before=TAB.replace('FF1F4E79', 'invalid')), False)

    def test_cache(self):
        for expr, valid in [('IF(A1=0,0,B1/A1)', True), ('Sheet!A1*(1+Rate)', True),
                            ('IF(A1=0,0,B1/[file]Sheet!A1)', False), ('Sheet!A1*(1+Missing)', False),
                            ('[file]Sheet!A1*(1+Rate)', False), ('Sheet!A1*(1+Rate())', False)]:
            with self.subTest(expr=expr):
                items = self.check(package(styles=style(), names=LOCAL,
                                           cell=f'<c r="C1"><f>{expr}</f><v>123</v></c>'), valid)
                if valid:
                    self.assertEqual(items[0]['text'], '123')
                    self.assertIn('formula', items[0]['origin'])
                    if 'Rate' in expr:
                        self.assertIn('definedName', items[0]['origin'])

    def test_hidden_sources(self):
        cell = '<c r="C1"><f>Sheet!B1*(1+Rate)</f><v>123</v></c>'
        for col in (1, 2):
            before = f'<cols><col min="{col}" max="{col}" hidden="1"/></cols>'
            self.check(package(styles=style(), names=LOCAL, cell=cell, before=before), False)
        self.check(package(styles=style(), names=LOCAL, cell=cell.replace('B1', 'A1'),
                           extra='<mergeCells count="1"><mergeCell ref="A1:B1"/></mergeCells>'))
        self.check(package(styles=style(), names=LOCAL, cell=cell,
                           extra='<mergeCells count="1"><mergeCell ref="A1:B1"/></mergeCells>'), False)
        second = '<c r="B1"><v>8</v></c>'
        doc = unpack(package(styles=style(), names=GLOBAL, cell=cell, second=second))
        doc[WORKBOOK] = doc[WORKBOOK].replace(b'name="Other"', b'name="Other" state="hidden"')
        self.check(pack(doc), False)

    def test_transitive_sources(self):
        hidden = '<cols><col min="4" max="4" hidden="1"/></cols>'
        for source, allowed in [('SUM(E1:E1)', True), ('SUM(D1:E1)', False),
                                ('SUM(B1:B1)', False), ('SUM(E2:E4098)', 'limit'),
                                ('D1+1', False), ('SUM(A1:A1)', False)]:
            with self.subTest(source=source):
                inputs = (f'<c r="A1"><f>{source}</f><v>5</v></c>'
                          '<c r="B1"><f>SUM(A1:A1)</f><v>5</v></c>'
                          '<c r="C1"><f>IF(E1=0,0,B1/E1)</f><v>1</v></c>'
                          '<c r="D1"><v>42</v></c><c r="E1"><v>5</v></c>')
                self.check(package(styles=style(), cell=inputs, before=hidden), allowed)
        inputs = ('<c r="A1"><f>SUM(D1:D1)</f><v>5</v></c>'
                  '<c r="C1"><f>Sheet!B1*(1+Rate)</f><v>5</v></c>')
        self.check(package(styles=style(), names=LOCAL, cell=inputs, before=hidden), False)

    def test_overflow_boundary(self):
        hidden = '<cols><col min="3" max="3" hidden="1"/></cols>'
        merged = '<mergeCells count="1"><mergeCell ref="B1:C1"/></mergeCells>'
        for prefix, extra, suffix, span in [('', '', '', 4), (hidden, '', '', 2),
                                            ('', '<c r="B1"><v>7</v></c>', '', 1), ('', '', merged, 1)]:
            rows = (f'<row r="1"><c r="A1" t="s"><v>0</v></c>{extra}</row>'
                    '<row r="2"><c r="D2"><v>9</v></c></row>')
            parts = unpack(excel.book(prefix=prefix, rows=rows, suffix=suffix))
            parts['xl/sharedStrings.xml'] = (
                f'<sst xmlns="{excel.X}"><si><t>long shared text</t></si></sst>').encode()
            items = self.check(pack(parts))
            self.assertEqual(items[0]['span'], span)

    def test_isolate_chart(self):
        from a22 import BOOK
        parts = unpack(pinned(inputs())[BOOK])
        drop(parts, 'drawing', 'chart')
        parts[SHEET], n = re.subn(b'<drawing [^>]+/>', b'', parts[SHEET])
        self.assertEqual(n, 1)
        items = self.check(pack(parts))
        self.assertEqual(len(items), 116)
        self.assertEqual([i['span'] for i in items[:2]], [11, 11])
        self.assertEqual(items[0]['rect'][3], 22)
        self.assertEqual(sum('formula' in i['origin'] for i in items), 35)
        self.assertEqual(sum(i.get('mediumTop', False) for i in items), 11)


if __name__ == '__main__':
    unittest.main()
