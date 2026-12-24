"""A22. Hidden Excel notes: the two private parts never enter the projection."""
import unittest
from xml.etree import ElementTree

from a17_1 import AUTHOR, BINARY, BODY, COMMENTS, RELS, VML, fixture, invoke, pack
from audit_stops import inputs, pinned, unpack

BOOK = '31dd0f6cb4c952828d82b64c52dcadb0a9a111ab2a0b3fb9b37d0f6021b82fa0'
MODES = (((), '--summary'), (('--compatible',), '--summary-compatible'))
FONT = 'A22PrivateFont'


def edit(files, part, before, after):
    if before not in files[part]:
        raise ValueError('missing control target')
    return {**files, part: files[part].replace(before, after, 1)}


def private_parts():
    # Use the original comment and VML verbatim, including their cell reference.
    parts = unpack(pinned(inputs())[BOOK])
    return {**fixture(1), **{k: parts[k].decode() for k in (COMMENTS, VML)}}


class HiddenNote(unittest.TestCase):
    def inspect(self, files, *, accept):
        data = pack(files)
        secrets = [AUTHOR, BODY, FONT, 'Tahoma', '_x0000_s1025']
        secrets.extend(node.text for node in ElementTree.fromstring(files[COMMENTS]).iter()
                       if node.text and node.tag.endswith(('}t', '}author')))
        for flags, summary in MODES:
            result = invoke(BINARY, data, *flags)
            diagnostic = invoke(BINARY, data, summary)
            self.assertFalse(any(secret in str([result, diagnostic]) for secret in secrets))
            if accept:
                self.assertEqual(result['status'], 'strict', (result.get('stage'), result.get('part')))
                self.assertEqual(diagnostic, {'load': 'strict'})
                self.assertTrue(result['retained'])
                control = invoke(BINARY, pack(fixture(1, notes=False)), *flags)
                self.assertTrue(result['pages'] == control['pages'])
            else:
                for report in (result, diagnostic):
                    self.assertNotIn('load', report)
                    self.assertNotIn('pages', report)

    def test_single_run(self):
        doc = edit(fixture(1), COMMENTS, '<text><t>', '<text><r><t>')
        self.inspect(edit(doc, COMMENTS, '</t></text>', '</t></r></text>'), accept=True)

    def test_drawing(self):
        doc = edit(fixture(1), COMMENTS, 'ref="A1"', 'ref="J4"')
        self.inspect({**doc, VML:private_parts()[VML]}, accept=True)

    def test_original_parts(self):
        self.inspect(private_parts(), accept=True)

    def test_multi_run(self):
        doc = edit(private_parts(), COMMENTS, 'Tahoma', FONT)
        doc = edit(doc, COMMENTS, '<author></author>', f'<author>{AUTHOR}</author>')
        doc = edit(doc, COMMENTS, '</r></text>', f'</r><r><t>{BODY}</t></r></text>')
        self.inspect(doc, accept=True)

    def test_namespaces(self):
        doc = private_parts()
        doc[VML] = doc[VML].replace('xmlns:o=', 'xmlns:office=').replace('o:', 'office:')
        self.inspect(doc, accept=True)

    def test_rejections(self):
        doc = private_parts()
        shape = doc[VML][doc[VML].index('<v:shape '):doc[VML].index('</xml>')]
        note = doc[COMMENTS][doc[COMMENTS].index('<comment '):doc[COMMENTS].index('</commentList>')]
        for name, part, before, after in [
            ('size', COMMENTS, 'sz val="8"', 'sz val="NaN"'),
            ('indexed', COMMENTS, 'indexed="81"', 'indexed="-1"'),
            ('family', COMMENTS, 'family val="2"', 'family val="oops"'),
            ('duplicate-property', COMMENTS, '</rPr>', '<sz val="8"/></rPr>'),
            ('unknown', COMMENTS, '</rPr>', '<script/></rPr>'),
            ('mixed', COMMENTS, '<text>', '<text><t>mixed</t>'),
            ('missing-body', COMMENTS, '</r>', '</r><r/>'),
            ('author', COMMENTS, 'authorId="0"', 'authorId="1"'),
            ('duplicate-note', COMMENTS, note, note*2),
            ('shape-type', VML, '#_x0000_t202', '#_x0000_t203'),
            ('duplicate-id', VML, shape, shape*2),
            ('duplicate-cell', VML, shape, shape+shape.replace('s1025','s1026')),
            ('missing-cell', VML, shape, ''),
            ('coordinate', VML, '<x:Row>3', '<x:Row>4'),
            ('visible', VML, 'visibility:hidden', 'visibility:visible'),
            ('ambiguous', VML, 'visibility:hidden', 'visibility:hidden;visibility:visible'),
            ('duplicate', VML, 'visibility:hidden', 'visibility:hidden;visibility:hidden'),
            ('visible-element', VML, '<x:Row>', '<x:Visible/><x:Row>'),
            ('external', RELS, 'Target="../comments1.xml"', 'TargetMode="External" Target="https://example.invalid/"'),
            ('script', VML, '<div ', '<div onclick="run()" '),
            ('html', VML, '</div>', '<script/></div>'),
            ('url', VML, 'width:144pt', 'width:url(https://example.invalid)'),
            ('type-url', VML, '#_x0000_t202', 'https://example.invalid/'),
            ('anchor-size', VML, '10, 15, 2, 10', '10, 15, 2'),
            ('anchor-offset', VML, '10, 15, 2, 10', '10, 1024, 2, 10'),
            ('namespace', VML, 'o:spt', 'v:spt'),
            ('foreign-attribute', VML, 'o:insetmode', 'insetmode'),
            ('client-type', VML, 'ObjectType="Note"', 'ObjectType="Button"'),
            ('text', VML, '</div>', 'forbidden</div>'),
        ]:
            with self.subTest(name=name):
                self.inspect(edit(doc, part, before, after), accept=False)


if __name__ == '__main__':
    unittest.main()
