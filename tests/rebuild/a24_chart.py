"""Excel same-sheet ChartML caches. Keep source cells and cached values in sync."""
import unittest

from a17_2 import DRAW, NS, PART, SHEET, invoke, parts, zip_parts
from load_summary import OFFICE
from audit_stops import inputs, pinned, unpack
from a22 import BOOK


def reference(tag, kind, col, values):
    points = ''.join(f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>' for i, v in enumerate(values))
    return (f'<c:{tag}><c:{kind}Ref><c:f>Sheet!${col}$1:${col}$2</c:f><c:{kind}Cache>'
            f'<c:ptCount val="2"/>{points}</c:{kind}Cache></c:{kind}Ref></c:{tag}>')


def control():
    p = parts('doughnut')
    rows = ''.join(f'<row r="{i}"><c r="A{i}" t="inlineStr"><is><t>{name}</t></is></c>'
                   f'<c r="B{i}"><v>{i}</v></c></row>' for i, name in enumerate(['x', 'y'], 1))
    p[SHEET] = p[SHEET].replace('<sheetData>', '<sheetFormatPr defaultRowHeight="15"/><sheetData>').replace('<row r="1"><c r="A1"><v>7</v></c></row>', rows)
    p[PART] = (f'<c:chartSpace xmlns:c="{NS}chart"><c:lang val="en-US"/><c:chart><c:plotArea>'
               '<c:doughnutChart><c:varyColors val="1"/><c:ser><c:idx val="0"/><c:order val="0"/>'
               '<c:tx><c:v>Units</c:v></c:tx><c:dLbls><c:showPercent val="1"/></c:dLbls>'
               + reference('cat', 'str', 'A', ['x', 'y']) + reference('val', 'num', 'B', [1, 2]) +
               '</c:ser><c:firstSliceAng val="0"/><c:holeSize val="50"/></c:doughnutChart>'
               '</c:plotArea><c:plotVisOnly val="1"/></c:chart></c:chartSpace>')
    return p


class Cache(unittest.TestCase):
    def test_doughnut(self):
        for flag in (None, '--compatible'):
            r = invoke(OFFICE, zip_parts(control()), flag)
            self.assertEqual(r['status'], 'strict', (r.get('stage'), r.get('byte')))
            chart, = [i['chart'] for i in r['pages'][0]['items'] if 'chart' in i]
            self.assertEqual(chart, ['cache', '', '', '', 'doughnut', 0, 0, 0, 0, 0, 0, 0, 0, 2, 'Units', 'x', 1, 'y', 2])

    def test_cached_combo(self):
        raw = pinned(inputs())[BOOK]
        for flag in (None, '--compatible'):
            result = invoke(OFFICE, raw, flag)
            self.assertEqual(result['status'], 'strict')
            combo, ring = [i['chart'] for i in result['pages'][0]['items'] if 'chart' in i]
            self.assertEqual((len(combo), len(ring)), (119, 31))
            self.assertEqual((combo[0], ring[0]), ('cache', 'cache'))
            self.assertTrue(all(combo[1:4]) and ring[1])
            self.assertEqual(ring[4:14], ['doughnut', 0, 0, 0, 0, 0, 0, 0, 0, 8])
            for i in range(5):
                at = 4 + 23*i
                kind, x, y, limit = (('bar', 50010001, 50010002, 2500) if i < 4 else
                                     ('line', 60010001, 60010002, 12800))
                self.assertEqual(combo[at:at+10], [kind, i, i, x, y, *([1,500,0] if i < 4 else [0,200,11200]), limit, 6])
                self.assertTrue(combo[at+10] and combo[at+11:at+23:2] == combo[15:27:2])
                self.assertTrue(all(0 <= y <= limit for y in combo[at+12:at+23:2]))

    def test_explicit_primary_is_shared_by_bars_only(self):
        package = unpack(pinned(inputs())[BOOK])
        data = package[PART].replace(
            b'<c:orientation val="minMax"/></c:scaling><c:axPos val="l"/>',
            b'<c:max val="3000"/><c:min val="100"/></c:scaling><c:axPos val="l"/>'
        ).replace(b'</c:valAx>', b'<c:majorUnit val="250"/></c:valAx>', 1)
        doc = invoke(OFFICE, zip_parts({**package, PART:data}), None)
        self.assertEqual(doc['status'],'strict')
        chart = next(i['chart'] for i in doc['pages'][0]['items'] if 'chart' in i)
        for start in range(9,101,23):
            self.assertEqual(chart[start:start+4],[1,250,100,3000])
        self.assertEqual(chart[101:105],[0,200,11200,12800])

    def test_value_axis_settings(self):
        package = unpack(pinned(inputs())[BOOK])
        prefix = b'<c:axId val="60010002"/><c:scaling>'
        before, rest = package[PART].split(prefix)
        def read(bounds, step='', flag=None):
            cache = rest.replace(b'</c:scaling>', bounds.encode()+b'</c:scaling>', 1)
            if step:
                cache = cache.replace(b'</c:valAx>', f'<c:majorUnit val="{step}"/></c:valAx>'.encode(), 1)
            return invoke(OFFICE,zip_parts({**package,PART:before+prefix+cache}),flag)

        lo = '<c:min val="10000"/>'
        hi = '<c:max val="15000"/>'
        for flag in (None,'--compatible'):
            for bounds,step in [(hi+lo,'1000'), (lo,''), (hi,''), ('','500')]:
                with self.subTest(bounds=bounds,step=step,flag=flag):
                    r = read(bounds,step,flag)
                    self.assertEqual(r['status'],'strict')
                    combo = next(i['chart'] for i in r['pages'][0]['items'] if 'chart' in i)
                    self.assertEqual(combo[9:13],[1,500,0,2500])
                    unit,low,high = combo[102:105]
                    if step:
                        self.assertEqual(unit,float(step))
                    if lo in bounds:
                        self.assertEqual(low,10000)
                    if hi in bounds:
                        self.assertEqual(high,15000)
                    self.assertTrue(low<=11699 and high>=12663)
            for bounds,step in [(lo+hi,''),(lo+lo,''),('<c:min val="NaN"/>',''),
                                ('<c:max val="9000"/>'+lo,''),('<c:min val="12000"/>',''),
                                ('','0'),('','-2'),('','1e-8'),('','INF')]:
                with self.subTest(bounds=bounds,step=step,flag=flag):
                    self.assertNotIn('pages',read(bounds,step,flag))

    def test_combo_refuse(self):
        package = unpack(pinned(inputs())[BOOK])
        for old, new in [
            (b'crossAx val="50010002"', b'crossAx val="60010002"'),
            (b'axId val="60010001"', b'axId val="50010001"'),
            (b'order val="4"', b'order val="0"'),
            (b'$A$5', b'$A$6'),
            (b'$B$13:$G$13', b'$B$12:$G$12'),
            (b'val="C00000"', b'val="000000"'),
        ]:
            self.assertTrue(old in package[PART])
            changed = zip_parts({**package, PART: package[PART].replace(old, new, 1)})
            for flag in (None, '--compatible'):
                with self.subTest(field=old, flag=flag):
                    r = invoke(OFFICE, changed, flag)
                    self.assertFalse('pages' in r)
                    self.assertEqual(r['stage'], 'Structure')

    def test_hidden_formula(self):
        docs = control()
        docs['xl/workbook.xml'] = docs['xl/workbook.xml'].replace(
            '</sheets>', '<sheet name="Other" sheetId="2" state="veryHidden" r:id="rId2"/></sheets>')
        links = 'xl/_rels/workbook.xml.rels'
        rel = '<Relationship ' + docs[links].split('<Relationship ')[1].split('/>')[0] + '/>'
        docs[links] = docs[links].replace(
            rel, rel + rel.replace('rId1', 'rId2').replace('sheet1.xml', 'sheet2.xml'))
        docs['[Content_Types].xml'] = docs['[Content_Types].xml'].replace(
            '</Types>', '<Override PartName="/xl/worksheets/sheet2.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        docs['xl/worksheets/sheet2.xml'] = (
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>')
        for flag in (None, '--compatible'):
            self.assertEqual(invoke(OFFICE, zip_parts(docs), flag)['status'], 'strict')
            for expr in ['Other!A1', 'SUM(Other!A1:A1)', 'SUM(B1:B1)', 'SUM(B2:B1048576)']:
                with self.subTest(expr=expr, flag=flag):
                    sheet = docs[SHEET].replace('<v>1</v>', f'<f>{expr}</f><v>1</v>')
                    r = invoke(OFFICE, zip_parts({**docs, SHEET: sheet}), flag)
                    self.assertFalse('pages' in r)
                    self.assertFalse(expr in str(r))

    def test_refuse(self):
        for part, src, bad in [
            (DRAW, '<xdr:col>6</xdr:col>', '<xdr:col>3</xdr:col>'),
            (DRAW, '<xdr:row>12</xdr:row>', '<xdr:row>9</xdr:row>'),
            (PART, 'Sheet!', 'Other!'), (PART, 'Sheet!', '[Book]Sheet!'),
            (PART, '$A$1:$A$2', '$A$1:$B$2'), (PART, '$B$1:$B$2', 'SUM($B$1:$B$2)'),
            (PART, '$A$1:$A$2', '$A$1:$A$1048576'), (PART, 'idx="1"', 'idx="0"'),
            (PART, 'ptCount val="2"', 'ptCount val="3"'), (PART, '<c:v>x', '<c:v>Secret'),
            (PART, '<c:v>2', '<c:v>21'), (PART, '<c:v>1', '<c:v>NaN'),
            (PART, 'plotVisOnly val="1"', 'plotVisOnly val="0"'),
            (PART, '<c:tx>', '<c:tx onclick="Secret">'),
            (SHEET, '<row r="2"', '<row hidden="1" r="2"'),
            (SHEET, '<sheetData>', '<cols><col min="2" max="2" hidden="1"/></cols><sheetData>'),
            (SHEET, '<v>2', '<v>3'), (SHEET, 'r="A2"', 'r="A1"'),
        ]:
            p = control()
            self.assertIn(src, p[part])
            p[part] = p[part].replace(src, bad, 1)
            for flag in (None, '--compatible'):
                with self.subTest(src=src, flag=flag):
                    r = invoke(OFFICE, zip_parts(p), flag)
                    self.assertFalse('pages' in r)
                    self.assertFalse('Secret' in str(r))


if __name__ == '__main__':
    unittest.main()
