"""A2 native Office reader. All inputs are generated from pinned synthetic controls."""
import json
import subprocess
import unittest

import advance_word as aw
from formats import BIN, run, unpack, trials
from load import fixed_controls, MC, WORKSHEET, DOCUMENT
from rich import pack

W14 = 'http://schemas.microsoft.com/office/word/2010/wordml'
AC = 'http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac'


def compatible(data):
    return json.loads(subprocess.run([BIN, '--compatible'], input=data, capture_output=True,
                                     check=True, timeout=15).stdout)


def changed(files, path, attrs, old, new):
    xml = files[path].decode()
    assert old in xml
    xml = xml.replace(old, new, 1).replace('>', f' xmlns:mc="{MC}" {attrs}>', 1)
    return pack({**files, path: xml.encode()})


class Office(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.controls = fixed_controls()[0]
        for key, data, status, _ in trials():
            group, profile, case = key.split('/')
            if (group, case) in (('D1', 'space'), ('P1', 'base')):
                assert status == 'strict'
                cls.controls[profile+'/'+case] = unpack(data)

    def test_mce(self):
        for profile in ('Strict', 'Transitional'):
            for case, path, attrs, old, new in [
                ('space', DOCUMENT, f'xmlns:w14="{W14}" mc:Ignorable="w14"',
                 '<w:p>', '<w:p w14:paraId="12345678">'),
                ('s/implicit', WORKSHEET, f'xmlns:x14ac="{AC}" mc:Ignorable="x14ac"',
                 '<row r="7"', '<row r="7" x14ac:dyDescent="0.25"'),
                ('base', 's1.xml', '', '</p:spPr>', '<a:extLst/></p:spPr>'),
            ]:
                files = self.controls[profile+'/'+case]
                control = run(pack(files))
                self.assertEqual(control['status'], 'strict')
                with self.subTest(profile=profile, part=path):
                    got = run(changed(files, path, attrs, old, new))
                    self.assertEqual(got.get('load'), 'strict', got.get('stage'))
                    self.assertTrue(got['retained'])
                    self.assertEqual(got['model']['profile'], profile)
                    def visible(result):
                        return [[i['text'] for i in page['items']] for page in result['pages']]
                    self.assertEqual(visible(got), visible(control))
                with self.subTest(profile=profile, required=path):
                    got = run(changed(files, path, 'xmlns:u="urn:u" mc:MustUnderstand="u"', old, old))
                    self.assertEqual((got['stage'], got['status']), ('Mce', 'unsupported'))

    def test_scope(self):
        files = self.controls['Strict/space']
        attrs = 'xmlns:u="urn:u" xmlns:v="urn:u" mc:Ignorable="u w" mc:MustUnderstand="w"'
        text = '<w:r><w:t>後</w:t></w:r>'
        for token in ('u:wrap', 'u:*'):
            wrapped = f'<v:wrap>{text}</v:wrap>'
            data = changed(files, DOCUMENT, attrs+f' mc:ProcessContent="{token}"', text, wrapped)
            self.assertIn('"後"', json.dumps(run(data)['pages'], ensure_ascii=False))
        hidden = '<u:discard mc:MustUnderstand="u"><w:r><w:t>SECRET</w:t></w:r></u:discard>'
        pages = json.dumps(run(changed(files, DOCUMENT, attrs, text, hidden+text))['pages'], ensure_ascii=False)
        self.assertIn('"後"', pages)
        self.assertNotIn('SECRET', pages)
        for extra, content in [
            (' mc:ProcessContent="u:wrap"', f'<v:wrap mc:MustUnderstand="v">{text}</v:wrap>'),
            (' mc:ProcessContent="bad:name"', text),
            (' mc:ProcessContent="u:1"', text),
            ('', '<u:bad xmlns:u="urn:other"/>'),
            ('', '<w:bad/>'),
        ]:
            with self.subTest(extra=extra, content=content):
                self.assertNotIn('load', run(changed(files, DOCUMENT, attrs+extra, text, content)))

    def test_choice(self):
        files = self.controls['Strict/space']
        attrs = ('xmlns:u="http://purl.oclc.org/ooxml/drawingml/wordprocessingDrawing" '
                 'xmlns:z="urn:unknown" mc:MustUnderstand="u"')
        text = '<w:r><w:t>後</w:t></w:r>'
        block = (f'<mc:AlternateContent><mc:Choice Requires="u">{text}</mc:Choice>'
                 '<mc:Fallback><w:r><w:t>SECRET</w:t></w:r></mc:Fallback></mc:AlternateContent>')
        for prefix in ('u', 'mc'):
            with self.subTest(prefix=prefix):
                got = run(changed(files, DOCUMENT, attrs, text,
                                  block.replace('Requires="u"', f'Requires="{prefix}"')))
                if prefix == 'mc':
                    self.assertEqual(got.get('stage'), 'Mce')
                else:
                    pages = json.dumps(got['pages'], ensure_ascii=False)
                    self.assertIn('後', pages)
                    self.assertNotIn('SECRET', pages)
        for tag in ('mc:Fallback', 'mc:Choice', 'mc:AlternateContent'):
            content = block.replace('<'+tag, f'<{tag} mc:MustUnderstand="z"')
            got = run(changed(files, DOCUMENT, attrs, text, content))
            self.assertEqual(got.get('load'), 'strict' if tag == 'mc:Fallback' else None)

    def test_extension(self):
        for profile in ('Strict', 'Transitional'):
            files = self.controls[profile+'/base']
            for bad in ('<a:extLst/><a:extLst/>', '<a:extLst><a:ext uri="urn:x"/></a:extLst>',
                        '<a:extLst bad="1"/>', '<a:extLst/><a:noFill/>'):
                with self.subTest(profile=profile, bad=bad):
                    self.assertNotIn('load', run(changed(files, 's1.xml', '', '</p:spPr>', bad+'</p:spPr>')))

    def test_deck(self):
        files = unpack(aw.rc.controls()[0]['CT-176/title.pptx'][0])
        path = 'ppt/slides/slide1.xml'
        def insert(old, new):
            return run(pack(aw.mutate(files, path, old.encode(), new.encode())))
        with self.subTest(case='shape'):
            self.assertEqual(insert('<p:spPr/>', '<p:spPr><a:extLst/></p:spPr>').get('load'), 'strict')
        extension = ('<p:extLst xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" '
                     f'xmlns:mc="{MC}" xmlns:u="urn:u" mc:Ignorable="u" mc:ProcessContent="u:wrap">'
                     '<p:ext uri="{BB962C8B-B14F-4D97-AF65-F5344CB8AC3E}">'
                     '<u:wrap><p14:creationId val="8"/></u:wrap></p:ext></p:extLst></p:cSld>')
        self.assertNotIn('load', insert('</p:cSld>', extension))
        for start, end in [('<u:wrap>', '</u:wrap>'),
                           ('<mc:AlternateContent><mc:Choice Requires="p">',
                            '</mc:Choice></mc:AlternateContent>')]:
            nested = extension.replace('<p:ext uri=', start+'<p:ext uri=').replace('</p:ext>', '</p:ext>'+end)
            self.assertNotIn('load', insert('</p:cSld>', nested))
        known = extension.replace('<u:wrap>', '').replace('</u:wrap>', '')
        self.assertEqual(insert('</p:cSld>', known).get('load'), 'strict')

    def test_ids(self):
        cases = aw.rc.controls()[0]
        examples = {k:cases[k][0] for k in aw.rc.DUPLICATES}
        seeds = aw.seeds(unpack(next(iter(examples.values()))))
        examples['frame-only'] = pack(seeds['frame-only'])
        for key, data in examples.items():
            aw.assignment(key, data)
            expected = aw.trial(data)
            detail = expected.pop('trial')
            detail.update(rule='W-DRAW-ID-01/1.0', notice=aw.NOTICE,
                          original=run(data))
            expected.update(load='compatible', status='compatible', compatibility=detail)
            self.assertEqual(compatible(data), expected)
            distinct = pack(aw.mapping(unpack(data))[1])
            self.assertEqual(compatible(distinct), run(distinct))
            self.assertEqual(run(data), detail['original'])

    def test_denied(self):
        data = aw.rc.controls()[0][aw.rc.DUPLICATES[0]][0]
        files = unpack(data)
        extra = {
            'duplicate-relationship': aw.mutate(files, 'word/_rels/document.xml.rels',
                                                b'Id="rId4"', b'Id="rId3"'),
            'picture-only': pack(aw.seeds(files)['picture-only']),
            'zip': pack({**files, '../unsafe': b'x'}),
            'xml': pack({**files, DOCUMENT: files[DOCUMENT]+b'<'}),
            'namespace': aw.mutate(files, DOCUMENT, b'<w:document ', b'<w:document z:q="1" '),
            'required': aw.mutate(files, DOCUMENT, b'<w:document ',
                                  b'<w:document xmlns:z="urn:z" mc:MustUnderstand="z" '),
            'missing': pack({k:v for k,v in files.items() if k != DOCUMENT}),
        }
        for key, raw in list(aw.denied(data))+list(extra.items()):
            with self.subTest(key=key):
                if isinstance(raw, dict):
                    raw = pack(raw)
                strict = run(raw)
                self.assertIn(strict['status'], ('invalid','unsupported','forbidden','limit'))
                self.assertEqual(compatible(raw), strict)


if __name__ == '__main__':
    unittest.main()
