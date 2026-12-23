"""A15 — Transitional presentation dimensions and inherited offsets, 96 dpi."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
import measure_pptx as q

OFFICE = ROOT / 'target/rebuild-vertical/debug/examples/office'
SIZE = '<p:sldSz cx="9144000" cy="6858000" type="screen4x3"/>'
POS = 'x="685800" y="2130425"'


class Presentation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = q.base()[1]

    def attribute(self, name, value):
        return q.edit(self.base, q.P, 'saveSubsetFonts=', f'{name}="{value}" saveSubsetFonts=')

    def page(self, doc, axis='office'):
        r = q.invoke(OFFICE, axis, q.package(doc))
        self.assertEqual(r['status'], 'strict')
        return r['pages'][0]

    def reject(self, doc, status='invalid'):
        for axis in ('iso', 'office'):
            r = q.invoke(OFFICE, axis, q.package(doc))
            self.assertEqual((r.get('stage'), r['status']), ('Structure', status))
            self.assertFalse(r.get('pages'))

    def test_units(self):
        for axis in ('iso', 'office'):
            for unit in ('914400', '1in', '72pt', '2.54cm', '25.4mm', '6pi', '6pc'):
                with self.subTest(axis=axis, unit=unit):
                    pos = f'x="{unit}" y="{unit}"'
                    doc = q.edit(self.base, q.L, POS, pos)
                    item = self.page(doc, axis)['items'][0]
                    for px in item['rect'][:2]:
                        self.assertAlmostEqual(px, 96, delta=.01)
                    part = list(doc).index(q.L) + 1
                    byte = doc[q.L].index(b'<a:off ' + pos.encode())
                    self.assertEqual(item['origin']['off'], [part, byte, True])

    def test_independent_axes(self):
        doc = q.edit(self.base, q.L, POS, 'x="0.5in" y="18pt"')
        self.assertEqual(self.page(doc)['items'][0]['rect'][:2], [48, 24])

    def test_negative_is_not_clamped(self):
        for value in ('-1in', '-914400'):
            with self.subTest(value=value):
                doc = q.edit(self.base, q.L, 'x="685800"', f'x="{value}"')
                r = q.invoke(OFFICE, 'iso', q.package(doc))
                self.assertEqual((r.get('load'), r.get('stage'), r['status']),
                                 ('strict', 'Layout', 'unsupported'))

    def test_group_identity(self):
        for node in ('off', 'chOff'):
            old = f'<a:{node} x="0"'
            for value in ('-0.0pt', '1in', '0.' + '0' * 400 + '1in'):
                with self.subTest(node=node, value=value):
                    doc = q.edit(self.base, q.L, old, f'<a:{node} x="{value}"')
                    if value == '-0.0pt':
                        self.assertEqual(self.page(doc)['size'], [960, 720])
                    else:
                        self.reject(doc, 'unsupported')

    def test_bad_unit(self):
        for bad in ('1px', '1.in', '1e3mm', '+1cm', '--1pt', '.1pi', 'NaN', '3.5', '1IN'):
            with self.subTest(bad=bad):
                self.reject(q.edit(self.base, q.L, 'x="685800"', f'x="{bad}"'))

    def test_unit_capacity(self):
        for unit in ('9' * 400 + 'pt', '30000000in', '-30000000in'):
            with self.subTest(unit=unit):
                self.reject(q.edit(self.base, q.L, 'y="2130425"', f'y="{unit}"'), 'unsupported')

    def test_size(self):
        for size, width in (('', 960), (SIZE.replace('9144000', '10668000'), 1120)):
            with self.subTest(width=width):
                page = self.page(q.edit(self.base, q.P, SIZE, size))
                self.assertEqual(page['size'], [width, 720])

    def test_size_edges(self):
        for field, original in (('cx', 9144000), ('cy', 6858000)):
            for value in ('914399', '914400', '51206400', '51206401', '1in', '1.0', 'bad'):
                with self.subTest(field=field, value=value):
                    doc = q.edit(self.base, q.P, f'{field}="{original}"', f'{field}="{value}"')
                    if value not in ('914400', '51206400'):
                        self.reject(doc)
                        continue
                    r = q.invoke(OFFICE, 'iso', q.package(doc))
                    self.assertEqual(r.get('load'), 'strict')
                    if value == '51206400':
                        self.assertEqual((r['stage'], r['status']), ('Layout', 'limit'))

    def test_malformed_size(self):
        for size in ('<p:sldSz/>', SIZE + SIZE, SIZE.replace('screen4x3', 'bogus')):
            with self.subTest(size=size):
                r = q.invoke(OFFICE, 'office', q.package(q.edit(self.base, q.P, SIZE, size)))
                self.assertEqual(r.get('stage'), 'Structure')
                self.assertFalse(r.get('pages'))

    def test_first_slide(self):
        for value in ('0', '9999'):
            with self.subTest(value=value):
                self.assertEqual(self.page(self.attribute('firstSlideNum', value))['size'], [960, 720])
        for value in ('-1', '10000'):
            with self.subTest(value=value):
                doc = self.attribute('firstSlideNum', value)
                self.reject(doc, 'unsupported')
                r = q.run_cli(OFFICE, q.package(doc), '--summary-compatible')
                self.assertIsInstance(r['detail'], dict)
                self.assertEqual(r['detail']['a0'], 'U20')
                self.assertEqual(r['detail']['rule'], 'office-first-slide-range')
        for value in ('no', '1.0', '2147483648'):
            with self.subTest(value=value):
                self.reject(self.attribute('firstSlideNum', value))

    def test_conformance(self):
        default = self.page(self.base)
        explicit = self.page(self.attribute('conformance', 'transitional'))
        self.assertEqual(default['size'], explicit['size'])
        self.assertEqual(default['items'][0]['rect'], explicit['items'][0]['rect'])
        for value in ('strict', 'bogus'):
            with self.subTest(value=value):
                self.reject(self.attribute('conformance', value))


if __name__ == '__main__':
    if sys.argv[1:2] == ["--binary"]:
        OFFICE = Path(sys.argv[2]).resolve(strict=True)
        del sys.argv[1:3]
    unittest.main()
