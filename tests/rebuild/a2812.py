"""CT-355. DrawingML table with explicit cell grid and no merges."""
import re
import unittest

from a28 import inputs, pinned, q, SLIDE
from a2811 import SHAPE, numbered, n


def table():
    raw = next(v for h, v in pinned(inputs()).items() if h.startswith('6875b104'))
    slide = q.parts(raw)[n.slide(4)]
    frame, = re.findall(rb'<p:graphicFrame>.*?</p:graphicFrame>',slide,re.S)
    labels = iter(str(i).encode() for i in range(1,21))
    frame = re.sub(rb'<a:t>.*?</a:t>',lambda _: b'<a:t>'+next(labels)+b'</a:t>',frame,flags=re.S)
    frame = re.sub(rb'name="[^"]*"', b'name="Grid"', frame)
    doc = numbered()
    doc[SLIDE] = doc[SLIDE].replace(SHAPE,frame)
    return doc


class Grid(unittest.TestCase):
    def test_grid(self):
        doc = table()
        result = n.read(doc,[])
        self.assertEqual(result['status'],'strict',str(result)[:150])
        cells = result['pages'][0]['items']
        self.assertEqual([c['text'] for c in cells],list(map(str,range(1,21))))


        for i, cell in enumerate(cells):
            row, col = divmod(i, 4)
            expected = ([76.8, 393.6, 662.4, 931.2][col], 163.2 + 57.6 * row,
                        268.8 if col else 316.8, 57.6)
            for a, b in zip(cell['rect'], expected, strict=True):
                self.assertAlmostEqual(a, b)
            self.assertEqual(cell['insets'], [9.6, 4.8, 9.6, 4.8])
            self.assertEqual(cell['cellBorder'], 'C9CFDD')
            if not row:
                self.assertEqual((cell['align'], cell['anchor'], cell['bold'],
                                  cell['ink'], cell['fill']), (1, 1, True, 'FFFFFF', '1E2761'))
                self.assertAlmostEqual(cell['px'], 1600 / 75)

    def reject(self, doc):
        for mode in ([], ['--compatible']):
            result = n.read(doc, mode)
            self.assertIn(result['status'], ('invalid', 'unsupported'))
            self.assertFalse(result.get('pages'))

    def test_hidden(self):
        hidden = q.edit(table(), SLIDE, 'name="Grid"', 'name="Grid" hidden="1"')
        self.assertEqual(n.read(hidden, [])['pages'][0]['items'], [])
        doc = q.edit(table(), SLIDE, '<p:sld ', '<p:sld show="0" ')
        self.reject(q.edit(doc, SLIDE, 'name="Grid"', 'name="Grid" hidden="zzz"'))

    def test_empty(self):
        empty = q.edit(table(), SLIDE, '<a:t>1</a:t>', '<a:t/>')
        self.assertEqual(n.read(empty, [])['status'], 'strict')
        for old, new in [('marL="91440"', 'marL="3017520"'), ('h="548640"', 'h="116840"')]:
            with self.subTest(old=old):
                self.reject(q.edit(empty, SLIDE, old, new))

    def test_bad_grid(self):
        for old, new in [('D42A27DB', 'D42A27DA'), ('/2006/table', '/2006/chart'),
                         ('w="3017520"', 'w="3017521"'), ('<a:tc>', '<a:tc gridSpan="2">'),
                         ('<a:tc>', '<a:tc/><a:tc>'), ('C9CFDD', 'C9CFDE'),
                         ('w="9525"', 'w="9526"'), ('h="548640"', 'h="39014400"'),
                         ('<a:tblPr/>', '<a:tblPr><a:extLst/></a:tblPr>'),
                         ('dirty="0">', 'dirty="0"><a:hlinkClick r:id="bad"/>')]:
            with self.subTest(old=old):
                self.reject(q.edit(table(), SLIDE, old, new))


if __name__ == '__main__':
    unittest.main()
