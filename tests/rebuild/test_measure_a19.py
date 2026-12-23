"""A19 counts originals once and keeps a blocked gate distinct from a failed test."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rebuild'))
import a19


class Product(unittest.TestCase):
    def setUp(self):
        import measure_office as m
        mapping = m.bindings()
        self.rows = [dict(r, **mapping['/'.join(m.key(r))]) for r in m.baseline()]

    def assess(self):
        return a19.product(self.rows, 'hold-load')

    def test_office_first_and_separate(self):
        decision = self.assess()
        self.assertEqual(decision['priority'], 'office')
        self.assertEqual(decision['loading'], 'hold-load')
        for name, count in [('office', 11), ('iso', 25)]:
            axis = decision['axes'][name]
            self.assertEqual((axis['passed'], axis['total']), (count, 35))
            self.assertEqual(len(axis['gaps']), 35-count)

    def test_iso_cannot_offset_office(self):
        before = self.assess()['axes']['office']
        for r in self.rows:
            if r['axis'] == 'iso':
                r['result'] = 'pass'
        self.assertEqual(self.assess()['axes']['office'], before)
        self.assertEqual(self.assess()['priority'], 'office')

    def test_no_automatic_release(self):
        for r in self.rows:
            if r['axis'] == 'office':
                r['result'] = 'pass'
        self.assertEqual(self.assess()['priority'], 'hold-load')
        self.assertEqual(self.assess()['axes']['iso']['passed'], 25)

    def test_missing_duplicate_unknown_or_relabelled(self):
        for rows in [self.rows[:-1], self.rows[:-1]+[self.rows[0]],
                     [dict(self.rows[0], result='unknown'), *self.rows[1:]],
                     [dict(self.rows[0], axis='office'), *self.rows[1:]]]:
            with self.assertRaises(ValueError):
                a19.product(rows, 'hold-load')

    def test_safety_stops_before_product(self):
        from unittest.mock import patch
        with patch.object(a19, 'read', return_value={'opc': {'master_rule':'unknown'}}), \
             patch.object(a19, 'product') as product, patch.object(a19, 'RESULT') as result:
            with self.assertRaisesRegex(ValueError, 'OPC modes'):
                a19.finish({}, 'fake')
            product.assert_not_called()
            result.write_text.assert_not_called()


class Decision(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(sha256=h, mode=mode, stage='Read' if h.startswith(('a214c5e3','b0b9c633')) else 'Structure',
                          reason='strict' if h.startswith(('a214c5e3','b0b9c633')) else 'Structure.unsupported',
                          a0='U07') for h in a19.PINS for mode in ('strict','compatible')]

    def test_two_are_not_four(self):
        result = a19.loading(self.rows)
        self.assertEqual(result['unique'], 2)
        self.assertEqual(result['status'], 'hold-load')
        for r in self.rows:
            if r['sha256'].startswith('31dd0f6c'):
                r.update(stage='Read',reason='strict')
        self.assertEqual(a19.loading(self.rows)['status'], 'hold-new-screen')
        self.assertEqual(a19.loading(self.rows)['unique'], 3)

    def test_additional_word_cannot_substitute(self):
        for r in self.rows:
            if r['sha256'].startswith('189e01f6'):
                r.update(stage='Read',reason='strict')
        self.assertEqual(a19.loading(self.rows)['status'], 'hold-load')

    def test_duplicate_or_missing(self):
        for bad in (self.rows[:-1],self.rows+[self.rows[0]],self.rows[1:]+[self.rows[-1]]):
            with self.assertRaises(ValueError):
                a19.loading(bad)

    def test_new_stop(self):
        rows = a19.reproduce()
        self.assertEqual([r['node'] for r in rows], ['x14:id','conditionalFormatting',None])

    def test_invalid_pair(self):
        element = dict(id='A1',D=True,S=True,V=True,Q=True)
        for pair in ([{},{}], [element,element], [element,dict(element,id='chart',Q=False)]):
            with self.assertRaises(ValueError):
                a19.pair(pair, ['A1','chart'])

    def test_missing_screen(self):
        with self.assertRaises(ValueError):
            a19.metrics(1, [])
        with self.assertRaises(ValueError):
            a19.metrics(1, [dict(D=True,S=True,V=False,Q=True)])


if __name__ == '__main__':
    unittest.main()
