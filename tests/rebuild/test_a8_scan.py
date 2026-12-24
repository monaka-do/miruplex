"""A8 isolated part controls. Only the host driver reads the pinned packages."""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rebuild'))
from a8_scan import scan
from audit_stops import observe, pack

R = 'http://schemas.openxmlformats.org/package/2006/relationships'
T = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
X = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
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

    def assert_strict(self, parts):
        row = observe(pack(parts))
        self.assertEqual((row['stage'], row['reason']), ('Read', 'strict'))

    def test_hidden_notes_are_not_generic_vml(self):
        import a17_1 as fixture
        files = {k: v.encode() for k, v in fixture.fixture(2).items()}
        self.assert_strict(files)
        result = rules(files)
        self.assertFalse({code for code, _ in result} & {'U02', 'U04', 'U05', 'U10'})
        self.assertIn((None, 'hidden-note-unverified'), result)
        self.assertNotIn(fixture.AUTHOR, json.dumps(scan(files)))
        self.assertNotIn(fixture.BODY, json.dumps(scan(files)))
        for before, after in [(b'hidden', b'visible'), (b'Note', b'Button'),
                              (b'</x:Column>', b'</x:Column><x:Visible/>'),
                              (b'v:shape', b'x:shape')]:
            changed = files[fixture.VML].replace(before, after)
            self.assertIn(('U02', 'vml-part'), rules({**files, fixture.VML: changed}))
        self.assertIn(('U04', 'note-pair'), rules({**files, fixture.RELS:
            files[fixture.RELS].replace(b'/comments"', b'/unknown"')}))
        self.assertEqual(rules({fixture.VML: b'<!DOCTYPE xml><xml/>'}), {('S06', 'xml-dtd')})
        self.assertEqual(rules({fixture.VML: b'<xml>'}), {('K03', 'xml-syntax')})

    def test_chart_only_drawing_and_unknown_links(self):
        import a17_2 as fixture
        for example in fixture.CASES:
            files = {k: v.encode() for k, v in fixture.parts(example).items()}
            self.assert_strict(files)
            result = rules(files)
            self.assertFalse({code for code, _ in result} & {'U05', 'U17', 'U22'})
            self.assertIn((None, 'chart-unverified'), result)
        links = files[fixture.LINKS]
        self.assertIn(('U05', 'drawing-without-picture'), rules({**files, fixture.LINKS:
            links.replace(b'/chart"', b'/unknown"')}))
        self.assertIn(('S04', 'external-target'), rules({**files, fixture.LINKS:
            links.replace(b'Target=', b'TargetMode="External" Target=')}))
        self.assertIn(('S03', 'missing-target'), rules({k: v for k, v in files.items() if k != fixture.PART}))
        malformed = rules({**files, fixture.LINKS: links[:-1]})
        self.assertIn(('K03', 'xml-syntax'), malformed)
        self.assertNotIn(('U05', 'drawing-without-picture'), malformed)
        self.assertIn(('U22', 'chart-kind'), rules({**files, fixture.PART:
            files[fixture.PART].replace(b'lineChart', b'radarChart')}))

    def test_master_id_and_private_notes(self):
        import a18_1 as fixture
        files = fixture.deck(2, True)
        self.assert_strict(files)
        result = rules(files)
        self.assertFalse({code for code, _ in result} & {'U05', 'U20'})
        self.assertIn((None, 'notes-master-unverified'), result)
        self.assertNotIn(fixture.TOKEN, json.dumps(scan(files)))
        path = fixture.q.P
        self.assertIn(('U20', 'notes-master-list'), rules({**files, path:
            files[path].replace(b'r:id="rNote"', b'r:id="other"')}))
        master = fixture.MASTER
        styled = {**files, master: files[master].replace(
            b'</p:notesMaster>', b'<p:notesStyle/></p:notesMaster>')}
        self.assert_strict(styled)
        self.assertIn((None, 'notes-style'), rules(styled))
        self.assertIn(('U21', 'notes-style'), rules({**files, master: files[master].replace(
            b'</p:notesMaster>', b'<p:notesStyle><a:unknown/></p:notesStyle></p:notesMaster>')}))
        rels = fixture.rels(path)
        self.assertIn(('U05', 'unsupported-edge'), rules({**files, rels:
            files[rels].replace(b'/notesMaster"', b'/notesSlide"')}))

    def test_a21_outside_static_subset(self):
        for root, node, label in [
                ('sldMaster', '<p:hf hdr="1" ftr="0" dt="0" sldNum="0"/>', 'master-header-footer'),
                ('sldMaster', '<a:lvl1pPr><a:buFont typeface="x" charset="128"/></a:lvl1pPr>', 'bullet-font-attributes'),
                ('sld', '<p:nvSpPr><p:cNvSpPr txBox="true" unknown="1"/></p:nvSpPr>', 'shape-properties'),
                ('sld', '<p:bg><p:bgPr><a:blipFill/></p:bgPr></p:bg>', 'slide-background')]:
            data = f'<p:{root} xmlns:p="{P}" xmlns:a="{A}">{node}</p:{root}>'
            self.assertIn(('U21', label), rules({'ppt/slides/slide1.xml': data.encode()}))
        theme = (f'<a:theme xmlns:a="{A}"><a:fmtScheme><a:schemeClr><a:lumMod val="x"/></a:schemeClr></a:fmtScheme>'
                 '<x:themeFamily xmlns:x="http://schemas.microsoft.com/office/thememl/2012/main"/>'
                 '</a:theme>')
        for prefix in ('ppt', 'xl'):
            result = rules({prefix+'/theme/theme1.xml': theme.encode()})
            self.assertIn(('U11', 'theme-luminance'), result)
            self.assertIn(('U07', 'extension-namespace'), result)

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
