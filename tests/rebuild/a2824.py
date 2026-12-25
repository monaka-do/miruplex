"""A28-24: inert, explicit-only web hyperlinks. No external access."""
import json
import unittest

from a21 import notes, compatible, q
from audit_stops import inputs, pinned
from diagnose import scan

URL = 'https://example.invalid/PRIVATE_PATH'
RULE = 'P-WEB-OFF-01/1.0'


def fixture(url=URL, role='hyperlink', mode='External', use='web'):
    doc = notes.simple('Transitional', 'base')
    edge = f'<Relationship Id="web" Type="{notes.REL}/{role}" Target="{url}" TargetMode="{mode}"/>'
    click = f'<a:hlinkClick r:id="{use}"/>'
    doc = q.edit(doc, '_rels/s1.xml.rels', '</Relationships>', edge+'</Relationships>')
    return q.edit(doc, 's1.xml', '</a:rPr>', click+'</a:rPr>')


class Links(unittest.TestCase):
    def test_two_click_sites(self):
        # Both locations use the same edge, including the Office color extension.
        color = ('<a:extLst><a:ext uri="{A12FA001-AC4F-418D-AE19-62706E023703}">'
                 '<ahyp:hlinkClr xmlns:ahyp="http://schemas.microsoft.com/office/drawing/2018/hyperlinkcolor" '
                 'val="tx"/></a:ext></a:extLst>')
        doc = q.edit(fixture(), 's1.xml', '<a:hlinkClick r:id="web"/>',
                     '<a:hlinkClick r:id="web" history="1" highlightClick="0" endSnd="0" '
                     'action="" invalidUrl="" tgtFrame="" tooltip="">'+color+'</a:hlinkClick>')
        base = '<p:cNvPr id="2" name="shape2"/>'
        doc = q.edit(doc, 's1.xml', base, base[:-2]+'><a:hlinkClick r:id="web" tooltip=""/></p:cNvPr>')
        self.assertEqual(compatible(doc)['status'], 'compatible')
        for before, after in [('val="tx"', 'val="unknown"'), ('history="1"', 'history="0"'),
                              ('action=""', 'action="execute"'), ('r:id="web" tooltip', 'r:id="absent" tooltip')]:
            bad = q.edit(doc, 's1.xml', before, after)
            self.assertEqual(scan(q.package(bad), True)['load'], 'rejected')

    def test_inert(self):
        click = '<a:hlinkClick r:id="web"/>'
        ref = compatible(q.edit(notes.simple('Transitional','base'),'s1.xml','</a:rPr>', ' '*len(click)+'</a:rPr>'))
        for scheme in ['http','https']:
            doc = fixture(URL.replace('https', scheme))
            self.assertEqual(notes.read(doc, [])['status'],'forbidden')
            result = compatible(doc)
            self.assertEqual(result.get('status'),'compatible')
            self.assertEqual(result['pages'],ref['pages'])
            self.assertEqual(result['compatibility']['rule'],RULE)
            diag = scan(q.package(doc),True)
            self.assertEqual(diag['warnings'],[RULE])
            self.assertNotRegex(json.dumps([result,diag]), r'PRIVATE_PATH|example.invalid')

    def test_reject(self):
        for url in ['file:///tmp/a','javascript:alert(1)','//example.invalid','https://',
                    'https://a@b.example','https://a.invalid\\x','mailto:b@example.invalid']:
            self.assertEqual(compatible(fixture(url))['status'],'forbidden')
        for change in [dict(role='image'),dict(role='package'),dict(mode='Internal')]:
            self.assertEqual(compatible(fixture(**change))['status'],'forbidden')
        for doc in [fixture(use='other'),q.edit(fixture(),'s1.xml','r:id="web"','r:id="web" action="execute"'),
                    q.edit(fixture(),'s1.xml','<a:hlinkClick r:id="web"/>','')]:
            self.assertEqual(scan(q.package(doc),True)['load'],'rejected')

    def test_raw(self):
        raw, = [v for k,v in pinned(inputs()).items() if k.startswith('8042790f')]
        from measure_stops import observe
        from load_summary import OFFICE
        row = observe(OFFICE, raw, 'compatible')
        self.assertEqual((row['part'],row['byte'],row['element'],row['position_note']),
                         (33,0,None,'binary-media'))
        self.assertEqual(scan(raw)['primary']['a0'],'U03')
        p = scan(raw,True)['primary']
        self.assertEqual((p['stage'],p['status'],p['part']), ('Structure','limit',33))


if __name__ == '__main__':
    unittest.main()
