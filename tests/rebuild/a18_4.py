"""A18-4. ST_Angle in Transitional DrawingML, with an asymmetric marker."""
import math
import sys
import unittest
from pathlib import Path

from a18_2 import BASE, OFFICE, q

ANGLES = (None, 0, 5400000, -5400000, 10800000, 2700000)
RECT = (10, 30, 80, 40)
FIXED = (120, 30, 80, 40)


def shape(index, x, color, text, angle=None, hidden=False):
    rot = '' if angle is None else f' rot="{angle}"'
    flag = ' hidden="1"' if hidden else ''
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{index}" name="Box {index}"{flag}/>'
        '<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>'
        f'<a:xfrm{rot}><a:off x="{x*9525}" y="285750"/><a:ext cx="762000" cy="381000"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill></p:spPr>'
        '<p:txBody><a:bodyPr anchor="ctr"/><a:lstStyle/><a:p><a:pPr algn="l"/>'
        '<a:r><a:rPr sz="1500"><a:solidFill><a:srgbClr val="000000"/></a:solidFill></a:rPr>'
        f'<a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>')


def deck(angle, hidden=None):
    old = BASE[q.S].decode().split('<p:sp>', 1)[1].split('</p:spTree>', 1)[0]
    return q.edit(BASE, q.S, '<p:sp>' + old, shape(2, 10, 'FFCC66', 'F', angle)
                  + shape(3, 120, '66CCFF', 'B') + shape(4, 240, 'CC33FF', 'Secret', hidden, True))


def shadow_deck(flag):
    attr = '' if flag is None else f' rotWithShape="{flag}"'
    effect = ('<a:effectLst><a:outerShdw dist="57150" dir="5400000"' + attr
              + '><a:srgbClr val="000000"/></a:outerShdw></a:effectLst>')
    return q.edit(deck(5400000), q.S, '</p:spPr>', effect + '</p:spPr>')


def point(x, y, angle):
    rad = math.radians((angle or 0) / 60000)
    c, s = math.cos(rad), math.sin(rad)
    return 50+(x-50)*c-(y-50)*s, 50+(x-50)*s+(y-50)*c


def geometry(angle):
    corners = [point(x, y, angle) for x, y in ((10, 30), (90, 30), (90, 70), (10, 70))]
    xs, ys = zip(*corners)
    return [v for pair in corners for v in pair], [min(xs), min(ys), max(xs)-min(xs), max(ys)-min(ys)]


class Rotation(unittest.TestCase):
    def near(self, values, expected):
        self.assertEqual(len(values), len(expected))
        for x, y in zip(values, expected):
            self.assertAlmostEqual(x, y, delta=.01)

    def check_geometry(self, angle, corners, bounds):
        expected, bbox = geometry(angle)
        self.near(corners, expected)
        self.near(bounds, bbox)
        self.near([bounds[0] + bounds[2]/2, bounds[1] + bounds[3]/2], [50, 50])

    def items(self, doc, axis):
        result = q.invoke(OFFICE, axis, q.package(doc))
        self.assertEqual(result['status'], 'strict')
        return result['pages'][0]['items']

    def test_marker(self):
        for axis in ('iso', 'office'):
            ref = self.items(deck(None), axis)[1]
            for angle in (*ANGLES, -2147483648, 2147483647):
                with self.subTest(axis=axis, angle=angle):
                    doc = deck(angle)
                    items = self.items(doc, axis)
                    self.assertEqual([i['text'] for i in items], ['F', 'B'])
                    item, fixed = items
                    self.near(fixed['rect'], FIXED)
                    self.assertEqual({k: v for k, v in fixed.items() if k != 'origin'},
                                     {k: v for k, v in ref.items() if k != 'origin'})
                    self.near(item['rect'], RECT)
                    self.assertEqual(item['fill'], 'FFCC66')
                    if angle is None:
                        self.assertEqual(item['turn'], 0)
                        self.assertNotIn('rot', item['origin'])
                        self.assertFalse({'angle', 'corners', 'bounds'} & item.keys())
                        x, y, w, h = item['rect']
                        self.check_geometry(None, [x, y, x+w, y, x+w, y+h, x, y+h], item['rect'])
                        continue
                    self.assertEqual(item['angle'], angle)
                    self.assertEqual(item['turn'], 0 if angle % 5400000 else angle // 5400000 % 4)
                    part = list(doc).index(q.S) + 1
                    self.assertIn(part, item['sources'])
                    offset = doc[q.S].index(f'rot="{angle}"'.encode())
                    self.assertEqual(item['origin']['rot'], [part, offset, True])
                    self.assertIs(item['origin']['rot'][2], True)
                    self.check_geometry(angle, item['corners'], item['bounds'])
                    if angle == 5400000:
                        self.near(item['bounds'], [30, 10, 40, 80])

    def test_hidden(self):
        for axis in ('iso', 'office'):
            self.assertEqual(self.items(deck(None, 5400000), axis), self.items(deck(None), axis))

    def test_fixed_square(self):
        case = next(c for c in q.cases() if c.rule == 'rotate')
        for axis in ('iso', 'office'):
            square = self.items(case.parts, axis)
            self.assertEqual(case.observe(None, square), '時計回り90度')
            original = self.items(q.inner(q.base()[0]), axis)
            self.assertTrue(original[0]['shadow'])
            self.assertEqual(square[0]['shadow'], original[0]['shadow'])

    def test_shadows(self):
        for axis in ('iso', 'office'):
            for flag in (0, 1, None):
                with self.subTest(axis=axis, flag=flag):
                    shadow = self.items(shadow_deck(flag), axis)[0]['shadow']
                    self.near(shadow[:2], (0, 6) if flag == 0 else (-6, 0))
                    self.assertEqual(shadow[2:], [0, '000000', 1])
                    case = next(c for c in q.cases() if c.rule == 'rotate')
                    doc = q.edit(case.parts, 'ppt/theme/theme1.xml',
                                 'dist="23000" dir="5400000" rotWithShape="0"',
                                 'dist="23000" dir="5400000"' +
                                 ('' if flag is None else f' rotWithShape="{flag}"'))
                    delta = 23000/9525
                    self.near(self.items(doc, axis)[0]['shadow'][:2],
                              (0, delta) if flag == 0 else (-delta, 0))

    def test_guard(self):
        def overlap(angle):
            return q.edit(deck(angle), q.S, shape(3, 120, '66CCFF', 'B'),
                          shape(3, 10, '66CCFF', 'B').replace('y="285750"', 'y="762000"'))

        def outside(angle):
            return q.edit(deck(angle), q.S, 'y="285750"', 'y="0"')

        for axis in ('iso', 'office'):
            for source in (overlap, outside):
                with self.subTest(axis=axis, fixture=source.__name__):
                    self.assertEqual(len(self.items(source(None), axis)), 2)
                    result = q.invoke(OFFICE, axis, q.package(source(5400000)))
                    self.assertEqual((result['stage'], result['status']), ('Layout', 'unsupported'))
                    self.assertFalse(result.get('pages'))

    def test_invalid(self):
        for axis in ('iso', 'office'):
            for bad in ('1.5', 'no', -2147483649, 2147483648):
                with self.subTest(axis=axis, bad=bad):
                    result = q.invoke(OFFICE, axis, q.package(deck(bad)))
                    self.assertEqual((result['stage'], result['status']), ('Structure', 'invalid'))
                    self.assertFalse(result.get('pages'))

    def test_bad_models(self):
        for wrong in (([30,10,70,10,70,90,30,90], [30,10,40,80]),
                      geometry(-5400000), geometry(10800000)):
            with self.assertRaises(AssertionError):
                self.check_geometry(5400000, *wrong)


if __name__ == '__main__':
    if len(sys.argv) > 1:
        OFFICE = Path(sys.argv.pop()).resolve()
    unittest.main()
