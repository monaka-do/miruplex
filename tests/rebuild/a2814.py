"""CT-357. Explicit paragraph spacing and hanging bullet positions."""
import re
import unittest

from a2811 import numbered, SHAPE, n

SLIDE = n.slide(1)
RULE = "P-BULLET-SIZE-01/1.0"


def bullets(levels=(0, 1), size=b'100%', space=b'800'):
    doc = numbered()
    body = (b'<p:sp><p:nvSpPr><p:cNvPr id="9" name="List"/>'
            b'<p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr>'
            b'<a:xfrm><a:off x="731520" y="3383280"/><a:ext cx="10698480" cy="2377440"/>'
            b'</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln/>'
            b'</p:spPr><p:txBody><a:bodyPr wrap="square" rtlCol="0" anchor="ctr"/><a:lstStyle/>')
    for level in levels:
        attrs = (b'lvl="1" marL="508000" indent="-254000"' if level else
                 b'marL="342900" indent="-342900"')
        body += (b'<a:p><a:pPr ' + attrs + b'><a:spcAft><a:spcPts val="' + space +
                 b'"/></a:spcAft><a:buSzPct val="' + size +
                 b'"/><a:buChar char="&#x2022;"/></a:pPr><a:r>'
                 b'<a:rPr lang="en-US" sz="1800" dirty="0"><a:solidFill>'
                 b'<a:schemeClr val="tx1"/></a:solidFill></a:rPr><a:t>Sample</a:t></a:r>'
                 b'<a:endParaRPr lang="en-US" sz="1800" dirty="0"/></a:p>')
    doc[SLIDE] = doc[SLIDE].replace(SHAPE, body + b'</p:txBody></p:sp>')
    return doc


class BulletSpacing(unittest.TestCase):
    def test_compatibility(self):
        from diagnose import scan
        doc = bullets((0, 0, 0, 1), b'100000')
        raw = n.q.package(doc)
        strict = n.read(doc, [])
        self.assertEqual((strict['stage'], strict['status'], strict['byte']),
                         ('Structure', 'unsupported', doc[SLIDE].index(b'<a:buSzPct')))
        self.assertEqual(n.read(doc, ['--trial']), strict)
        self.assertEqual(scan(raw)['warnings'], [])
        compatible = n.read(doc, ['--compatible'])
        self.assertEqual(compatible.get('load'), 'compatible', str(compatible)[:160])
        detail = compatible['compatibility']
        self.assertEqual(detail['rule'], RULE)
        self.assertEqual(detail['original'], strict)
        self.assertTrue(detail['notice'])
        self.assertEqual(detail['changes'], [[strict['part'], p.start()]
                         for p in re.finditer(b'<a:buSzPct', doc[SLIDE])])
        self.assertEqual(scan(raw, True)['warnings'], [RULE])
        self.assertEqual(n.q.package(doc), raw)
        normal = n.read(bullets((0, 0, 0, 1)), [])
        for page in (normal['pages'][0], compatible['pages'][0]):
            for item in page['items']:
                del item['origin']
        self.assertEqual(compatible['pages'], normal['pages'])

    def test_compatibility_scope(self):
        from diagnose import scan
        for old, new in [(b'100000', b'99999'), (b'100000', b'100001'),
                         (b'100000', b'+100000'), (b'100000', b'0100000'),
                         (b'id="9"', b'id="9" hidden="1"'), (b'<p:sld ', b'<p:sld show="0" '),
                         (b'txBox="1"', b'txBox="0"'), (b'&#x2022;', b'X'),
                         (b'<a:buSzPct ', b'<a:buSzPct val="100000"/><a:buSzPct '),
                         (b'lvl="1"', b'lvl="2"'), (b'<a:r>', b'<a:br/><a:r>'),
                         (b'val="100000"', b'val="100000" other="1"')]:
            doc = bullets(size=b'100000')
            self.assertIn(old, doc[SLIDE])
            doc[SLIDE] = doc[SLIDE].replace(old, new, 1)
            with self.subTest(new=new):
                result = n.read(doc, ['--compatible'])
                self.assertIn(result['status'], ('invalid', 'unsupported'))
                self.assertFalse(result.get('pages'))
                self.assertNotIn(RULE, scan(n.q.package(doc), True)['warnings'])
                self.assertEqual(n.read(doc, []), result)

    def test_valid(self):
        result = n.read(bullets(), [])
        self.assertEqual(result['status'], 'strict', str(result)[:160])
        for spacing in (0, 800, 1200):
            doc = bullets((0, 0, 0, 1), space=str(spacing).encode())
            result = n.read(doc, [])
            self.assertEqual(result['status'], 'strict')
            self.assertEqual(result['pages'], n.read(doc, ['--compatible'])['pages'])
            page, = result['pages']
            items = page['items']
            self.assertEqual([s['text'] for s in items], ['•', 'Sample'] * 4)
            pitch = 30 + spacing / 75
            for i, shape in enumerate(items):
                row, col = divmod(i, 2)
                x = ((86.4, 122.4) if row < 3 else (86.4+80/3, 86.4+160/3))[col]
                self.assertAlmostEqual(shape['rect'][0], x)
                self.assertAlmostEqual(shape['rect'][1], 465 + (row-1.5)*pitch)
                self.assertEqual((shape['px'], shape['rect'][3], shape['ink']), (24, 30, '000000'))
                self.assertEqual(shape['origin']['level'][2], row == 3)
            xml = doc[SLIDE]
            for key, token in [('marL', b'marL='), ('indent', b'indent='),
                               ('after', b'<a:spcPts '), ('bulletSize', b'<a:buSzPct ')]:
                at = xml.index(token)
                if token.startswith(b'<'):
                    at = xml.index(b'val=', at)
                self.assertEqual(items[0]['origin'][key], [page['part'], at, True])

    def test_points(self):
        for val, status in ((b'-1', 'invalid'), (b'158401', 'invalid'), (b'158400', 'strict'),
                            (b'1.5', 'invalid'), (b'0', 'strict')):
            with self.subTest(points=val):
                doc = bullets((0,), space=val)
                self.assertEqual(n.read(doc, [])['status'], status)
        doc = bullets(space=b'158400')
        self.assertEqual(n.read(doc, [])['status'], 'unsupported')

    def test_profile(self):
        for before, after in [
            (b'<a:spcAft>', b'<a:spcAft/><a:spcAft>'),
            (b'<a:spcPts val="800"/>', b''),
            (b'<a:spcPts val="800"/>', b'<a:spcPct val="800"/>'),
            (b'val="100%"', b'val="125%"'), (b'val="100%"', b'val="24%"'),
            (b'val="100%"', b'val="401%"'), (b'val="100%"', b''),
            (b'char="&#x2022;"', b'char="X"'), (b'lvl="1"', b'lvl="2"'),
            (b'indent="-342900"', b'indent="1"'), (b'indent="-342900"', b'indent="-500000"'),
            (b'<a:r>', b'<a:br/><a:r>'), (b'<a:r>', b'<a:r><a:t>X</a:t></a:r><a:r>'),
            (b'<a:lstStyle/>', b'<a:lstStyle><a:lvl1pPr/></a:lstStyle>'),
            (b'cy="2377440"', b'cy="25000"'), (b'cx="10698480"', b'cx="25000"'),
            (b'<a:schemeClr val="tx1"/>', b'<a:srgbClr val="FFFFFF"/>'),
            (b'<a:noFill/>', b'<a:solidFill><a:srgbClr val="000000"/></a:solidFill>'),
        ]:
            doc = bullets()
            self.assertIn(before, doc[SLIDE])
            doc[SLIDE] = doc[SLIDE].replace(before, after, 1)
            for mode in ([], ['--compatible']):
                with self.subTest(after=after, mode=mode):
                    result = n.read(doc, mode)
                    self.assertIn(result['status'], ('invalid', 'unsupported'))
                    self.assertFalse(result.get('pages'))

    def test_hidden(self):
        for before, after in ((b'<p:sld ', b'<p:sld show="0" '),
                              (b'id="9"', b'id="9" hidden="1"')):
            doc = bullets()
            doc[SLIDE] = doc[SLIDE].replace(before, after, 1)
            result = n.read(doc, [])
            self.assertNotIn('Sample', str(result))
            self.assertNotIn('•', str(result))
            self.assertFalse(any(p['items'] for p in result.get('pages', [])))



if __name__ == '__main__':
    unittest.main()
