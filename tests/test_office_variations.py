"""Mutation controls for the MS-OI29500 register and two distinct denominators."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import office_variations as ov


class Register(unittest.TestCase):
    def setUp(self):
        self.rows = ov.read()

    def test_population(self):
        totals = ov.audit(self.rows)
        self.assertEqual(sum(totals.values()), 1894)
        self.assertEqual(len(totals), 5)

    def test_missing_duplicate_or_reordered(self):
        for bad in (self.rows[:-1], self.rows + self.rows[-1:],
                    [self.rows[1], *self.rows[1:]], list(reversed(self.rows))):
            with self.assertRaises(ValueError):
                ov.audit(bad)

    def test_class_and_origin(self):
        for key, value in [('primary', 'X'), ('other', self.rows[0]['primary']),
                           ('basis', ''), ('note', '2.1.42'), ('state', 'pass'),
                           ('digest', 'b' * 64), ('iso', '31.7')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                ov.audit([{**self.rows[0], key: value}, *self.rows[1:]])

    def test_link(self):
        row = next(r for r in self.rows if r['note'] == '2.1.44')
        self.assertEqual(row['rule'], 'indent')
        for field, val in [('rule', 'height'), ('iso', '17.3.1.13'), ('part', '4')]:
            with self.assertRaises(ValueError):
                ov.audit([{**r, field: val} if r == row else r for r in self.rows])

    def test_snapshot(self):
        self.assertEqual(ov.snapshot(self.rows), {
            'iso': (6, 7, 7, 85.71), 'office': (2, 7, 7, 28.57)})

    def test_office_may_change_independently(self):
        import csv
        actual = {'iso': {}, 'office': {}}
        with (ov.DATA / 'a10-observations.tsv').open(encoding='utf-8') as f:
            for r in csv.DictReader(f, delimiter='\t'):
                actual[r['axis']][r['rule']] = r['observed']
        actual['office']['height'] = '64px'
        actual['iso']['height'] = '64px'
        _, result = ov.comparison(self.rows, actual)
        self.assertEqual(result['iso'][:2], (5, 7))
        self.assertEqual(result['office'][:2], (3, 7))
        del actual['office']['height']
        with self.assertRaises(ValueError):
            ov.comparison(self.rows, actual)

    def test_independent_results(self):
        cases = [('iso', 'x', 'expected', 'expected'), ('office', 'x', 'other', 'expected'),
                 ('iso', 'y', 'expected', None)]
        self.assertEqual(ov.scores(cases, {'x', 'y'}), {
            'iso': (1, 1, 2, 100.0), 'office': (0, 1, 2, 0.0)})
        self.assertIsNone(ov.scores([], {'x'})['office'][-1])
        for bad in [cases + cases[:1], [('other', 'x', 't', 't')],
                    [('iso', 'z', 't', 't')], [('iso', 'x', '', '')]]:
            with self.assertRaises(ValueError):
                ov.scores(bad, {'x', 'y'})


if __name__ == '__main__':
    unittest.main()
