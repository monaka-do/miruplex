"""CT-356. DrawingML §§20.1.9.18, 20.1.10.56, unadjusted chevron."""
import re
import unittest

import a18_1 as n
from a18_1 import q
from a21 import deck_guard

SLIDE = n.slide(1)
ADJUST = '<a:avLst><a:gd name="adj" fmla="val 25000"/></a:avLst>'


def chevrons(count=1):
    doc = n.deck(1, False)
    doc[q.P] = doc[q.P].replace(b'9144000', b'12192000').replace(b'screen4x3', b'screen16x9')
    shapes = []
    for i in range(count):
        shapes.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{i+2}" name="Shape"/><p:cNvSpPr/><p:nvPr/>'
            f'</p:nvSpPr><p:spPr><a:xfrm><a:off x="{731520+i*3749040}" y="1828800"/>'
            '<a:ext cx="3566160" cy="1097280"/></a:xfrm><a:prstGeom prst="chevron">'
            '<a:avLst/></a:prstGeom><a:solidFill>'
            f'<a:schemeClr val="accent{i+1}"/></a:solidFill><a:ln/></p:spPr></p:sp>')
    doc[SLIDE] = re.sub(b'<p:sp>.*?</p:spTree>', ''.join(shapes).encode()+b'</p:spTree>',
                        doc[SLIDE], flags=re.S)
    return doc


def slide_five_labels():
    # Recreate the 3 interleaved pairs at the source EMU positions. Use new
    # identifiers, theme accents and synthetic strings only.
    doc = chevrons(3)
    for i, x in enumerate((1097280, 4846320, 8595360)):
        end = f'<a:schemeClr val="accent{i+1}"/></a:solidFill><a:ln/></p:spPr></p:sp>'
        box = (f'<p:sp><p:nvSpPr><p:cNvPr id="{i+5}" name="Label"/><p:cNvSpPr txBox="1"/>'
               f'<p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{x}" y="1828800"/>'
               '<a:ext cx="2834640" cy="1097280"/></a:xfrm><a:prstGeom prst="rect">'
               '<a:avLst/></a:prstGeom><a:noFill/><a:ln/></p:spPr><p:txBody>'
               '<a:bodyPr wrap="square" rtlCol="0" anchor="ctr"/><a:lstStyle/><a:p>'
               '<a:pPr indent="0" marL="0"><a:buNone/></a:pPr><a:r>'
               '<a:rPr lang="ja-JP" sz="2000" b="1" dirty="0"><a:solidFill>'
               f'<a:srgbClr val="FFFFFF"/></a:solidFill></a:rPr><a:t>{i+1}合成確認用文</a:t>'
               '</a:r><a:endParaRPr lang="ja-JP" sz="2000" dirty="0"/></a:p></p:txBody></p:sp>')
        doc = q.edit(doc, SLIDE, end, end+box)
    return doc


def label(x, opacity=None):
    doc = deck_guard('chevron', opacity, (x, 80, 100, 60))
    doc[SLIDE] = doc[SLIDE].replace(b'cy="3810000"', b'cy="1143000"', 1)
    return doc


class Chevron(unittest.TestCase):
    def test_default(self):
        result = n.read(chevrons(), [])
        self.assertEqual(result['status'], 'strict', str(result)[:160])
        item, = result['pages'][0]['items']
        self.assertEqual(item['preset']['kind'], 'chevron')

    def test_themes(self):
        doc = chevrons(3)
        result = n.read(doc, [])
        self.assertEqual(result['status'], 'strict')
        self.assertEqual(result, n.read(doc, ['--compatible']))
        shapes = result['pages'][0]['items']
        self.assertEqual([s['fill'] for s in shapes], ['4F81BD', 'C0504D', '9BBB59'])
        for shape, x in zip(shapes, (76.8, 470.4, 864)):
            frame = [x, 192, 374.4, 115.2]
            self.assertEqual(shape['preset'], dict(kind='chevron', frame=frame, flip=[False, False],
                                                   opacity=1, stroke=None))
            for value, expected in zip(shape['rect'], frame):
                self.assertAlmostEqual(value, expected)
            part, byte, explicit = shape['origin']['geometry']
            self.assertEqual(part, list(doc).index(SLIDE)+1)
            self.assertTrue(explicit and doc[SLIDE][byte:].startswith(b'prst="chevron"'))

    def test_coverage(self):
        # Solid band x=160..440. The text has 9.6 px horizontal padding.
        for x in (151, 349):
            result = n.read(label(x), [])
            self.assertEqual(result['status'], 'strict')
            self.assertEqual(result['pages'][0]['items'][1]['text'], 'guard')
        for doc in (label(150), label(350), label(250, 99999),
                    q.edit(label(250), SLIDE, 'FFFFFF', '000000')):
            result = n.read(doc, [])
            self.assertEqual((result['status'], result['stage']), ('unsupported', 'Layout'))
            self.assertEqual(result['pages'], [])
            self.assertNotIn('guard', str(result))

    def test_slide_five_labels(self):
        doc = slide_five_labels()
        # 38.4 + 9.6 < 57.6 at the notch. No partial display or label leakage.
        for mode in ([], ['--compatible']):
            result = n.read(doc, mode)
            self.assertEqual((result['stage'], result['status']), ('Layout', 'unsupported'))
            self.assertEqual(result['pages'], [])
            self.assertNotIn('合成確認用文', str(result))
        # Alter only the horizontal padding to clear both sides by 0.8 px.
        doc[SLIDE] = doc[SLIDE].replace(b'<a:bodyPr ', b'<a:bodyPr lIns="190500" rIns="190500" ')
        result = n.read(doc, [])
        self.assertEqual(result['status'], 'strict')
        shapes = result['pages'][0]['items']
        self.assertEqual([s['preset']['kind'] for s in shapes], ['chevron', 'textBox'] * 3)
        self.assertEqual([s['text'] for s in shapes[1::2]], [f'{i}合成確認用文' for i in (1, 2, 3)])

    def test_reject(self):
        for before, after in [('<a:avLst/>', ADJUST),
                              ('<a:xfrm>', '<a:xfrm flipH="1">'),
                              ('cx="3566160"', 'cx="0"'),
                              ('prst="chevron"', 'prst="chevronUnknown"')]:
            doc = q.edit(chevrons(), SLIDE, before, after)
            for mode in ([], ['--compatible']):
                with self.subTest(after=after, mode=mode):
                    result = n.read(doc, mode)
                    self.assertEqual(result['stage'], 'Structure')
                    self.assertEqual(result['status'], 'unsupported')
                    self.assertNotIn('pages', result)


if __name__ == '__main__':
    unittest.main()
