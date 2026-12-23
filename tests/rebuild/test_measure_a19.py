"""A19 counts originals once and keeps a blocked gate distinct from a failed test."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rebuild'))
import a19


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
