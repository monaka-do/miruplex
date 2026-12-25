"""A28-3. Construct one slide with two checked chart workbooks, never score this as an original."""
import re
import unittest

import a18_1 as n
from a18_1 import q
from audit_stops import inputs, pinned
from diagnose import scan

AXIS = 'P-BAR-AXIS-01/1.0'
SLIDE = n.slide(1)
BAR = 'ppt/charts/chart1.xml'
DONUT = 'ppt/charts/chart2.xml'


def control(slides=1):
    source = q.parts(next(v for h, v in pinned(inputs()).items() if h.startswith('6875b104')))
    doc = n.deck(slides, False)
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


def extra_axis():
    doc = control()
    raw = next(v for h, v in pinned(inputs()).items() if h.startswith('6875b104'))
    doc[BAR] = q.parts(raw)[BAR]
    return doc


PIC = n.slide(2)


def pictures(together=False):
    source = q.parts(next(v for h,v in pinned(inputs()).items() if h.startswith('6875b104')))
    doc = control(2)
    doc[BAR] = source[BAR]
    target = SLIDE if together else PIC
    pic = re.search(rb'<p:pic>.*?</p:pic>', source[SLIDE], re.S)[0]
    pic = pic.replace(b'id="4"', b'id="41"').replace(b'rId1', b'rPic')
    if together:
        doc[target] = doc[target].replace(b'</p:spTree>', pic+b'</p:spTree>')
    else:
        doc[target] = re.sub(b'<p:sp>.*?</p:spTree>', pic+b'</p:spTree>', doc[target], flags=re.S)
    edge = re.search(rb'<Relationship [^>]+/image"[^>]+/>', source[n.rels(SLIDE)])[0]
    doc[n.rels(target)] = doc[n.rels(target)].replace(b'</Relationships>', edge.replace(
        b'rId1', b'rPic')+b'</Relationships>')
    doc[n.CT] = doc[n.CT].replace(b'</Types>', b'<Default Extension="png" ContentType="image/png"/></Types>')
    doc['ppt/media/image-1-1.png'] = source['ppt/media/image-1-1.png']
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
        self.assertEqual(report['issues'], [])
        self.assertEqual(report['findings'], [])
        self.assertEqual(report['warnings'][-4:], [AXIS, 'P-DUP-PPR-01/1.0', 'P-BULLET-SIZE-01/1.0', 'P-CHEVRON-INSET-01/1.0'])
        self.assertEqual(report['load'], 'compatible')
        report = scan(q.package(pictures(True)), True)
        self.assertEqual([(r['part'], r['reason']) for r in report['issues']],
                         [(43, 'mixed-picture-chart'), (46, 'mixed-picture-chart')])
        self.assertEqual(report['load'], 'rejected')

    def test_disjoint(self):
        doc = pictures()
        result = n.read(doc, ['--compatible'])
        self.assertEqual(result['load'], 'compatible')
        self.assertEqual(len(result['pages']), 2)
        self.assertEqual(len(result['pages'][0]['items']), 2)
        pic, = result['pages'][1]['items']
        self.assertEqual(pic['rect'], [1056.,57.6,144.,144.])
        self.assertTrue(pic['image'])
        self.assertEqual(pic['sources'], [list(doc).index(PIC)+1, len(doc)])
        for old, new in [
            (b'<p:sld ', b'<p:sld show="0" '),
            (b'id="41"',b'id="41" hidden="1"'),
            (b'<a:xfrm>',b'<a:xfrm rot="5400000">'),
            (b'noChangeAspect="1"',b'noChangeAspect="0"'),
            (b'<a:stretch>',b'<a:srcRect/><a:stretch>'),
            (b'r:embed="rPic"',b'r:embed="bad"'),
            (b'<p:pic>',b'<p:pic/><p:pic>'),
        ]:
            with self.subTest(token=old):
                self.assertIn(old, doc[PIC])
                self.assertEqual(scan(q.package({**doc,PIC:doc[PIC].replace(old,new,1)}),True)['load'], 'rejected')
        damaged = {**doc,'ppt/media/image-1-1.png':doc['ppt/media/image-1-1.png'][:-8]}
        self.assertEqual(scan(q.package(damaged),True)['load'],'rejected')

    def test_extra_axis_explicit_only(self):
        doc = extra_axis()
        for mode in ([], ['--trial']):
            self.assertEqual(n.read(doc, mode)['status'], 'unsupported')
        result = scan(q.package(doc))
        self.assertEqual([r['reason'] for r in result['issues']], ['extra-axis-reference'])
        self.assertEqual(result['load'], 'rejected')
        repaired = n.read(doc, ['--compatible'])
        self.assertEqual(repaired['status'], 'compatible')
        self.assertEqual(repaired['compatibility']['rule'], AXIS)
        self.assertEqual(repaired['compatibility']['changes'], [
            [list(doc).index(BAR)+1, doc[BAR].index(b'<c:axId val="2094734556"')]])
        valid = n.read(control(), [])
        for a, b in zip(repaired['pages'][0]['items'], valid['pages'][0]['items'], strict=True):
            self.assertEqual(a['chart'], b['chart'])
            self.assertEqual(a['rect'], b['rect'])
        self.assertEqual(scan(q.package(control()), True)['warnings'], [])
        self.assertEqual(scan(q.package(doc), True)['warnings'], [AXIS])

    def test_extra_axis_boundary(self):
        doc = extra_axis()
        x, y, z = re.findall(rb'<c:axId val="[0-9]+"/>', doc[BAR])[:3]
        for before, after in [
            (x+y+z,z+x+y), (x+y+z,x+z+y), (z,x), (z,y), (z,z+z),
            (z,b'<c:axId val="-1"/>'),
            (b'<c:crossAx val="2094734552"',b'<c:crossAx val="2094734556"'),
            (b'<c:v>30</c:v>',b'<c:v>31</c:v>'),
            (b'<c:gapWidth val="150"',b'<c:gapWidth val="151"'),
        ]:
            self.assertIn(before,doc[BAR])
            changed = {**doc, BAR:doc[BAR].replace(before,after,1)}
            result = scan(q.package(changed), True)
            self.assertEqual(result['load'], 'rejected')
            self.assertNotIn(AXIS,result['warnings'])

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



class LayoutPrompt(unittest.TestCase):
    layout = 'ppt/slideLayouts/slideLayout1.xml'
    master = 'ppt/slideMasters/slideMaster1.xml'

    def fixture(self, custom=True):
        doc = n.deck(1, False)
        for path in (SLIDE, self.layout):
            doc[path] = doc[path].replace(b'type="ctrTitle"', b'type="title" idx="0"')
        layout = doc[self.layout]
        layout = re.sub(rb'<a:t>.*?</a:t>', b'<a:t>PRIVATE_PROMPT</a:t>', layout, count=1)
        layout = layout.replace(b'<a:lstStyle/>',
            b'<a:lstStyle><a:lvl1pPr><a:defRPr sz="2800"/></a:lvl1pPr></a:lstStyle>', 1)
        if custom:
            layout = layout.replace(b'<p:ph type="title"', b'<p:ph type="title" hasCustomPrompt="1"', 1)
            layout = layout.replace(b'</p:spPr>', b'<a:ln/></p:spPr>', 1)
            layout = layout.replace(b'<a:bodyPr/>', b'<a:bodyPr wrap="square"/>', 1)
            layout = layout.replace(b'sz="2800"', b'sz="2800" dirty="0"', 1)
            layout = layout.replace(b'<a:endParaRPr ', b'<a:endParaRPr dirty="true" ', 1)
        doc[self.layout] = layout
        self.assertIn(b'PRIVATE_PROMPT', layout)
        return doc

    def test_layout_prompt(self):
        base = self.fixture(False)
        doc = self.fixture()
        for mode in ([], ['--compatible']):
            before = n.read(base, mode)
            self.assertEqual(before['status'], 'strict')
            actual = n.read(doc, mode)
            self.assertEqual(actual['status'], 'strict')
            self.assertNotIn('PRIVATE_PROMPT', str(actual))
            items = actual['pages'][0]['items']
            old = before['pages'][0]['items']
            for key in ('text', 'px', 'rect', 'bold', 'ink', 'anchor'):
                self.assertEqual([i[key] for i in items], [i[key] for i in old])
            self.assertEqual([i['text'] for i in items], ['月次報告', '営業チーム'])
            self.assertEqual(items[0]['rect'], [72., 2130425/9525, 816., 1470025/9525])
            origin = items[0]['origin']
            for prop in ('layoutIdx', 'off', 'ext', 'size', 'masterIdx', 'slideIdx'):
                owner = {'masterIdx': self.master, 'slideIdx': SLIDE}.get(prop, self.layout)
                self.assertEqual(origin[prop][0], list(doc).index(owner)+1, prop)
            self.assertAlmostEqual(items[0]['px'], 28*96/72)

    def test_unused_body_prompt(self):
        doc = self.fixture()
        raw = doc[self.layout]
        first = re.search(rb'<p:sp>.*?</p:sp>', raw, re.S)[0]
        body = first.replace(b'id="2"', b'id="90"').replace(b'idx="0"', b'idx="101"')
        body = body.replace(b'type="title"', b'type="body"').replace(b'PRIVATE_PROMPT', b'PRIVATE_BODY')
        doc[self.layout] = raw.replace(first, first+body)
        for mode in ([], ['--compatible']):
            result = n.read(doc, mode)
            self.assertEqual(result['status'], 'strict')
            self.assertNotIn('PRIVATE_', str(result))
            self.assertEqual([i['text'] for i in result['pages'][0]['items']], ['月次報告', '営業チーム'])

    def test_layout_boundaries(self):
        doc = self.fixture()
        for part, old, new in [
            (self.layout, b'hasCustomPrompt="1"', b'hasCustomPrompt="bad"'),
            (self.layout, b'dirty="0"', b'dirty="bad"'),
            (self.layout, b'wrap="square"', b'wrap="none"'),
            (self.layout, b'<a:ln/>', b'<a:ln w="12700"/>'),
            (self.layout, b'<a:ln/>', b'<a:ln><a:solidFill><a:srgbClr val="000000"/></a:solidFill></a:ln>'),
            (self.layout, b'idx="0"', b'idx="3"'),
            (self.layout, b'<p:ph type="title"', b'<p:ph type="body"'),
            (SLIDE, b'<p:ph type="title"', b'<p:ph type="title" hasCustomPrompt="1"'),
            (self.master, b'<p:ph type="title"', b'<p:ph type="title" hasCustomPrompt="1"'),
        ]:
            self.assertIn(old, doc[part])
            for mode in ([], ['--compatible']):
                with self.subTest(part=part, mutation=new, mode=mode):
                    result = n.read({**doc, part:doc[part].replace(old, new, 1)}, mode)
                    self.assertNotIn('pages', result)
                    self.assertNotIn('PRIVATE_PROMPT', str(result))


class LayoutStatic(unittest.TestCase):
    label = 'Layout286'
    other = 'ppt/slideLayouts/slideLayout2.xml'

    @classmethod
    def fixture(cls, owner=q.L):
        # Keep the layout geometry and styling, but use only a synthetic label.
        source = q.parts(next(v for h, v in pinned(inputs()).items() if h.startswith('6875b104')))
        layout = source['ppt/slideLayouts/slideLayout3.xml']
        shape = re.findall(rb'<p:sp>.*?</p:sp>', layout, re.S)[1]
        assert b'<p:ph' not in shape and shape.count(b'<a:t>') == 1
        shape = re.sub(rb'<a:t>.*?</a:t>', b'<a:t>'+cls.label.encode()+b'</a:t>', shape, flags=re.S)
        shape = shape.replace(b'id="3"', b'id="901"', 1)
        doc = n.deck(2, False)
        doc[q.P] = doc[q.P].replace(b'9144000', b'12192000').replace(b'screen4x3', b'screen16x9')
        end = b'</p:spTree>'
        assert b'id="901"' not in doc[owner] and end in doc[owner]
        doc[owner] = doc[owner].replace(end, shape+end)
        return doc

    def test_shared_layout(self):
        doc = self.fixture()
        layout = list(doc).index(q.L)+1
        shape = doc[q.L].rindex(b'<p:sp>')
        for mode in ([], ['--compatible']):
            result = n.read(doc, mode)
            self.assertEqual(result['status'], 'strict')
            self.assertEqual(len(result['pages']), 2)
            for pos, page in enumerate(result['pages'], 1):
                self.assertEqual(page['part'], list(doc).index(n.slide(pos))+1)
                self.assertEqual(page['size'], [1280.,720.])
                expected = (['月次報告', '営業チーム'], ['今後の計画', '第 2 四半期'])[pos-1]
                self.assertEqual([i['text'] for i in page['items']], [self.label, *expected])
                item = page['items'][0]
                self.assertEqual(item['preset']['kind'], 'textBox')
                self.assertEqual(item['preset']['frame'], [57.6,672.,576.,28.8])
                line = 10*96/72*1.25
                for value, expected_pos in zip(item['rect'], [57.6, 672+(28.8-line)/2, 576., line], strict=True):
                    self.assertAlmostEqual(value, expected_pos)
                self.assertEqual((item['anchor'], item['ink'], item['fill']), (1,'8A8FA0',None))
                self.assertAlmostEqual(item['px'], 10*96/72)
                origins = item['origin']
                self.assertEqual(origins['element'], [layout, shape, True])
                for prop in ('off', 'ext', 'size', 'ink'):
                    self.assertEqual(origins[prop][0], layout)
                self.assertNotIn('layoutIdx', origins)
                self.assertEqual(item['sources'], [layout, list(doc).index(LayoutPrompt.master)+1])

    def test_nonvisible(self):
        doc = self.fixture()
        hidden = q.edit(doc, q.L, 'id="901"', 'id="901" hidden="1"')
        unused = self.fixture(self.other)
        for mode in ([], ['--compatible']):
            for excluded in (hidden, unused):
                result = n.read(excluded, mode)
                self.assertEqual(result['status'], 'strict')
                self.assertNotIn(self.label, str(result))
                self.assertEqual([len(p['items']) for p in result['pages']], [2,2])
            result = n.read(q.edit(doc, SLIDE, '<p:sld ', '<p:sld show="0" '), mode)
            self.assertEqual(result['status'], 'strict')
            first, second = result['pages']
            self.assertTrue(first['hidden'])
            self.assertEqual(first['items'], [])
            self.assertEqual(second['items'][0]['text'], self.label)

    def test_static_limits(self):
        doc = self.fixture()
        self.reject(q.edit(doc, q.L, 'y="6400800"', 'y="2130425"'), stage='Layout')  # covered by title
        for old, new in [
            ('<a:lstStyle/><a:p><a:pPr indent="0"', '<a:lstStyle><a:lvl1pPr/></a:lstStyle><a:p><a:pPr indent="0"'),
            ('sz="1000" dirty="0"', 'sz="1000" dirty="bad"'),
            ('y="6400800"', 'y="6858000"'),  # outside slide
            ('<a:ln></a:ln>', '<a:ln w="12700"/>'),
            ('<a:ln></a:ln>', '<a:ln><a:solidFill><a:srgbClr val="000000"/></a:solidFill></a:ln>'),
            ('id="901"', 'id="2"'),
            ('<p:sldLayout ', '<p:sldLayout showMasterSp="0" '),
        ]:
            with self.subTest(change=new):
                self.reject(q.edit(doc, q.L, old, new))
        self.reject(self.fixture(LayoutPrompt.master))
        self.reject(q.edit(doc, SLIDE, '<p:sld ', '<p:sld showMasterSp="0" '))

    def reject(self, doc, stage='Structure'):
        for mode in ([], ['--compatible']):
            result = n.read(doc, mode)
            self.assertEqual(result.get('stage'), stage)
            self.assertIn(result['status'], ('invalid', 'unsupported'))
            self.assertFalse(result.get('pages'))
            self.assertNotIn(self.label, str(result))


def single_title():
    """A28-7. One synthetic slide using the original layout, master and image."""
    source = q.parts(next(v for h, v in pinned(inputs()).items() if h.startswith('6875b104')))
    layout = 'ppt/slideLayouts/slideLayout2.xml'
    links = {
        '_rels/.rels': {3},                 # officeDocument
        n.rels(q.P): {1, 2},               # master, first slide
        n.rels(SLIDE): {1, 2},             # image, selected layout
        n.rels(layout): {1},               # master
        n.rels(q.M): {2, 4},               # selected layout, theme
    }
    keep = {n.CT, q.P, q.M, layout, SLIDE, n.THEME, 'ppt/media/image-1-1.png', *links}
    doc = {k: v for k, v in source.items() if k in keep}
    assert set(doc) == keep
    for path, ids in links.items():
        doc[path] = re.sub(rb'<Relationship Id="rId(\d+)"[^>]*/>',
                           lambda m: m[0] if int(m[1]) in ids else b'', doc[path])
    doc[n.CT] = re.sub(rb'<Override PartName="/([^"]+)"[^>]*/>',
                       lambda m: m[0] if m[1].decode() in keep else b'', doc[n.CT])
    doc[n.CT] = re.sub(rb'<Default Extension="(?!(?:xml|rels|png)")[^>]*/>', b'', doc[n.CT])
    doc[q.P] = re.sub(rb'<p:notesMasterIdLst>.*?</p:notesMasterIdLst>', b'', doc[q.P])
    doc[q.P] = re.sub(rb'<p:sldId id="\d+" r:id="(?!rId2")[^>]*/>', b'', doc[q.P])
    doc[q.M] = re.sub(rb'<p:sldLayoutId id="\d+" r:id="(?!rId2")[^>]*/>', b'', doc[q.M])
    # The original editing sections also refer to the omitted slides.
    doc[q.P] = re.sub(rb'<p:extLst>.*?</p:extLst>', b'', doc[q.P], flags=re.S)
    labels = iter(('月次報告', '営業チーム'))
    doc[SLIDE], count = re.subn(rb'<a:t>.*?</a:t>', lambda _: f'<a:t>{next(labels)}</a:t>'.encode(),
                                doc[SLIDE], flags=re.S)
    assert count == 2
    return doc


class SlideTitle(unittest.TestCase):
    def test_title_and_body(self):
        doc = single_title()
        slide, layout, master = [list(doc).index(k)+1 for k in (SLIDE, LayoutStatic.other, q.M)]
        for mode in ([], ['--compatible']):
            result = n.read(doc, mode)
            self.assertEqual(result['status'], 'strict')
            page, = result['pages']
            self.assertEqual((page['part'], page['size'], page['background']), (slide, [1280,720], ['1E2761']))
            title, body, logo = page['items']
            for item, label, rect, pt, bold, ink in [
                (title, '月次報告', [76.8,220.8,1123.2,134.4], 44, True, 'FFFFFF'),
                (body, '営業チーム', [76.8,364.8,1123.2,76.8], 20, False, '81A4CD'),
            ]:
                self.assertEqual((item['text'],item['rect'],item['bold'],item['ink']), (label,rect,bold,ink))
                self.assertAlmostEqual(item['px'], pt*96/72)
                origins = item['origin']
                for key in ('element', 'slideIdx', 'off', 'ext', 'size', 'ink'):
                    self.assertEqual(origins[key][0], slide)
                self.assertEqual(origins['layoutIdx'][0], layout)
                self.assertEqual(origins['align'][0], master)
                self.assertNotIn('masterIdx', origins)
            self.assertEqual(logo['rect'], [1056.,57.6,144.,144.])
            self.assertTrue(logo['image'])

    def test_prompt_not_projected(self):
        doc = single_title()
        layout = LayoutStatic.other
        doc[layout] = doc[layout].replace(b'<a:endParaRPr',
            b'<a:r><a:t>PRIVATE_PROMPT</a:t></a:r><a:endParaRPr')
        for mode in ([], ['--compatible']):
            for flag in (b'', b'hasCustomPrompt="false"', b'hasCustomPrompt="1"'):
                slide = doc[SLIDE].replace(b'hasCustomPrompt="1"', flag)
                result = n.read({**doc, SLIDE:slide}, mode)
                self.assertEqual(result['status'], 'strict')
                self.assertNotIn('PRIVATE_PROMPT', str(result))
                self.assertEqual(result['pages'][0]['items'][0]['text'], '月次報告')
            hidden = q.edit(doc, SLIDE, 'id="2"', 'id="2" hidden="1"')
            result = n.read(hidden, mode)
            self.assertEqual(result['status'], 'strict')
            self.assertEqual([i['text'] for i in result['pages'][0]['items']], ['営業チーム', ''])
            self.assertNotIn('月次報告', str(result))

    def test_conflicts(self):
        doc = single_title()
        layout = LayoutStatic.other
        for owner, old, new in [
            (layout, 'idx="100"', 'idx="99"'),
            (layout, 'type="title"', 'type="body"'),
            (layout, 'id="2"', 'id="2" hidden="1"'),
            (SLIDE, 'dirty="0"', 'dirty="bad"'),
            (SLIDE, 'hasCustomPrompt="1"', 'hasCustomPrompt="bad"'),
            (SLIDE, 'type="title"', 'type="title" orient="vert"'),
            (SLIDE, 'wrap="square"', 'wrap="none"'),
            (SLIDE, '<a:ln>', '<a:ln w="9525">'),
            (SLIDE, 'sz="4400"', 'sz="0"'),
            (q.M, 'idx="4294967295"', 'idx="100"'),
            (q.M, 'type="sldNum"', 'type="title"'),
        ]:
            self.assertIn(old.encode(), doc[owner])
            data = {**doc, owner:doc[owner].replace(old.encode(),new.encode(),1)}
            for mode in ([], ['--compatible']):
                with self.subTest(new=new, mode=mode):
                    result = n.read(data, mode)
                    self.assertIn(result['status'], ('unsupported','invalid'))
                    self.assertFalse(result.get('pages'))
                    self.assertNotIn('月次報告', str(result))


GUIDE = b'<a:gd name="adj" fmla="val 4688"/>'


def round_rects(portrait=False, stroke=True):
    """A28-8. Three original cards, isolated from overlaid text on a synthetic slide."""
    source = q.parts(next(v for h, v in pinned(inputs()).items() if h.startswith('6875b104')))
    cards = [sp for sp in re.findall(rb'<p:sp>.*?</p:sp>', source['ppt/slides/slide2.xml'], re.S)
             if b'prst="roundRect"' in sp]
    assert len(cards) == 3 and all(sp.count(GUIDE) == 1 and b'<p:txBody' not in sp for sp in cards)
    shapes = b''.join(cards)
    if portrait:
        shapes = shapes.replace(b'cx="3383280" cy="2926080"', b'cx="2926080" cy="3383280"')
    if not stroke:
        shapes = re.sub(rb'<a:ln .*?</a:ln>', b'', shapes, flags=re.S)
    doc = n.deck(1, False)
    doc[q.P] = doc[q.P].replace(b'9144000', b'12192000').replace(b'screen4x3', b'screen16x9')
    doc[SLIDE] = re.sub(rb'<p:sp>.*?</p:spTree>', shapes+b'</p:spTree>', doc[SLIDE], flags=re.S)
    return doc


class RoundRect(unittest.TestCase):
    def test_three_cards(self):
        doc = round_rects()
        for mode in ([], ['--compatible']):
            result = n.read(doc, mode)
            self.assertEqual(result['status'], 'strict', str(result)[:150])
            page, = result['pages']
            self.assertEqual([i['rect'] for i in page['items']],
                             [[x,172.8,355.2,307.2] for x in (76.8,470.4,864.)])
            offsets = [m.start() for m in re.finditer(b'fmla="val 4688"', doc[SLIDE])]
            self.assertEqual(len(offsets), 3)
            for item, offset in zip(page['items'], offsets):
                self.assertEqual(item['preset']['kind'], 'roundRect')
                self.assertEqual(item['preset']['adjustment'], 4688)
                self.assertEqual(item['origin']['adjustment'], [page['part'], offset, True])
                self.assertEqual(item['preset']['stroke'], [4/3, 'EEECE1', False, False])
                self.assertEqual(item['shadow'], [0., 4., 8., '000000', .15])

    def test_pin_and_default(self):
        doc = round_rects(portrait=True, stroke=False)
        for value, expected in [(None, None), (-1, 0), (0, 0), (50000, 50000), (50001, 50000)]:
            with self.subTest(value=value):
                guide = b'' if value is None else GUIDE.replace(b'4688', str(value).encode())
                result = n.read({**doc, SLIDE:doc[SLIDE].replace(GUIDE, guide)}, [])
                self.assertEqual(result['status'], 'strict')
                first = result['pages'][0]['items'][0]
                self.assertEqual(first['rect'][2:], [307.2, 355.2])
                self.assertIsNone(first['preset']['stroke'])
                self.assertEqual(first['preset'].get('adjustment'), expected)
                self.assertEqual('adjustment' in first['origin'], value is not None)

    def test_unsupported_guides(self):
        doc = round_rects()
        for old, new in [
            (GUIDE, GUIDE*2), (b'prst="roundRect"', b'prst="ellipse"'),
            (b'name="adj"', b'name="adj2"'), (b'name="adj"', b'name="adj" x="1"'),
            (GUIDE, GUIDE[:-2]+b'><a:gd/></a:gd>'),
            *((b'val 4688', bad) for bad in [b'val', b'val 1 2', b'val adj', b'val 1.1',
                 b'val 2147483648', b'val -2147483649', b'*/ w 1 2']),
        ]:
            for mode in ([], ['--compatible']):
                with self.subTest(new=new, mode=mode):
                    result = n.read({**doc, SLIDE:doc[SLIDE].replace(old, new, 1)}, mode)
                    self.assertIn(result['status'], ('invalid', 'unsupported'))
                    self.assertFalse(result.get('pages'))


if __name__ == '__main__':
    unittest.main()
