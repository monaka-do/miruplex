"""A28. 2:1 reduction is limited to visible slide-local backgrounds."""
import re
import unittest
from a28_background import BG, MEDIA, PIC, a28, n, q, sample


def large():
    raw, = [v for h,v in a28.pinned(a28.inputs()).items() if h.startswith('8042790f')]
    parts = q.parts(raw)
    doc = sample()
    doc[q.P] = doc[q.P].replace(b'12192000', b'9144000').replace(b'6858000', b'5143500')
    doc[MEDIA] = list(parts.values())[32]
    doc[a28.SLIDE] = doc[PIC].replace(BG, b'')
    doc[n.rels(a28.SLIDE)] = re.sub(rb'<Relationship Id="rPic"[^>]+/>', b'', doc[n.rels(PIC)])
    doc = {k:v for k,v in doc.items() if not k.startswith(('ppt/charts/', 'ppt/embeddings/'))}
    doc[n.CT] = re.sub(rb'<[^<]*(?:chart|xlsx)[^<]*>', b'', doc[n.CT])
    return doc


class Stream(unittest.TestCase):
    def test_background(self):
        doc = large()
        self.assertEqual(n.read(doc, [])['status'], 'limit')
        result = n.read(doc, ['--compatible'])
        self.assertIn('pages', result, result.get('status'))
        self.assertEqual(result['load'],'compatible')
        self.assertEqual(result['compatibility']['rule'],'P-PNG-STREAM-01/1.0')
        item, = result['pages'][1]['items']
        self.assertEqual(item['rect'], [0,0,960,540])
        self.assertEqual(item['image'], list(doc).index(MEDIA)+1)


    def test_two_surfaces_and_late_corruption(self):
        doc = large()
        second = MEDIA.replace('1-1','2-1')
        doc[second] = doc[MEDIA]
        doc[a28.SLIDE] = doc[PIC]
        doc[n.rels(a28.SLIDE)] = doc[n.rels(PIC)].replace(b'image-1-1',b'image-2-1')
        self.assertFalse(n.read({**doc,n.rels(a28.SLIDE): doc[n.rels(PIC)]}, ['--compatible']).get('pages'))
        result = n.read(doc, ['--compatible'])
        self.assertEqual(result.get('load'), 'compatible', result.get('status'))
        self.assertEqual([p['items'][0]['image'] for p in result['pages']],
                         [list(doc).index(path)+1 for path in (second,MEDIA)])
        for path in (MEDIA,second):
            bad = doc[path][:-1] + bytes([doc[path][-1]^1])
            self.assertFalse(n.read({**doc,path:bad}, ['--compatible']).get('pages'))

    def test_wrong_size_and_hidden(self):
        doc = large()
        for path,old,new in [(q.P,b'9144000',b'9145000'), (PIC,b'<p:sld ',b'<p:sld show="0" ')]:
            self.assertIn(old,doc[path])
            result = n.read({**doc,path:doc[path].replace(old,new,1)}, ['--compatible'])
            self.assertNotIn('pages',result)


if __name__ == '__main__':
    unittest.main()
