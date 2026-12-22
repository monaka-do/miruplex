"""A9. Strict native Word reads, without modifying the reference documents."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rebuild'))
import audit_stops as audit
from verify import components, fixtures

CT = '[Content_Types].xml'
DOC = 'word/document.xml'
ROOT = '_rels/.rels'
RELS = 'word/_rels/document.xml.rels'
EMPTY = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>'
OFFICE = 'http://schemas.openxmlformats.org/officeDocument/2006/'
W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
CUSTOM = '<Properties xmlns="' + OFFICE + 'custom-properties"/>'


def minimal():
    key = 'Transitional/w/implicit'
    p = components(key, fixtures()[key]['parts'])
    p[DOC] = f'<w:document xmlns:w="{W}"><w:body><w:p><w:r><w:t>A</w:t></w:r></w:p></w:body></w:document>'
    return p


def add(p, kind, xml, owner=None, suffix=''):
    custom = kind == 'custom-properties'
    owner = owner or (ROOT if custom else RELS)
    name = kind + suffix + '.xml'
    path = ('docProps/' if custom else 'word/') + name
    mime = kind if custom else 'wordprocessingml.' + kind
    target = path if owner == ROOT else name
    rel = f'<Relationship Id="r{len(p)}" Type="{OFFICE}relationships/{kind}" Target="{target}"/>'
    rows = p.get(owner, EMPTY.replace('/>', '></Relationships>'))
    p[owner] = rows.replace('</Relationships>', rel + '</Relationships>')
    p[CT] = p[CT].replace('</Types>', f'<Override PartName="/{path}" ContentType="application/vnd.openxmlformats-officedocument.{mime}+xml"/></Types>')
    p[path] = xml


def separators(kind):
    return (f'<w:{kind}s xmlns:w="{W}">' + ''.join(
        f'<w:{kind} w:id="{i}" w:type="{role}"><w:p><w:r><w:{role}/></w:r></w:p></w:{kind}>'
        for i, role in [(-1, 'separator'), (0, 'continuationSeparator')]) + f'</w:{kind}s>')


def read(p):
    return audit.observe(audit.pack(p))['reason']


class WordTests(unittest.TestCase):
    root = Path(__file__).resolve().parents[2]
    cargo = ['--locked', '--manifest-path', 'src/rebuild/Cargo.toml',
             '--target-dir', 'target/rebuild-vertical']

    @classmethod
    def setUpClass(cls):
        subprocess.run(['cargo', 'build', *cls.cargo, '--example', 'office'],
                       cwd=cls.root, check=True)

    def test_style_and_theme_boundaries(self):
        result = subprocess.run(['cargo', 'test', *self.cargo, '--lib', '--',
                                 'a9_', 'theme::tests::word_'], cwd=self.root,
                                text=True, stdout=subprocess.PIPE, check=True)
        for case in ('a9_orphan_is_root_and_preserves_local_properties',
                     'a9_page_defaults', 'a9_settings_false_and_background',
                     'a9_numbering_no_restart', 'a9_unused_font_declarations',
                     'optional_properties_keep_order_and_cardinality',
                     'word_scheme_transforms_repeat_in_source_order',
                     'word_only_line_join_and_shadow_alignment'):
            self.assertIn('::' + case + ' ... ok', result.stdout)


    def test_empty_relationships(self):
        # ISO/IEC 29500-2:2021 §6.5.3.3 permits zero children.
        p = minimal()
        self.assertEqual(read(p), 'strict')
        self.assertEqual(read(dict(p, **{RELS: EMPTY})), 'strict')
        for path, xml in [(ROOT, EMPTY), ('word/_rels/absent.xml.rels', EMPTY),
                          (RELS, EMPTY.replace('/>', ' bad="1"/>')),
                          (RELS, EMPTY.replace('2006', '2005'))]:
            self.assertNotEqual(read(dict(p, **{path: xml})), 'strict')

    def test_numbered_content_never_becomes_plain_text(self):
        # §17.9. A validated definition is not a layout implementation.
        p = minimal()
        add(p, 'numbering', f'<w:numbering xmlns:w="{W}" '
            'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
            'xmlns:w15="http://schemas.microsoft.com/office/word/2012/wordml" mc:Ignorable="w15">'
            '<w:abstractNum w:abstractNumId="1" w15:restartNumberingAfterBreak="0">'
            '<w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/></w:lvl></w:abstractNum>'
            '<w:num w:numId="1"><w:abstractNumId w:val="1"/></w:num></w:numbering>')
        self.assertEqual(read(p), 'strict')
        p[DOC] = p[DOC].replace('<w:p>', '<w:p><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr></w:pPr>')
        self.assertEqual(read(p), 'Structure.unsupported')

    def test_first_and_next_stop(self):
        # Only the original counts. Change one empty element in a separate
        # synthetic copy, with all other parts still present.
        samples = audit.pinned(audit.inputs())
        # A10 §§17.3.1.12, 17.4.38, 17.4.65–66: both previous stops are
        # valid in this original. Keep separate negative controls for both.
        word, = (v for h, v in samples.items() if h.startswith('b0b9c633'))
        self.assertEqual(audit.observe(word)['reason'], 'strict')
        for pattern, invalid in [(b'w:left="4800"', b'w:left="bad"'),
                                 (b'<w:tblBorders>', b'<w:tblBorders bad="1">')]:
            parts = audit.unpack(word)
            self.assertIn(pattern, parts[DOC])
            parts[DOC] = parts[DOC].replace(pattern, invalid, 1)
            self.assertNotEqual(read(parts), 'strict')
        for key, first, second in [
                ('189e01f6', b'background', b'type'),
                ('ce752afd', b'updateFields', b'titlePg')]:
            data, = (v for h, v in samples.items() if h.startswith(key))
            parts = audit.unpack(data)
            for tag in (first, second):
                error = json.loads(audit.native([audit.OFFICE], data))
                self.assertEqual(error['stage'], 'Structure')
                path = list(parts)[error['part'] - 1]
                self.assertEqual(path, 'word/settings.xml' if tag == b'updateFields' else DOC)
                offset = error['byte']
                self.assertTrue(parts[path].startswith(b'<w:' + tag, offset))
                if tag == first:
                    end = parts[path].index(b'>', offset)
                    self.assertEqual(parts[path][end - 1:end], b'/')
                    parts[path] = parts[path][:offset] + parts[path][end + 1:]
                    data = audit.pack(parts)

    def test_custom(self):
        # Part 1 §15.2.12.3; CT_Properties permits zero properties.
        p = minimal()
        add(p, 'custom-properties', CUSTOM)
        self.assertEqual(read(p), 'strict')
        add(p, 'custom-properties', CUSTOM, suffix='2')
        self.assertNotEqual(read(p), 'strict')
        for xml in (CUSTOM.replace('2006', '2005'), CUSTOM.replace('/>', '>private</Properties>'),
                    CUSTOM.replace('/>', '><property/></Properties>')):
            p = minimal()
            add(p, 'custom-properties', xml)
            self.assertNotEqual(read(p), 'strict')
        p = minimal()
        add(p, 'custom-properties', CUSTOM, RELS)
        self.assertNotEqual(read(p), 'strict')

    def test_separators(self):
        for kind in ('footnote', 'endnote'):
            xml = separators(kind)
            p = minimal()
            add(p, kind + 's', xml)
            self.assertEqual(read(p), 'strict')
            p[DOC] = p[DOC].replace('<w:t>A</w:t>', f'<w:{kind}Reference w:id="2"/>')
            self.assertNotEqual(read(p), 'strict')
            for bad in (xml.replace('"-1"', '"0"'), xml.replace('separator"', 'normal"'),
                        xml.replace('<w:separator/>', '<w:t>hidden</w:t>'),
                        xml.replace('w:separator/', 'w:continuationSeparator/')):
                p = minimal()
                add(p, kind + 's', bad)
                self.assertNotEqual(read(p), 'strict')
            p = minimal()
            add(p, kind + 's', xml)
            p['word/_rels/' + kind + 's.xml.rels'] = EMPTY.replace(
                '/>', '><Relationship Id="x" Target="https://example.invalid" TargetMode="External" Type="hyperlink"/></Relationships>')
            self.assertEqual(read(p), 'Opc.forbidden')


if __name__ == '__main__':
    unittest.main()
