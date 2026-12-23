"""A18-2. Transitional title deck. Check both the value and the originating byte."""
from hashlib import sha256
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
import measure_pptx as q

OFFICE = ROOT / 'target/rebuild-vertical/debug/examples/office'
T = 'ppt/theme/theme1.xml'
OTHER = 'ppt/slides/slide2.xml'
BASE = q.base()[1]
MAP = re.search(rb'<p:clrMap (.*?)/>', BASE[q.M])[1].decode()
MASTER = '<a:masterClrMapping/>'
EXPLICIT = '<p:clrMapOvr>' + MASTER + '</p:clrMapOvr>'
RGB = {'accent1': '17496F', 'accent2': 'B93243'}
TEXTS = (['月次報告', '営業チーム'], ['今後の計画', '第 2 四半期'])


def theme():
    doc = BASE
    for key, old in zip(RGB, ('4F81BD', 'C0504D')):
        doc = q.edit(doc, T, f'<a:{key}><a:srgbClr val="{old}"',
                     f'<a:{key}><a:srgbClr val="{RGB[key]}"')
    return doc


def override(key):
    return '<a:overrideClrMapping ' + MAP.replace('tx1="dk1"', f'tx1="{key}"') + '/>'


def colors(owner):
    doc = q.edit(theme(), q.M, 'tx1="dk1"', 'tx1="accent1"')
    if owner != q.M:
        doc = q.edit(doc, q.L, MASTER, override('accent2'))
    if owner == q.S:
        return q.edit(doc, q.S, MASTER, override('accent1'))
    return q.edit(doc, q.S, EXPLICIT, '')


def inset(owner):
    doc = q.edit(BASE, q.M, 'lIns="91440"', 'lIns="285750"')
    if owner != q.M:
        doc = q.edit(doc, q.L, '<a:bodyPr/>', '<a:bodyPr lIns="190500"/>')
    if owner == q.S:
        doc = q.edit(doc, q.S, '<a:bodyPr/>', '<a:bodyPr lIns="95250"/>')
    return doc


def origin(doc, path, token):
    return [list(doc).index(path) + 1, doc[path].index(token.encode()), True]


def idx(value):
    return q.edit(BASE, q.L, 'idx="10"', f'idx="{value}"')


def decks():
    for kind, build in [('map', colors), ('inset', inset)]:
        for name, owner in [('master', q.M), ('layout', q.L), ('slide', q.S)]:
            yield kind + '-' + name, build(owner)


class Inheritance(unittest.TestCase):
    def read(self, doc, axis):
        result = q.invoke(OFFICE, axis, q.package(doc))
        self.assertEqual(result['status'], 'strict')
        self.assertTrue(result['retained'])
        pages = result['pages']
        self.assertEqual(tuple([i['text'] for i in p['items']] for p in pages), TEXTS)
        return [p['items'][0] for p in pages]

    def test_colors(self):
        # Sibling explicitly selects the master, even if the shared layout overrides.
        for axis in ('iso', 'office'):
            for owner, key in [(q.M, 'accent1'), (q.L, 'accent2'), (q.S, 'accent1')]:
                with self.subTest(axis=axis, owner=owner):
                    doc = colors(owner)
                    title, sibling = self.read(doc, axis)
                    for item, part, slot in [(title, owner, key), (sibling, q.M, 'accent1')]:
                        self.assertEqual(item['ink'], RGB[slot])
                        self.assertEqual(item['origin']['inkMap'], origin(doc, part, f'tx1="{slot}"'))
                        self.assertEqual(item['origin']['inkTheme'], origin(doc, T, f'val="{RGB[slot]}"'))

    def test_insets(self):
        for axis in ('iso', 'office'):
            for owner, px in [(q.S, 10), (q.L, 20), (q.M, 30)]:
                with self.subTest(axis=axis, owner=owner):
                    doc = inset(owner)
                    title, sibling = self.read(doc, axis)
                    for item, part, size in [(title, owner, px), (sibling, q.L if px != 30 else q.M,
                                                                 20 if px != 30 else 30)]:
                        self.assertAlmostEqual(item['insets'][0], size, delta=.01)
                        self.assertEqual(item['origin']['lIns'], origin(doc, part, f'lIns="{size * 9525}"'))

    def test_mapped_master_background(self):
        # A18-3 §§19.3.1.1–3, 20.1.6.8. A valid override can recolor bg1.
        mapped = override('accent1').replace('bg1="lt1"', 'bg1="accent2"')
        doc = q.edit(BASE, q.S, MASTER, mapped)
        for axis in ('iso', 'office'):
            self.read(doc, axis)
            first, sibling = q.invoke(OFFICE, axis, q.package(doc))['pages']
            self.assertEqual(first['background'], ['C0504D'])
            self.assertEqual(sibling['background'], ['FFFFFF'])
            self.assertEqual(first['backgroundOrigin']['startMap'], origin(doc, q.S, 'bg1="accent2"'))
            # The previous nonwhite case also maps text to the same color.
            # Reject invisible text at layout once the background resolves.
            hidden = override('accent2').replace('bg1="lt1"', 'bg1="accent2"')
            result = q.invoke(OFFICE, axis, q.package(q.edit(BASE, q.S, MASTER, hidden)))
            self.assertEqual((result['stage'], result['status']), ('Layout', 'unsupported'))
            self.assertFalse(result.get('pages'))

    def test_map_invalid(self):
        for bad in ('', MASTER + override('accent1'), override('badSlot'),
                    override('accent2').replace('tx1="accent2"', '')):
            with self.subTest(bad=bad):
                result = q.invoke(OFFICE, 'office', q.package(q.edit(BASE, q.S, MASTER, bad)))
                self.assertEqual(result.get('stage'), 'Structure')
                self.assertFalse(result.get('pages'))

    def test_layout_diagnostics(self):
        # §2.1.1127(a) is a document requirement; preserve admission, even for 0xffffffff.
        slide = q.edit(BASE, q.S, 'idx="1"', 'idx="4294967295"')
        for axis in ('iso', 'office'):
            flag = '--pptx-diagnostics' + ('-compatible' if axis == 'office' else '')
            for doc, status, code, token in (
                (idx(4294967294), 'strict', None, ''),
                (idx(4294967295), 'strict', 'reserved', 'idx="4294967295"'),
                (idx(11), 'unsupported', 'duplicate', 'idx="11"'),
                (slide, 'unsupported', None, ''),
            ):
                with self.subTest(axis=axis, code=code, status=status):
                    data = q.package(doc)
                    regular = q.invoke(OFFICE, axis, data)
                    self.assertEqual(regular['status'], status)
                    result = q.run_cli(OFFICE, data, flag)
                    got = result.pop('office_diagnostics')
                    self.assertEqual(result, regular)
                    expected = []
                    if code:
                        at = origin(doc, q.L, token)
                        if code == 'duplicate':
                            at[1] = doc[q.L].rindex(token.encode())
                        expected.append({'kind': code, 'origin': at})
                    self.assertEqual(got, {'layout-idx': {'violations': expected, 'clause': '2.1.1127.a'}})


if __name__ == '__main__':
    if len(sys.argv) > 1:
        OFFICE = Path(sys.argv.pop(1)).resolve(strict=True)
    for name, doc in list(decks()) + [('idx-' + str(i), idx(i)) for i in (4294967294, 4294967295, 11)]:
        print(name, sha256(q.package(doc)).hexdigest())
    suite = unittest.main(exit=False)
    if not suite.result.wasSuccessful():
        sys.exit(1)
    print("A18-2 per mode: mapping 3/3, inset 3/3, Office layout-idx diagnostics 3/3, "
          "slide false positives 0/1. Layout admissions: strict, strict, unsupported.")
