"""A8 isolated part controls. Only the host driver reads the pinned packages."""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rebuild'))
from a8_scan import scan

R = 'http://schemas.openxmlformats.org/package/2006/relationships'
T = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
X = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'


def rules(parts):
    return {(row['a0'], row['rule']) for row in scan(parts)}


class ScanTests(unittest.TestCase):
    def test_independent_parts_no_disclosure(self):
        parts = {
            'word/_rels/endnotes.xml.rels': f'<Relationships xmlns="{R}"/>'.encode(),
            'secret/path.rels': (f'<Relationships xmlns="{R}">'
                f'<Relationship Id="secret" Type="{T}hyperlink" Target="https://secret/" TargetMode="External"/>'
                '<Relationship Id="aa" Type="urn:secret" Target="secret" TargetMode="External"/>'
                '</Relationships>').encode(),
            'word/document.xml': f'<document xmlns="{W}"><body><sectPr/><sectPr/></body></document>'.encode(),
        }
        self.assertIn(('U03', 'empty-relationships'), rules(parts))
        self.assertIn(('S04', 'external-target'), rules(parts))
        self.assertIn(('U14', 'multiple-sections'), rules(parts))
        self.assertNotIn('secret', json.dumps(scan(parts)))
        self.assertEqual(scan(parts), scan(parts))

    def test_xml_boundaries(self):
        for path, n in [('xl/worksheets/sheet1.xml', 4096), ('_rels/.rels', 128)]:
            def example(count):
                return {path: b'<a>' + b'<b/>' * (count - 1) + b'</a>'}
            self.assertNotIn(('S06', 'xml-elements'), rules(example(n)))
            self.assertIn(('S06', 'xml-elements'), rules(example(n + 1)))
        for raw, rule in [
                (b'<!DOCTYPE secret SYSTEM "https://secret/"><a/>', 'xml-dtd'),
                (b'<a>' * 65 + b'</a>' * 65, 'xml-depth'),
                (b'<a>' + b's' * 524289 + b'</a>', 'xml-values'),
                (b'<a' + b''.join(f' xmlns:f{i}="urn:a"'.encode() for i in range(65)) + b'/>', 'xml-attributes')]:
            self.assertEqual(rules({'xl/styles.xml': raw}), {('S06', rule)})

    def test_scope_and_namespace(self):
        xml = f'<workbook xmlns="{X}"><definedNames><definedName name="secret"/></definedNames></workbook>'
        self.assertIn(('U16', 'defined-name'), rules({'xl/workbook.xml': xml.encode()}))
        self.assertNotIn(('U16', 'defined-name'), rules({'xl/workbook.xml': xml.replace(X, 'urn:secret').encode()}))
        ref = xml.replace('secret', '_xlnm.Print_Titles')
        self.assertNotIn(('U16', 'defined-name'), rules({'xl/workbook.xml': ref.encode()}))

    def test_drawing_closure(self):
        parts = {
            'xl/worksheets/_rels/sheet1.xml.rels': (f'<Relationships xmlns="{R}">'
                f'<Relationship Id="a" Type="{T}drawing" Target="../drawings/drawing1.xml"/>'
                '</Relationships>').encode(),
            'xl/drawings/drawing1.xml': b'<drawing/>',
        }
        self.assertIn(('U05', 'drawing-without-picture'), rules(parts))
        parts['xl/drawings/_rels/drawing1.xml.rels'] = (f'<Relationships xmlns="{R}">'
            f'<Relationship Id="a" Type="{T}image" Target="../media/a.png"/>'
            '</Relationships>').encode()
        self.assertNotIn(('U05', 'drawing-without-picture'), rules(parts))
        self.assertIn(('S03', 'missing-target'), rules(parts))

    def test_word_inheritance(self):
        xml = (f'<w:styles xmlns:w="{W}"><w:style w:type="character" w:styleId="a">'
               '<w:basedOn w:val="a"/></w:style></w:styles>')
        self.assertEqual(rules({'word/styles.xml': xml.encode()}), {('S08', 'based-on-cycle')})
        missing = xml.replace('val="a"', 'val="b"')
        self.assertEqual(rules({'word/styles.xml': missing.encode()}), {('U15', 'based-on-source')})

    def test_partial_part_not_reported(self):
        xml = f'<presentation xmlns="{P}"><notesMasterIdLst/></presentation>'
        self.assertIn(('U20', 'notes-master-list'), rules({'ppt/presentation.xml': xml.encode()}))
        self.assertEqual(rules({'ppt/presentation.xml': xml[:-1].encode()}), {('K03', 'xml-syntax')})


if __name__ == '__main__':
    unittest.main()
