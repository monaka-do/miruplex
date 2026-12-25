"""A28-26: one isolated line chart and its original embedded worksheet."""
import re
import unittest
from a28 import q, n, SLIDE, inputs, pinned, scan
from load_summary import summarize

BAR = 'ppt/charts/chart3.xml'

def control(repair=True, slides=1):
    src = q.parts(next(v for h, v in pinned(inputs()).items() if h.startswith('8042790f')))
    d = n.deck(slides, False)
    d.update({k:v for k,v in src.items() if k.startswith(('ppt/charts/', 'ppt/embeddings/'))})
    if repair:
        c = d[BAR].replace(b'<c:lineChart>', b'<c:lineChart><c:grouping val="standard"/>')
        c = c.replace(b'<c:axId val="2094734556"/>', b'').replace(b'<c:invertIfNegative val="0"/>', b'')
        d[BAR] = re.sub(rb'(<c:dLbls>.*?</c:dLbls>)(<c:marker>.*?</c:marker>)', rb'\2\1', c, flags=re.S)
    frame, = re.findall(rb'<p:graphicFrame>.*?</p:graphicFrame>', src[n.slide(3)], re.S)
    d[SLIDE] = re.sub(rb'<p:sp>.*?</p:spTree>', frame+b'</p:spTree>', d[SLIDE], flags=re.S)
    background, = re.findall(rb'<p:bg>.*?</p:bg>', src[n.slide(3)], re.S)
    d[SLIDE] = d[SLIDE].replace(b'<p:spTree>', background+b'<p:spTree>')
    types = b''.join(re.findall(rb'<[^<]*(?:chart|xlsx)[^<]*>', src[n.CT]))
    d[n.CT] = d[n.CT].replace(b'</Types>', types+b'</Types>')
    link, = re.findall(rb'<Relationship [^>]+/chart"[^>]+/>', src[n.rels(n.slide(3))])
    d[n.rels(SLIDE)] = d[n.rels(SLIDE)].replace(b'rId1', b'rId3').replace(b'</Relationships>', link+b'</Relationships>')
    return d


def vectors(doc):
    from xml.etree import ElementTree as ET
    points = []
    for s in ET.fromstring(doc[BAR]).findall('.//{*}ser'):
        categories = [v.text for v in s.findall('{*}cat//{*}pt/{*}v')]
        values = [int(v.text) for v in s.findall('{*}val//{*}pt/{*}v')]
        points.append(list(zip(categories, values, strict=True)))
    return points


class PrimaryLine(unittest.TestCase):
    def test_positive(self):
        doc = control()
        for args in ([], ['--compatible']):
            model = n.read(doc, args)
            self.assertEqual(model['load'], 'strict')
            item, = model['pages'][0]['items']
            self.assertEqual(item['rect'], [48, 105.6, 595.2, 403.2])
            c = item['chart']
            self.assertEqual(c[:8], ['ppt-line',2094734554,2094734552,1000,0,5000,'FF7AB6','7CE0C3'])
            for i, line in enumerate(vectors(doc)):
                self.assertEqual(list(zip(c[10::3], c[11+i::3], strict=True)), line)

    def reject(self, doc):
        for args in ([], ['--compatible']):
            result = n.read(doc, args)
            self.assertFalse(result.get('pages'))
            self.assertNotIn('model', result)

    def test_explicit_profile(self):
        doc = control(False)
        for args in ([], ['--trial']):
            self.assertFalse(n.read(doc, args).get('pages'))
        result = n.read(doc, ['--compatible'])
        self.assertEqual(result['load'], 'compatible')
        rule = 'P-LINE-PROFILE-01/1.0'
        self.assertEqual(result['compatibility']['rule'], rule)
        self.assertEqual(result['compatibility']['original'], n.read(doc, []))
        self.assertEqual(result['compatibility']['changes'],
                         [[list(doc).index(BAR)+1, doc[BAR].index(b'<c:lineChart>')]])
        self.assertEqual(scan(q.package(doc), True)['warnings'], [rule])
        summary = summarize([q.package(doc)], compatible=True)
        self.assertEqual(summary['opened'], 1)
        self.assertEqual(summary['documents'][0]['reason'], 'compatible')
        self.assertEqual(result['pages'][0]['items'][0]['chart'],
                         n.read(control(), [])['pages'][0]['items'][0]['chart'])

    def test_profile_boundaries(self):
        doc = control(False)
        chart = doc[BAR]
        tail = b'<c:axId val="2094734556"/>'
        invert = b'<c:invertIfNegative val="0"/>'
        def swap(c, count=0):
            return re.sub(rb'(<c:dLbls>.*?</c:dLbls>)(<c:marker>.*?</c:marker>)',
                          rb'\2\1', c, count=count, flags=re.S)
        for mask in range(1, 15):
            with self.subTest(partial=mask):
                c = chart
                if mask & 1:
                    c = c.replace(b'<c:lineChart>', b'<c:lineChart><c:grouping val="standard"/>')
                if mask & 2:
                    c = c.replace(tail, b'')
                if mask & 4:
                    c = c.replace(invert, b'')
                if mask & 8:
                    c = swap(c)
                self.assertNotEqual(chart, c)
                self.reject({**doc, BAR:c})
        for invalid in [
            swap(chart, 1), chart.replace(invert, b'', 1),
            chart.replace(invert, b'<c:invertIfNegative val="1"/>', 1),
            chart.replace(tail, b'<c:axId val="2094734552"/>'),
            chart.replace(tail, tail+tail),
            chart.replace(b'<c:crossAx val="2094734552"', b'<c:crossAx val="2094734556"'),
            chart.replace(b'<c:size val="8"', b'<c:size val="9"', 1),
            chart.replace(b'<c:autoUpdate val="0"', b'<c:autoUpdate val="1"'),
            chart.replace(b'<c:v>', b'<c:v>wrong', 1)
        ]:
            self.assertNotEqual(chart, invalid)
            self.reject({**doc, BAR:invalid})

    def test_invalid(self):
        doc = control()
        for old,new in [
            (b'<c:grouping val="standard"/>',b''),
            (b'<c:grouping val="standard"/>',b'<c:grouping val="stacked"/>'),
            (b'<c:crossAx val="2094734552"',b'<c:crossAx val="101"'),
            (b'</c:lineChart>',b'<c:axId val="101"/></c:lineChart>'),
            (b'<c:smooth val="0"',b'<c:smooth val="1"'),
            (b'<c:showVal val="0"',b'<c:showVal val="1"'),
            (b'<c:v>',b'<c:v>wrong'),
            (b'<c:autoUpdate val="0"',b'<c:autoUpdate val="1"'),
        ]:
            with self.subTest(field=old):
                self.assertIn(old,doc[BAR])
                self.reject({**doc,BAR:doc[BAR].replace(old,new,1)})

    def test_cache_mismatch(self):
        doc = control()
        match = re.search(rb'<c:numCache>.*?<c:v>([0-9]+)</c:v>', doc[BAR], re.S)
        a,b = match.span(1)
        self.reject({**doc,BAR:doc[BAR][:a]+str(int(match[1])+1).encode()+doc[BAR][b:]})

    def test_book(self):
        doc = control()
        rel = 'ppt/charts/_rels/chart3.xml.rels'
        self.assertIn(b'Target="',doc[rel])
        self.reject({**doc, rel:re.sub(b'Target="[^"]+"', b'TargetMode="External" Target="https://invalid.example/"', doc[rel])})
        book, = [k for k in doc if k.endswith('.xlsx')]
        parts = q.parts(doc[book])
        parts['xl/embeddings/again.xlsx'] = doc[book]
        self.reject({**doc,book:q.package(parts)})


if __name__ == '__main__':
    unittest.main()
