"""A28-10. DrawingML §§21.1.2.3.3, .9, .10. Independent of duplicate repair."""
import unittest

from a289 import duplicate, replace_second, n, SLIDE


def mixed(*edits):
    doc = replace_second(duplicate(mixed=True), b'')
    for before, after in edits:
        assert before in doc[SLIDE]
        doc[SLIDE] = doc[SLIDE].replace(before, after, 1)
    return doc


def wrap():
    # 3 * 48 + 4 * 20 px with 200px inner width. Break inside the second run.
    return mixed((b'sz="7200"', b'sz="3600"'), (b'sz="2000"',b'sz="1500"'),
                 (b'cx="3383280"',b'cx="2087880"'),
                 (b'>A<','>日本語<'.encode()), (b'>B<','>漢字文章<'.encode()))


def item(doc):
    result = n.read(doc, [])
    assert result['status']=='strict', str(result)[:140]
    page, = result['pages']
    only, = page['items']
    return only


class RunStyles(unittest.TestCase):
    def test_normalized(self):
        doc = mixed()
        result = n.read(doc, [])
        self.assertEqual(result['status'], 'strict', str(result)[:140])
        page, = result['pages']
        shape, = page['items']
        self.assertEqual(shape['text'], 'AB')
        self.assertEqual(shape['runs'], [1,96,True,False,'C0504D','none',
                                         2,2000/75,False,False,'1F497D','none'])
        for key, token in [('size0',b'sz="7200"'), ('size1',b'sz="2000"'), ('bold0',b'b="1"'),
                           ('ink0',b'val="accent2"'), ('ink1',b'val="tx2"')]:
            self.assertEqual(shape['origin'][key], [page['part'],doc[SLIDE].index(token),True])
        self.assertEqual(result['pages'], n.read(doc,['--compatible'])['pages'])

    def test_independent_defaults(self):
        shape = item(mixed((b'<a:buNone/>',b'<a:buNone/><a:defRPr sz="2100" i="1" u="sng"/>'),
                           (b'sz="7200"',b'sz="1800" i="0" u="none"'),(b'sz="2000" ',b'')))
        self.assertEqual(shape['runs'],[1,24,True,False,'C0504D','none',2,28,False,True,'1F497D','sng'])
        self.assertEqual(shape['px'],28)
        self.assertNotIn('underlines',shape)

    def test_scalars(self):
        row = item(mixed((b'>A<','>A😀<'.encode())))
        self.assertEqual(row['runs'][::6],[2,3])

    def test_wrap(self):
        row = item(wrap())
        self.assertEqual(row['runs'][::6],[3,7])
        self.assertEqual(row['rect'][3],120)
        self.assertEqual(row['text'].replace('\n',''),'日本語漢字文章')

    def test_reject(self):
        for before, after in [(b'val="tx2"',b'val="lt1"'),(b'sz="2000"',b'sz="90000"'),
                              (b'sz="2000"',b'sz="2000" cap="all"'),
                              (b'sz="2000"',b'sz="2000" kern="4200"'),
                              (b'>B<',b'><'),(b'cy="1463040"',b'cy="500000"')]:
            doc = mixed((before,after))
            for mode in ([],['--compatible']):
                with self.subTest(after=after,mode=mode):
                    failed = n.read(doc,mode)
                    self.assertEqual(failed['status'],'unsupported')
                    if before in (b'val="tx2"',b'cy="1463040"'):
                        self.assertEqual((failed['stage'],failed['pages']),('Layout',[]))
                    else:
                        self.assertEqual(failed['stage'],'Structure')
                        self.assertNotIn('pages',failed)


if __name__ == '__main__':
    unittest.main()
