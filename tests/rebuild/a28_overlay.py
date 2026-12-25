"""A28: the dark foreground control must not grant admission to hidden labels."""
import unittest

from a28_fg_browser import derivative, fg, RULES


class Overlay(unittest.TestCase):
    def test_all_shapes(self):
        data = fg.pack(derivative())
        diagnosis = fg.run(data,'--diagnose-compatible')
        self.assertEqual(diagnosis['findings'], [])
        self.assertEqual(diagnosis['warnings'], RULES)
        self.assertEqual(diagnosis['coverage']['shapes'],dict(checked=15,total=15,unchecked=0))
        self.assertEqual(diagnosis['coverage']['layout']['checked'],4)
        result = fg.run(data,'--compatible')
        self.assertEqual(result['load'], 'compatible')
        self.assertEqual([len(p['items']) for p in result['pages']],[5,17,5,3])

    def test_hidden_ink(self):
        parts = derivative()
        for part, old, new in [
            (21,b'19050"',b'9524"'), (21,b'19050"',b'19051"'),
            (21,b'7CE0C3',b'12141D'), (25,b'FFFFFF',b'090A0E'),
            (13,b'15000"',b'90000"'), (17,b'676E95',b'1E2130')
        ]:
            with self.subTest(part=part,new=new):
                key=list(parts)[part-1]
                self.assertIn(old,parts[key])
                changed={**parts,key:parts[key].replace(old,new,1)}
                self.assertFalse(fg.run(fg.pack(changed),'--compatible').get('pages'))


if __name__ == '__main__':
    unittest.main()
