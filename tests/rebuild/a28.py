"""A28-3. Construct one slide with two checked chart workbooks, never score this as an original."""
import re
import unittest

import a18_1 as n
from a18_1 import q
from audit_stops import inputs, pinned
from diagnose import scan

SLIDE = n.slide(1)
BAR = 'ppt/charts/chart1.xml'
DONUT = 'ppt/charts/chart2.xml'


def control():
    source = q.parts(next(v for h, v in pinned(inputs()).items() if h.startswith('6875b104')))
    doc = n.deck(1, False)
    doc.update({k: v for k, v in source.items() if k.startswith(('ppt/charts/', 'ppt/embeddings/'))})
    doc[BAR] = doc[BAR].replace(b'<c:axId val="2094734556"/>', b'', 1)
    types = b''.join(re.findall(rb'<[^<]*(?:chart|xlsx)[^<]*>', source[n.CT]))
    doc[n.CT] = doc[n.CT].replace(b'</Types>', types+b'</Types>')
    frames = b''.join(re.findall(rb'<p:graphicFrame>.*?</p:graphicFrame>', source[n.slide(3)], re.S))
    doc[SLIDE] = re.sub(b'<p:sp>.*?</p:spTree>', frames+b'</p:spTree>', doc[SLIDE], flags=re.S)
    doc[q.P] = doc[q.P].replace(b'9144000', b'12192000').replace(b'screen4x3', b'screen16x9')
    rels = n.rels(SLIDE)
    edges = b''.join(re.findall(rb'<Relationship [^>]+/chart"[^>]+/>', source[n.rels(n.slide(3))]))
    doc[rels] = doc[rels].replace(b'rId1', b'rId3').replace(b'</Relationships>', edges+b'</Relationships>')
    return doc


class Charts(unittest.TestCase):
    def test_pair(self):
        result = n.read(control(), [])
        self.assertEqual(result['status'], 'strict')
        items = result['pages'][0]['items']
        self.assertEqual(len(items), 2)
        self.assertEqual([item['rect'] for item in items],
                         [[57.6, 144., 710.4, 499.2], [806.4, 144., 422.4, 384.]])
        for item, path in zip(items, (BAR, DONUT)):
            doc = control()
            for key, part, prefix in [('element', SLIDE, b'<p:graphicFrame>'),
                                      ('plot', path, b'<c:plotArea>')]:
                ident, offset, explicit = item['origin'][key]
                self.assertTrue(explicit and doc[part][offset:].startswith(prefix))
                self.assertEqual(ident, list(doc).index(part)+1)
        self.assertEqual(items[0]['chart'][14:17], [10., 0., 30.])
        self.assertEqual(items[0]['chart'][2:4], ['81A4CD', '1E2761'])
        self.assertEqual(items[1]['chart'][2:6], ['1E2761','3E7CB1','81A4CD','F2A541'])

    def test_a29_causes(self):
        raw = next(v for h, v in pinned(inputs()).items() if h.startswith('6875b104'))
        report = scan(raw, True)
        self.assertEqual([(r['part'], r['reason']) for r in report['issues']],
                         [(48, 'extra-axis-reference'), (51, 'mixed-picture-chart')])
        self.assertEqual(report['load'], 'rejected')
        doc = control()
        doc[BAR] = q.parts(raw)[BAR]
        for mode in (False, True):
            result = scan(q.package(doc), mode)
            self.assertEqual([r['reason'] for r in result['issues']], ['extra-axis-reference'])
            self.assertEqual(result['load'], 'rejected')

    def test_order(self):
        doc = control()
        a, b = re.findall(rb'<p:graphicFrame>.*?</p:graphicFrame>', doc[SLIDE], re.S)
        doc[SLIDE] = doc[SLIDE].replace(a+b, b+a)
        result = n.read(doc, [])
        self.assertEqual([i['chart'][1] for i in result['pages'][0]['items']], [4,2])

    def test_hidden(self):
        doc = control()
        hidden = doc[SLIDE].replace(b'<p:cNvPr id="3"', b'<p:cNvPr hidden="1" id="3"')
        result = n.read({**doc, SLIDE: hidden}, [])
        self.assertEqual(len(result['pages'][0]['items']), 1)
        self.assertEqual(result['pages'][0]['items'][0]['chart'][1], 4)
        result = n.read({**doc, SLIDE: doc[SLIDE].replace(b'<p:sld ', b'<p:sld show="0" ')}, [])
        self.assertFalse(result['pages'][0]['items'])

    def test_reject(self):
        doc = control()
        for path, old, new in [
            (SLIDE,b'id="4"',b'id="3"'),
            (SLIDE,b'cx="6766560"',b'cx="0"'),
            (SLIDE,b'<p:xfrm>',b'<p:xfrm rot="60">'),
            (SLIDE,b'r:id="rId2"',b'r:id="rId1"'),
            (SLIDE,b'<p:nvPr>',b'<p:nvPr><p:ph/>'),
            (BAR,b'<c:gapWidth val="150"',b'<c:gapWidth val="149"'),
            (BAR,b'val="000000"',b'val="FFFFFF"'),
            (BAR,b'sz="1400"',b'sz="100"'),
            (BAR,b'<a:t>',b'<a:t>'+b'M'*80),
            (BAR,b'<c:crossAx val="2094734552"',b'<c:crossAx val="1"'),
            (DONUT,b'<c:holeSize val="55"',b'<c:holeSize val="54"'),
            (DONUT,b'<c:firstSliceAng val="0"',b'<c:firstSliceAng val="18"'),
            (DONUT,b'<c:showPercent val="1"',b'<c:showPercent val="0"'),
        ]:
            with self.subTest(part=path, field=old):
                self.assertIn(old, doc[path])
                changed = {**doc, path: doc[path].replace(old, new, 1)}
                for mode in ([], ['--compatible']):
                    result = n.read(changed, mode)
                    self.assertIn(result['status'], ('invalid','unsupported'))
                    self.assertFalse(result.get('pages'))
                    self.assertNotIn('model', result)



if __name__ == '__main__':
    unittest.main()
