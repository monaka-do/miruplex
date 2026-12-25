"""A28. Fixed synthetic foreground projections, never score as original display."""
import json
import re
import subprocess
import unittest

from a28 import SLIDE, n, q
from a289 import duplicate
import a28_foreground as fg

PPR = b'<a:pPr indent="0" marL="0"><a:spcAft><a:spcPts val="200"/></a:spcAft><a:buNone/></a:pPr>'
DUP = 'P-DUP-PPR-01/1.0'
BULLET = 'P-BULLET-SIZE-01/1.0'


def read(box, compatible=False):
    boxes = box if isinstance(box, tuple) else (box,)
    doc = n.deck(len(boxes), False)
    doc[q.P] = doc[q.P].replace(b'9144000', b'12192000').replace(b'screen4x3', b'screen16x9')
    for i, shape in enumerate(boxes,1):
        key = n.slide(i)
        doc[key] = re.sub(rb'<p:sp>.*?</p:spTree>', lambda m:shape+b'</p:spTree>', doc[key], flags=re.S)
    args = [fg.BINARY] + (['--compatible'] if compatible else [])
    return json.loads(subprocess.run(args, input=q.package(doc), check=True, capture_output=True).stdout)


class Foreground(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw, = [v for h,v in fg.pinned(fg.inputs()).items() if h.startswith('8042790f')]
        cls.d = fg.without_images(raw)

    def test_duplicate(self):
        box = fg.shapes(self.d,17)[2][0]
        self.assertFalse(read(box).get('load'))
        control = read(box.replace(b'</a:r>'+PPR,b'</a:r>'))
        self.assertEqual(control.get('load'), 'strict')
        r = read(box,True)
        self.assertEqual(r['compatibility']['rule'], DUP)
        self.assertEqual(len(r['compatibility']['changes']),18)
        items = r['pages'][0]['items']
        self.assertEqual(len(items),8)
        self.assertEqual([x['text'] for x in items], [x['text'] for x in control['pages'][0]['items']])
        self.assertEqual([len(x.get('runs',[]))//6 for x in items], [0,9,7,4,0,0,2,0])
        for replacement in (b'', PPR+PPR, PPR.replace(b'200', b'201'), PPR.replace(b'buNone', b'buChar')):
            self.assertFalse(read(box.replace(b'</a:r>'+PPR,b'</a:r>'+replacement,1), True).get('load'))
        self.assertFalse(read(box.replace(b'<p:cNvPr ',b'<p:cNvPr hidden="1" ',1),True).get('load'))

    def test_no_mixed_repairs(self):
        code = fg.shapes(self.d,17)[2][0]
        old = re.search(rb'<p:sp>.*?</p:sp>', duplicate()[SLIDE], re.S)[0]
        for boxes in ((old, code), (code, old), (code, code)):
            with self.subTest(new_first=boxes[0] == code, new_second=boxes[1] == code):
                r = read(boxes,True)
                self.assertEqual(r.get('stage'),'Structure')
                self.assertFalse(r.get('load'))
        self.assertEqual(read((old,old),True).get('load'),'compatible')

    def test_list(self):
        box = fg.shapes(self.d,17)[3][0]
        self.assertFalse(read(box).get('load'))
        r = read(box,True)
        self.assertEqual(r.get('load'), 'compatible')
        self.assertEqual(r['compatibility']['rule'],BULLET)
        items = r['pages'][0]['items']
        self.assertEqual([v['text'] for v in items[1::2]], ['▸']*3)
        self.assertAlmostEqual(items[1]['rect'][1]-items[0]['rect'][1],38.)
        self.assertAlmostEqual(items[2]['rect'][0]-items[1]['rect'][0],36.)
        self.assertFalse(read(box.replace(b'&#x25B8;',b'X',1),True).get('load'))

    def test_headings(self):
        for i,j,px in ((13,0,4000/75),(21,2,80)):
            box = fg.shapes(self.d,i)[j][0]
            r = read(box.replace(b'FFFFFF',b'333333'))
            self.assertEqual(r.get('status'),'strict')
            a,b = r['pages'][0]['items']
            self.assertEqual(a['px'],px)
            self.assertAlmostEqual(a['rect'][1]+a['rect'][3],b['rect'][1])

    def test_wrapped_shadow(self):
        shape = fg.shapes(self.d,25)[1][0].replace(b'FFFFFF',b'333333')
        shape = re.sub(rb'<a:t>.*?</a:t>', ('<a:t>'+'山'*14+'</a:t>').encode(), shape)
        shape = re.sub(rb'cy="[0-9]+"', b'cy="2100000"', shape)
        self.assertEqual(read(re.sub(rb'<a:effectLst>.*?</a:effectLst>',b'',shape))['status'],'strict')
        self.assertFalse(bool(read(shape).get('pages')))

    def test_shadow(self):
        box = fg.shapes(self.d,25)[1][0].replace(b'FFFFFF',b'333333')
        r = read(box)
        self.assertEqual(r.get('status'),'strict')
        a, = r['pages'][0]['items']
        self.assertIsNone(a['fill'])
        self.assertEqual(a['shadow'],[0,-50800/9525,127000/9525,'FF7AB6',.6])
        self.assertFalse(read(box.replace(b'kx="0"',b'kx="1"'),True).get('load'))


if __name__ == '__main__':
    unittest.main()
