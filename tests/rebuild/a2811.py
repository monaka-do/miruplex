"""CT-353. DrawingML slide number fields are generated, never copied."""
import re
import unittest

import a18_1 as n
from a18_1 import q

FIELD = (b'<a:fld id="{12345678-1234-1234-1234-123456789ABC}" type="slidenum">'
         b'<a:rPr b="0" lang="en-US"/><a:t>STALE_CACHE</a:t></a:fld>')
SHAPE = (b'<p:sp><p:nvSpPr><p:cNvPr id="9" name="Number"/>'
         b'<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
         b'<p:nvPr><p:ph type="sldNum" sz="quarter" idx="4294967295"/></p:nvPr></p:nvSpPr>'
         b'<p:spPr><a:xfrm><a:off x="11155680" y="6400800"/>'
         b'<a:ext cx="548640" cy="274320"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/>'
         b'</a:prstGeom></p:spPr><p:txBody><a:bodyPr/><a:lstStyle><a:lvl1pPr>'
         b'<a:defRPr sz="1000"><a:solidFill><a:srgbClr val="123456"/></a:solidFill>'
         b'</a:defRPr></a:lvl1pPr></a:lstStyle><a:p><a:pPr algn="r"/>' + FIELD +
         b'<a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>')


def numbered(count=1, first=None):
    doc = n.deck(count, False)
    doc[q.P] = doc[q.P].replace(b'9144000', b'12192000').replace(b'screen4x3', b'screen16x9')
    if first is not None:
        doc = q.edit(doc, q.P, '<p:presentation ', f'<p:presentation firstSlideNum="{first}" ')
    for i in range(1, count + 1):
        doc[n.slide(i)] = re.sub(b'<p:sp>.*?</p:spTree>', SHAPE+b'</p:spTree>',
                                 doc[n.slide(i)], flags=re.S)
    return doc


def with_parents():
    # MS-OI §2.1.1127(a) excludes this idx on a parent. Never use it to inherit.
    doc = numbered()
    for path in ('ppt/slideMasters/slideMaster1.xml', 'ppt/slideLayouts/slideLayout1.xml'):
        parent = SHAPE.replace(b'STALE_CACHE', b'PRIVATE_PARENT').replace(
            b'123456"', b'654321"').replace(b'11155680', b'10000000')
        doc[path], count = re.subn(rb'<p:sp>(?:(?!</p:sp>).)*?type="sldNum".*?</p:sp>',
                                   parent, doc[path], flags=re.S)
        assert count == 1
    return doc


class SlideNumber(unittest.TestCase):
    def pages(self, doc):
        result = n.read(doc, [])
        self.assertEqual(result['status'], 'strict', str(result)[:160])
        self.assertNotIn('STALE_CACHE', str(result))
        self.assertNotIn('PRIVATE_PARENT', str(result))
        self.assertEqual(result, n.read(doc, ['--compatible']))
        return result['pages']

    def test_default(self):
        doc = numbered()
        page, = self.pages(doc)
        item, = page['items']
        self.assertEqual(item['text'], '1')
        self.assertEqual(item['rect'], [1171.2, 672, 57.6, 28.8])
        self.assertEqual(item['insets'], [9.6, 4.8, 9.6, 4.8])
        self.assertEqual((item['align'], item['anchor'], item['ink']), (2, 0, '123456'))
        self.assertAlmostEqual(item['px'], 1000 / 75)
        self.assertFalse(item['bold'] or item['italic'])
        origin = item['origin']
        self.assertNotIn('firstSlideNum', origin)
        for key, token in [('slideIdx', b'idx='), ('field', b'type="slidenum"'),
                           ('off', b'<a:off'), ('ext', b'<a:ext '), ('size', b'sz="1000"'),
                           ('align', b'algn='), ('bold', b'b="0"')]:
            self.assertEqual(origin[key], [page['part'], doc[n.slide(1)].index(token), True])

    def test_parent_and_cache(self):
        doc = with_parents()
        page, = self.pages(doc)
        item, = page['items']
        self.assertEqual((item['text'], item['ink'], item['rect'][0]), ('1', '123456', 1171.2))
        self.assertTrue({'layoutIdx', 'masterIdx'}.isdisjoint(item['origin']))
        doc = q.edit(doc, n.slide(1), 'STALE_CACHE', '897')
        self.assertEqual(self.pages(doc), [page])

    def test_order(self):
        doc = numbered(2, 0)
        original = self.pages(doc)
        self.assertEqual([(p['part'],p['items'][0]['text']) for p in original],
                         [(list(doc).index(n.slide(i))+1,str(i-1)) for i in (1,2)])
        first, second = re.findall(rb'<p:sldId [^>]+/>', doc[q.P])
        doc[q.P] = doc[q.P].replace(first + second, second + first)
        pages = self.pages(doc)
        for i, ref in enumerate((second, first)):
            self.assertEqual(pages[i]['part'], list(doc).index(n.slide(2-i)) + 1)
            item, = pages[i]['items']
            self.assertEqual(item['text'], str(i))
            for key, token in [('firstSlideNum', b'firstSlideNum='), ('slideOrder', ref)]:
                self.assertEqual(item['origin'][key],
                                 [list(doc).index(q.P) + 1, doc[q.P].index(token), True])

    def test_mutations(self):
        # Inject incorrect results after decoding. Exercise the same assertions
        # as the native controls, independently of the XML parser.
        from unittest.mock import patch
        read = n.read
        for check, page, wrong in ((self.test_hidden, 1, '0'),
                                   (self.test_default, 0, '0'),
                                   (self.test_parent_and_cache, 0, 'PRIVATE_PARENT')):
            def corrupt(doc, mode):
                result = read(doc, mode)
                result['pages'][page]['items'][0]['text'] = wrong
                return result
            with self.subTest(control=check.__name__), patch.object(n, 'read', corrupt):
                with self.assertRaises(AssertionError):
                    check()

    def test_hidden(self):
        zero = q.edit(numbered(2, 0), n.slide(1), '<p:sld ', '<p:sld show="0" ')
        first, second = self.pages(zero)
        self.assertEqual(first['items'], [])
        self.assertEqual([x['text'] for x in second['items']], ['1'])
        doc = numbered(2, 9999)
        for before, after, hidden in [('<p:sld ', '<p:sld show="0" ', True),
                                      ('name="Number"', 'name="Number" hidden="1"', False)]:
            first, second = self.pages(q.edit(doc, n.slide(1), before, after))
            self.assertEqual(first['hidden'], hidden)
            self.assertEqual(first['items'], [])
            item, = second['items']
            self.assertEqual(item['text'], '10000')

    def test_parents_only(self):
        doc = with_parents()
        doc[n.slide(1)] = doc[n.slide(1)].replace(SHAPE, b'')
        page, = self.pages(doc)
        self.assertEqual(page['items'], [])
        layout = 'ppt/slideLayouts/slideLayout1.xml'
        for suffix in ('', '-compatible'):
            result = q.run_cli(n.OFFICE, q.package(doc), '--pptx-diagnostics' + suffix)
            self.assertEqual(result['office_diagnostics']['layout-idx']['violations'], [
                {'kind': 'reserved', 'origin': [list(doc).index(layout)+1,
                    doc[layout].index(b'idx="4294967295"'), True]}])

    def test_guid(self):
        doc = q.edit(numbered(), n.slide(1), '{12345678-1234-1234-1234-123456789ABC}', 'bad')
        for mode in ([], ['--compatible']):
            result = n.read(doc, mode)
            self.assertEqual((result['stage'],result['status']), ('Structure','invalid'))
            self.assertNotIn('pages', result)

    def test_reject(self):
        for before, after in [(SHAPE, SHAPE + SHAPE.replace(b'id="9"', b'id="10"')),
                              (FIELD, FIELD * 2), (FIELD, FIELD + b'<a:r><a:t>x</a:t></a:r>'),
                              (b'slidenum', b'unknown'), (b'slidenum', b'datetimeFigureOut'),
                              (b'4294967295', b'12'), (b'sz="1000"', b''),
                              (b'<a:off x="11155680" y="6400800"/>', b'')]:
            doc = with_parents()
            doc[n.slide(1)] = doc[n.slide(1)].replace(before, after)
            for mode in ([], ['--compatible']):
                with self.subTest(before=before[:25], after=after[:25], mode=mode):
                    result = n.read(doc, mode)
                    self.assertEqual(result['stage'], 'Structure')
                    self.assertEqual(result['status'], 'unsupported')
                    self.assertNotIn('pages', result)
                    self.assertNotIn('PRIVATE_PARENT', str(result))
                    self.assertNotIn('STALE_CACHE', str(result))


if __name__ == '__main__':
    unittest.main()
