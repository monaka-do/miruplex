"""A20 bounded numeric conditional formats. Only synthetic inputs."""
from io import BytesIO
import unittest
from zipfile import ZipFile

from a17_2 import invoke, zip_parts, SHEET
from a17_3 import package, style
from load_summary import OFFICE

GUID = '{DA7ABA51-AAAA-BBBB-0001-000000000001}'
X14 = 'http://schemas.microsoft.com/office/spreadsheetml/2009/9/main'
XM = 'http://schemas.microsoft.com/office/excel/2006/main'
DXF = '<dxfs count="1"><dxf><fill><patternFill><bgColor rgb="FFFCE4D6"/></patternFill></fill></dxf></dxfs>'
RULES = f"""<conditionalFormatting sqref="A1:A3"><cfRule type="dataBar" priority="1">
<dataBar><cfvo type="min"/><cfvo type="max"/><color rgb="FF5B9BD5"/></dataBar>
<extLst><ext uri="{{B025F937-C7B1-47D3-B67F-A62EFF666E3E}}"><x14:id>{GUID}</x14:id></ext></extLst>
</cfRule></conditionalFormatting>
<conditionalFormatting sqref="B1:B3"><cfRule type="colorScale" priority="4">
<colorScale><cfvo type="min" val="0"/><cfvo type="percentile" val="50"/><cfvo type="max" val="0"/>
<color rgb="FFF8696B"/><color rgb="FFFFEB84"/><color rgb="FF63BE7B"/></colorScale></cfRule></conditionalFormatting>
<conditionalFormatting sqref="C1:C3"><cfRule type="iconSet" priority="2">
<iconSet><cfvo type="percent" val="0"/><cfvo type="num" val="0.9"/><cfvo type="num" val="1.0"/></iconSet></cfRule></conditionalFormatting>
<conditionalFormatting sqref="D1:D3"><cfRule type="cellIs" dxfId="0" priority="3" operator="lessThan"><formula>0</formula></cfRule></conditionalFormatting>
<extLst><ext uri="{{78C0D931-6437-407d-A8EE-F0AAD7539E65}}"><x14:conditionalFormattings>
<x14:conditionalFormatting><x14:cfRule type="dataBar" id="{GUID}">
<x14:dataBar minLength="0" maxLength="100" border="1" gradient="0" negativeBarBorderColorSameAsPositive="0">
<x14:cfvo type="autoMin"/><x14:cfvo type="autoMax"/>
<x14:borderColor rgb="FF5B9BD5"/><x14:negativeFillColor rgb="FFFF0000"/>
<x14:negativeBorderColor rgb="FFFF0000"/><x14:axisColor rgb="FF000000"/>
</x14:dataBar></x14:cfRule><xm:sqref>A1:A3</xm:sqref></x14:conditionalFormatting>
</x14:conditionalFormattings></ext></extLst>"""


def fixture(change=None, *, priority=None):
    rows = ''
    for i, vals in enumerate([(2,1,0.5,-1),(6,2,0.95,0),(10,3,1.1,1)], 1):
        cells = ''.join(f'<c r="{c}{i}"><v>{v}</v></c>' for c,v in zip('ABCD', vals))
        rows += f'<row r="{i}">{cells}</row>'
    styles = style().replace('</styleSheet>', DXF+'</styleSheet>')
    raw = package(styles=styles, extra=RULES, attrs=f' xmlns:x14="{X14}" xmlns:xm="{XM}"')
    with ZipFile(BytesIO(raw)) as z:
        files = {k:z.read(k).decode() for k in z.namelist()}
    xml = files[SHEET]
    xml = xml[:xml.index('<sheetData>')] + '<sheetData>' + rows + xml[xml.index('</sheetData>'):]
    if priority is not None:
        xml = xml.replace('D1:D3', 'B1:B3').replace('<formula>0', '<formula>4')
        xml = xml.replace('priority="3"', f'priority="{priority}"')
    if change:
        before, after = change
        assert before in xml
        xml = xml.replace(before, after, 1)
    files[SHEET] = xml
    return zip_parts(files)


def chart_fixture():
    from a17_2 import parts
    rule = ('<conditionalFormatting sqref="A1"><cfRule type="dataBar" priority="1">'
            '<dataBar><cfvo type="min"/><cfvo type="max"/><color rgb="FF112233"/></dataBar>'
            '</cfRule></conditionalFormatting>')
    p = parts('line')
    p[SHEET] = p[SHEET].replace('<drawing',rule+'<drawing')
    return zip_parts(p)


class Conditional(unittest.TestCase):
    def test_four(self):
        for flag in (None,'--compatible'):
            r = invoke(OFFICE,fixture(),flag)
            self.assertEqual(r.get('status'),'strict')
            items = r['pages'][0]['items']
            self.assertEqual(len(items),12)
            for i, fraction in enumerate((0.2,0.6,1.0)):
                a,b,c,d = items[4*i:4*i+4]
                self.assertEqual(a['conditional'], ['bar', fraction, '5B9BD5', False, True])
                self.assertEqual(b['fill'], ['F8696B','FFEB84','63BE7B'][i])
                self.assertEqual(c['conditional'], ['light', i])
                self.assertEqual(d['fill'], 'FCE4D6' if i == 0 else None)

    def test_priority_beats_document_order(self):
        for priority, colors in [(3,['FCE4D6']*3), (5,['F8696B','FFEB84','63BE7B'])]:
            for flag in (None,'--compatible'):
                r = invoke(OFFICE,fixture(priority=priority),flag)
                self.assertEqual(r['status'],'strict')
                self.assertEqual([cell['fill'] for cell in r['pages'][0]['items'][1::4]], colors)

    def test_chart_grid_diagnostic(self):
        from a17_2 import parts
        # A24. Both modes must project valid dimensions, still reject hidden rows.
        for flag in (None,'--compatible'):
            for node, rect in [
                ('<sheetFormatPr defaultRowHeight="15"/>', [65,42,305,200]),
                ('<cols><col min="1" max="2" width="9"/></cols>', [67,50,383,240]),
                ('<row r="1" ht="22">', [84, 2+24+22*4/3,400,240]),
                ('<row r="1" hidden="1">', None),
            ]:
                with self.subTest(node=node, flag=flag):
                    p = parts('line')
                    if node.startswith('<row'):
                        p[SHEET] = p[SHEET].replace('<row r="1">', node)
                    else:
                        p[SHEET] = p[SHEET].replace('<sheetData>', node+'<sheetData>')
                    result = invoke(OFFICE, zip_parts(p), flag)
                    if rect is None:
                        self.assertEqual(result, dict(stage='Structure', status='unsupported',
                            part=list(p).index(SHEET)+1, byte=p[SHEET].encode().index(node.encode())))
                    else:
                        self.assertEqual(result['status'], 'strict')
                        cell, chart = result['pages'][0]['items']
                        self.assertEqual(cell['text'], '7')
                        for actual, expected in zip(chart['rect'], rect, strict=True):
                            self.assertAlmostEqual(actual, expected, places=4)

    def test_private_comment_boundary(self):
        from a17_1 import fixture as notes, pack, COMMENTS, BODY, AUTHOR
        files = notes(1)
        plain = pack(files)
        files[COMMENTS] = files[COMMENTS].replace('<text><t>', '<text><r><t>').replace('</t></text>', '</t></r></text>')
        for flag in (None,'--compatible'):
            normal = invoke(OFFICE,plain,flag)
            self.assertEqual(normal['status'], 'strict')
            rich = invoke(OFFICE,pack(files),flag)
            for result in (normal, rich):
                self.assertFalse(any(secret in str(result) for secret in (BODY,AUTHOR)))
            self.assertEqual(rich['status'], 'strict')
            self.assertEqual(rich['pages'], normal['pages'])
            self.assertTrue(rich['retained'])

    def test_isolated_numeric_ranges(self):
        # A20 projection contrast only. Do not count a rewritten package as a read.
        from audit_stops import pinned, inputs, unpack
        from a17_3 import x
        from xml.etree import ElementTree as ET
        raw, = [d for h,d in pinned(inputs()).items() if h.startswith('31dd0f6c')]
        root = ET.fromstring(unpack(raw)[SHEET])
        sheet = ET.Element('{'+x.X+'}worksheet')
        data = ET.SubElement(sheet,'{'+x.X+'}sheetData')
        for row in root.find('{*}sheetData'):
            i = int(row.get('r'))
            if i in range(5,13):
                out = ET.SubElement(data,'{'+x.X+'}row',r=str(i))
                for cell in row:
                    if cell.get('r').rstrip('0123456789') in list('BCDEFGHJK'):
                        c = ET.SubElement(out,'{'+x.X+'}c',r=cell.get('r'))
                        c.append(cell.find('{*}v'))
        for node in root:
            if node.tag.endswith(('}conditionalFormatting','}extLst')):
                sheet.append(node)
        with ZipFile(BytesIO(fixture())) as z:
            files = {k:z.read(k) for k in z.namelist()}
        files[SHEET] = ET.tostring(sheet)
        result = invoke(OFFICE,zip_parts(files))
        self.assertEqual(result.get('status'), 'strict')
        items = result['pages'][0]['items']
        self.assertEqual(len(items),72)
        for col, count, kind in [(range(2,8),48,'bar'), ([10],8,'light')]:
            self.assertEqual(sum(i['col'] in col and i.get('conditional',[None])[0] == kind
                                 for i in items), count)
        for col, count in [(8,8),(11,5)]:
            self.assertEqual(sum(i['col']==col and i['fill'] is not None for i in items), count)

    def test_chart_and_standard_fallback(self):
        for flag in (None,'--compatible'):
            r = invoke(OFFICE,chart_fixture(),flag)
            self.assertEqual(r['status'],'strict')
            items = r['pages'][0]['items']
            self.assertEqual(len(items),2)
            self.assertEqual(items[0]['conditional'], ['bar',0.9,'112233',True,False])
            self.assertTrue(items[1]['chart'])

    def test_rejections(self):
        for change in [(GUID,GUID.replace('AAAA','CCCC')),('priority="2"','priority="1"'),
                       ('priority="2"','priority="0"'),('>A1:A3<','>B1:B3<'),
                       ('<row r="2">','<row r="2" hidden="1">'),
                       ('<sheetData>', '<cols><col min="2" max="2" hidden="1"/></cols><sheetData>'),
                       ('<x14:dataBar ', '<x14:dataBar showValue="0" '),
                       ('<iconSet>', '<iconSet showValue="0">'),
                       ('B1:B3','B1:XFD1048576'),('dxfId="0"','dxfId="7"'),
                       ('<formula>0','<formula>WEBSERVICE(1)'),('B025F937','C025F937'),
                       ('<x14:axisColor','<x14:unknown'), ('<v>2</v>', '<v>-2</v>')]:
            for flag in (None,'--compatible'):
                with self.subTest(change=change,flag=flag):
                    r = invoke(OFFICE,fixture(change),flag)
                    self.assertFalse(r.get('pages'))
                    self.assertIn(r.get('status'), ('unsupported','invalid','limit'))


if __name__ == '__main__':
    unittest.main()
