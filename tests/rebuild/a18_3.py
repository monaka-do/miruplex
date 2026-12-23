"""A18-3 • Explicit slide backgrounds and underline runs in the rich deck reader."""
import sys
import unittest
from pathlib import Path

from a18_2 import BASE, TEXTS, origin, q

OFFICE = Path(__file__).resolve().parents[2] / 'target/rebuild-vertical/debug/examples/office'
MASTER = '<p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>'
PLAIN = q.edit(BASE, q.M, MASTER, '')
SOLID = '<p:bgPr><a:solidFill><a:srgbClr val="FFE8AF"/></a:solidFill></p:bgPr>'
GRAD = ('<p:bgPr><a:gradFill rotWithShape="1"><a:gsLst>'
        '<a:gs pos="0"><a:srgbClr val="F0DFAD"/></a:gs>'
        '<a:gs pos="100000"><a:srgbClr val="ABC3EF"/></a:gs>'
        '</a:gsLst><a:lin ang="0" scaled="0"/></a:gradFill><a:effectLst/></p:bgPr>')
REF = '<p:bgRef idx="1001"><a:srgbClr val="C2E9D4"/></p:bgRef>'
COLORS = {'plain': [], 'solid': ['FFE8AF'], 'linear': ['F0DFAD', 'ABC3EF'], 'ref': ['C2E9D4']}


def insert(part, content, doc=PLAIN):
    return q.edit(doc, part, '<p:spTree>', '<p:bg>' + content + '</p:bg><p:spTree>')


def runs(first, second, default=''):
    def run(text, u):
        fmt = f'<a:rPr u="{u}"/>' if u else ''
        return f'<a:r>{fmt}<a:t>{text}</a:t></a:r>'
    paragraph = f'<a:pPr><a:defRPr u="{default}"/></a:pPr>' if default else ''
    return q.edit(PLAIN, q.S, '<a:r><a:t>月次報告</a:t></a:r>',
                  paragraph + run('月次', first) + run('報告', second))


def decks():
    yield 'plain', PLAIN
    for key, content in zip(('solid', 'linear', 'ref'), (SOLID, GRAD, REF)):
        yield key, insert(q.S, content)
    yield 'first', runs('sng', 'none')
    yield 'last', runs('none', 'sng')


def rejects():
    for bad in ('', '<p:bgPr/>', SOLID + REF, SOLID + SOLID, REF.replace('1001', '1100'),
                GRAD.replace('100000', '100001'), GRAD.replace('ang="0"', 'ang="60000"'),
                GRAD.replace('pos="0"', 'pos="90000"'), SOLID.replace('FFE8AF', '000000')):
        yield insert(q.S, bad)
    yield runs('sng', 'bogus')
    yield runs('dbl', 'none')
    yield q.edit(runs('sng', 'none'), q.S, 'u="none"', 'u="none" b="1"')


class Appearance(unittest.TestCase):
    def pages(self, doc, axis):
        result = q.invoke(OFFICE, axis, q.package(doc))
        self.assertEqual(result['status'], 'strict')
        pages = result['pages']
        self.assertEqual(tuple([i['text'] for i in p['items']] for p in pages), TEXTS)
        for page in pages:
            self.assertEqual(page['size'], [960, 720])
        return pages

    def test_backgrounds(self):
        for axis in ('iso', 'office'):
            first, sibling = self.pages(PLAIN, axis)
            for name, doc in list(decks())[:4]:
                with self.subTest(axis=axis, name=name):
                    page, other = self.pages(doc, axis)
                    self.assertEqual(other, sibling)
                    self.assertEqual(page.get('background', []), COLORS[name])
                    for ref, item in zip(first['items'], page['items'], strict=True):
                        self.assertEqual(item['rect'], ref['rect'])
                        self.assertEqual(item['ink'], ref['ink'])
                        self.assertEqual(item['origin']['off'], ref['origin']['off'])
                        self.assertEqual(item['origin']['element'], origin(doc, q.S, '<p:sp>') if
                                         ref is first['items'][0] else
                                         [page['part'], doc[q.S].rindex(b'<p:sp>'), True])
                    if name != 'plain':
                        self.assertEqual(page['backgroundOrigin']['background'], origin(doc, q.S, '<p:bg>'))
                        for key, val in zip(('start', 'end'), COLORS[name]):
                            self.assertEqual(page['backgroundOrigin'][key], origin(doc, q.S, f'val="{val}"'))

    def test_inheritance(self):
        doc = insert(q.M, REF)
        for part, content, name in [(q.M, None, 'ref'), (q.L, GRAD, 'linear'), (q.S, SOLID, 'solid')]:
            if content:
                doc = insert(part, content, doc)
            page, sibling = self.pages(doc, 'iso')
            self.assertEqual(page['background'], COLORS[name])
            self.assertEqual(page['backgroundOrigin']['background'], origin(doc, part, '<p:bg>'))
            self.assertEqual(sibling['background'], COLORS['linear' if part == q.S else name])

    def test_white_provenance(self):
        for axis in ('iso', 'office'):
            for part, doc in ((q.M, BASE), (q.S, insert(q.S, SOLID.replace('FFE8AF', 'FFFFFF')))):
                first = self.pages(doc, axis)[0]
                self.assertEqual(first.get('background'), ['FFFFFF'])
                self.assertEqual(first['backgroundOrigin']['background'], origin(doc, part, '<p:bg>'))

    def test_reference_reset(self):
        inherited = insert(q.M, SOLID)
        for index in (0, 1000, 1, 1001):
            doc = insert(q.S, REF.replace('1001', str(index)), inherited)
            title, sibling = self.pages(doc, 'iso')
            self.assertEqual(sibling['background'], COLORS['solid'])
            self.assertEqual(title.get('background'), None if index in (0, 1000) else COLORS['ref'])

    def test_colorless_reset(self):
        for index in (0, 1000):
            doc = insert(q.S, f'<p:bgRef idx="{index}"/>', insert(q.M, SOLID))
            page, sibling = self.pages(doc, 'iso')
            self.assertNotIn('background', page)
            self.assertEqual(sibling['background'], COLORS['solid'])

    def test_three_stops(self):
        # A three-stop gradient cannot be admitted even without other shapes failing.
        mid = '<a:gs pos="50000"><a:srgbClr val="AA6666"/></a:gs>'
        doc = insert(q.S, GRAD.replace('<a:gs pos="100000">', mid + '<a:gs pos="100000">'))
        result = q.invoke(OFFICE, 'iso', q.package(doc))
        self.assertEqual(result['status'], 'unsupported')
        self.assertEqual(result['byte'], doc[q.S].index(b'<p:bgPr>'))
        self.assertFalse(result.get('pages'))

    def test_decoration(self):
        fixed = next(c for c in q.cases() if c.rule == 'underline')
        for axis in ('iso', 'office'):
            with self.subTest(axis=axis, case='fixed'):
                result = q.invoke(OFFICE, axis, q.package(fixed.parts))
                self.assertEqual(result['status'], 'strict')
                page = result['pages'][0]
                self.assertEqual(fixed.observe(page, page['items']), fixed.expected)
                self.assertEqual(page['items'][1]['origin']['underline'], origin(fixed.parts, q.S, 'u="sng"'))
            for a, b, default in [('sng', 'none', ''), ('none', 'sng', ''), ('', 'none', 'sng')]:
                with self.subTest(axis=axis, left=a, right=b):
                    doc = runs(a, b, default)
                    item = self.pages(doc, axis)[0]['items'][0]
                    self.assertEqual(item['underlines'], [2, a or default, 4, b])
                    for i, u in enumerate([a or default, b]):
                        self.assertEqual(item['origin'][f'underline{i}'], origin(doc, q.S, f'u="{u}"'))

    def test_reject(self):
        for i, doc in enumerate(rejects()):
            for axis in ('iso', 'office'):
                with self.subTest(index=i, axis=axis):
                    result = q.invoke(OFFICE, axis, q.package(doc))
                    self.assertIn(result['status'], ('invalid', 'unsupported'))
                    self.assertFalse(result.get('pages'))


if __name__ == '__main__':
    if len(sys.argv) > 1:
        OFFICE = Path(sys.argv.pop()).resolve()
    unittest.main()
