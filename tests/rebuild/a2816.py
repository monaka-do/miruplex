"""CT-359. A separate opaque chevron and a left-aligned label at its notch."""
import unittest

from a2813 import n, q, SLIDE, slide_five_labels

RULE = 'P-CHEVRON-INSET-01/1.0'
BG = '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill></p:bgPr></p:bg>'
LABEL = 'の項目：確認'


def labels():
    doc = q.edit(slide_five_labels(), SLIDE, '<p:cSld>', '<p:cSld>' + BG)
    doc[SLIDE] = doc[SLIDE].replace('合成確認用文'.encode(), LABEL.encode())
    return doc


class Notch(unittest.TestCase):
    def test_fit(self):
        doc = labels()
        strict = n.read(doc, [])
        self.assertEqual((strict.get('stage'), strict['status']), ('Layout', 'unsupported'))
        result = n.read(doc, ['--compatible'])
        self.assertEqual(result['status'], 'compatible')
        self.assertEqual(result['compatibility']['rule'], RULE)


        changes = result['compatibility']['changes']
        self.assertEqual(len(changes), 3)
        shapes = result['pages'][0]['items']
        self.assertEqual(len(shapes), 6)
        for i, (part, byte, old, new) in enumerate(changes):
            shape, label = shapes[2*i:2*i+2]
            self.assertNotIn('chevronInset', shape)
            self.assertIs(label['chevronInset'], True)
            self.assertEqual(label['origin']['chevronInset'], [part, byte, True])
            self.assertTrue(doc[SLIDE][byte:].startswith(b'<p:sp>'))
            self.assertEqual(label['text'], str(i+1)+LABEL)
            self.assertEqual(old, 9.6)
            self.assertAlmostEqual(new, 20.2)
            self.assertEqual(label['insets'], [new, 0, new, 0])
            self.assertEqual(label['preset']['frame'][1:], [192, 297.6, 115.2])
            self.assertAlmostEqual(label['rect'][0], 115.2+393.6*i)
            self.assertAlmostEqual(label['rect'][0]+new, shape['rect'][0]+58.6)

    def test_no_partial(self):
        for old, new in [
            ('3'+LABEL, 'X'+LABEL), ('3'+LABEL, '3'+LABEL+'外'),
            ('3'+LABEL, '3'+LABEL[:-1]+'\u200b'), ('3'+LABEL, '3'+LABEL[:-1]+' '),
            ('x="8595360"', 'x="8595359"'),
            ('<a:bodyPr ', '<a:bodyPr lIns="91440" '),
            ('b="1"', 'b="0"'), ('sz="2000"', 'sz="1900"'),
            ('accent1"/>', 'accent1"><a:alpha val="50000"/></a:schemeClr>'),
            (BG, BG.replace('FFFFFF','F0F0F0')),
        ]:
            with self.subTest(old=old, new=new):
                doc = q.edit(labels(), SLIDE, old, new)
                strict = n.read(doc, [])
                result = n.read(doc, ['--compatible'])
                self.assertEqual(result, strict)
                self.assertNotIn('compatibility', result)
                self.assertFalse(result.get('pages'))

    def test_no_fourth_pair(self):
        import re
        doc = labels()
        pair = b''.join(re.findall(rb'<p:sp>.*?</p:sp>', doc[SLIDE], re.S)[:2])
        pair = pair.replace(b'id="2"', b'id="8"').replace(b'id="5"', b'id="9"')
        pair = pair.replace(b'y="1828800"', b'y="3657600"')
        old = b'</p:spTree>'
        doc[SLIDE] = doc[SLIDE].replace(old, pair + old)
        for mode in ([], ['--compatible']):
            result = n.read(doc, mode)
            self.assertEqual((result['stage'], result['status']), ('Layout', 'unsupported'))
            self.assertEqual(result['pages'], [])
            self.assertNotIn('compatibility', result)

    def test_visibility(self):
        # White may also come from the master. A suppressed slide has no items.
        inherited = n.read(q.edit(labels(), SLIDE, BG, ''), ['--compatible'])
        self.assertEqual(inherited['pages'][0]['background'], ['FFFFFF'])
        self.assertEqual(len(inherited['compatibility']['changes']), 3)
        hidden = q.edit(labels(), SLIDE, '<p:sld ', '<p:sld show="0" ')
        result = n.read(hidden, ['--compatible'])
        self.assertEqual(result, n.read(hidden, []))
        self.assertTrue(result['pages'][0]['hidden'])
        self.assertEqual(result['pages'][0]['items'], [])
        doc = q.edit(labels(), SLIDE, 'id="7"', 'id="7" hidden="1"')
        result = n.read(doc, ['--compatible'])
        self.assertEqual(len(result['compatibility']['changes']), 2)
        self.assertNotIn('3'+LABEL, str(result))
        self.assertEqual(len(result['pages'][0]['items']), 5)

    def test_explicit_padding(self):
        doc = mixed()
        result = n.read(doc, ['--compatible'])
        self.assertEqual(len(result['compatibility']['changes']), 2)
        self.assertNotIn('chevronInset', result['pages'][0]['items'][1])
        doc[SLIDE] = doc[SLIDE].replace(b'<a:bodyPr wrap', b'<a:bodyPr lIns="192405" rIns="192405" wrap')
        self.assertEqual(n.read(doc, [])['status'], 'strict')
        self.assertEqual(n.read(doc, ['--compatible']), n.read(doc, []))


def mixed():
    return q.edit(labels(), SLIDE, '<a:bodyPr wrap', '<a:bodyPr lIns="192405" rIns="192405" wrap')


if __name__ == '__main__':
    unittest.main()
