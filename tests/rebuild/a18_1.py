"""A18-1. Check private notes and relationship provenance in both native modes."""
import json
from pathlib import Path
import re
import sys
import unittest
from zipfile import ZipFile

from a18_2 import BASE, MAP, OFFICE, ROOT, TEXTS, q
from extra_slides import package as simple

REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NS = 'http://schemas.openxmlformats.org/package/2006/relationships'
MIME = 'application/vnd.openxmlformats-officedocument.presentationml.'
CT = '[Content_Types].xml'
MASTER = 'ppt/notesMasters/notesMaster1.xml'
THEME = 'ppt/theme/theme1.xml'
TOKEN = 'HIDDEN_NOTE_5F8B18'
RID = '<p:notesMasterIdLst><p:notesMasterId r:id="rNote"/></p:notesMasterIdLst>'


def rels(path):
    folder, name = path.rsplit('/', 1)
    return folder + '/_rels/' + name + '.rels'


def edge(key, role, target):
    return f'<Relationship Id="{key}" Type="{REL}/{role}" Target="{target}"/>'


def add(doc, path, tail, content):
    return q.edit(doc, path, tail, content + tail)


def note_xml(i):
    tag = 'notes' if i else 'notesMaster'
    mapping = '' if i else '<p:clrMap ' + MAP + '/>'
    return (f'<p:{tag} xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/>'
            '<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
            '<p:sp><p:nvSpPr><p:cNvPr id="2" name="body"/><p:cNvSpPr/>'
            '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
            '<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r>'
            f'<a:t>{TOKEN}_{i}</a:t></a:r></a:p></p:txBody></p:sp>'
            f'</p:spTree></p:cSld>{mapping}</p:{tag}>').encode()


def slide(i):
    return f'ppt/slides/slide{i}.xml'


def note(i):
    return f'ppt/notesSlides/notesSlide{i}.xml'


def attach(doc, i):
    owner, role, path = (slide(i), 'notesSlide', note(i)) if i else (q.P, 'notesMaster', MASTER)
    target = ('../' if i else '') + path[4:]
    doc = add(doc, rels(owner), '</Relationships>', edge('rNote', role, target))
    doc = add(doc, CT, '</Types>', f'<Override PartName="/{path}" ContentType="{MIME}{role}+xml"/>')
    return {**doc, path: note_xml(i)}


def deck(count, private):
    doc = BASE.copy()
    if count == 1:
        doc = q.edit(doc, q.P, '<p:sldId id="257" r:id="rId8"/>', '')
        doc = q.edit(doc, rels(q.P), edge('rId8', 'slide', 'slides/slide2.xml'), '')
        doc[CT], num = re.subn(rb'<Override PartName="/ppt/slides/slide2.xml" [^>]*/>', b'', doc[CT])
        assert num == 1
        del doc[slide(2)], doc[rels(slide(2))]
    if private:
        doc = add(doc, q.P, '<p:sldIdLst>', RID)
        for i in range(count + 1):
            doc = attach(doc, i)
            links = (edge('rBack', 'slide', f'../slides/slide{i}.xml') +
                     edge('rMaster', 'notesMaster', '../notesMasters/notesMaster1.xml')
                     if i else edge('rTheme', 'theme', '../theme/theme1.xml'))
            doc[rels(note(i) if i else MASTER)] = (
                f'<Relationships xmlns="{NS}">{links}</Relationships>').encode()
    return doc


def invalid():
    d = deck(2, True)
    ref = '../notesSlides/notesSlide1.xml'
    owner = rels(slide(1))
    yield 'missing', q.edit(d, owner, ref, '../notesSlides/absent.xml')
    yield 'mistyped', q.edit(d, CT, 'presentationml.notesSlide+', 'presentationml.slide+')
    # Move a correctly typed edge intact to the wrong owner.
    link = edge('rNote', 'notesSlide', ref)
    moved = q.edit(d, owner, link, '')
    yield 'owner', add(moved, rels(q.L), '</Relationships>', link)
    yield 'external', q.edit(d, rels(note(1)), 'Target="../slides/slide1.xml"',
                             'TargetMode="External" Target="https://example.invalid/blocked"')
    yield 'cross-slide', q.edit(d, rels(note(1)), '../slides/slide1.xml', '../slides/slide2.xml')
    yield 'duplicate-id', add(d, q.P, '</p:notesMasterIdLst>', '<p:notesMasterId r:id="rNote"/>')
    yield 'wrong-id', q.edit(d, q.P, 'r:id="rNote"', 'r:id="rId1"')
    yield 'missing-list', q.edit(d, q.P, RID, '')
    yield 'wrong-root', {**d, note(1): note_xml(0)}
    yield 'shared-note', q.edit(d, rels(slide(2)), 'notesSlide2.xml', 'notesSlide1.xml')
    yield 'script', add(d, MASTER, '</p:notesMaster>', '<script/>')
    yield 'other-master', q.edit(d, rels(note(1)), '../notesMasters/notesMaster1.xml',
                                 '../slideMasters/slideMaster1.xml')
    yield 'no-master', q.edit(d, rels(note(1)),
                              edge('rMaster', 'notesMaster', '../notesMasters/notesMaster1.xml'), '')


def read(doc, mode):
    raw = q.package(doc)
    result = q.run_cli(OFFICE, raw, *mode)
    if TOKEN in json.dumps(result):
        raise AssertionError('private note exposed')
    return result


def origins(doc, model, count, backlink=True):
    def part(path):
        return list(doc).index(path)+1
    expected = [(q.P, 'rNote', 'notesMaster', MASTER), (MASTER, 'rTheme', 'theme', THEME)]
    for i in range(1, count+1):
        expected += [(slide(i), 'rNote', 'notesSlide', note(i)),
                     (note(i), 'rMaster', 'notesMaster', MASTER)]
        back = (note(i), 'rBack', 'slide', slide(i))
        if backlink:
            expected.append(back)
        else:
            assert not any(src == part(note(i)) and kind == REL+'/slide'
                           for src, _, kind, _ in model['links'])
    for owner, key, kind, dest in expected:
        assert [part(owner), key, REL+'/'+kind, part(dest)] in model['links']
        if kind.startswith('notes'):
            root = 'p:notesMaster' if kind == 'notesMaster' else 'p:notes'
            assert model['parts'][str(part(dest))] == [root, 0, MIME+kind+'+xml']


class Notes(unittest.TestCase):
    def test_same_projection(self):
        for mode in ([], ['--compatible']):
            for count in (1, 2):
                with self.subTest(count=count, mode=mode):
                    ref = read(deck(count, False), mode)
                    self.assertEqual(ref['status'], 'strict')
                    doc = deck(count, True)
                    out = read(doc, mode)
                    self.assertEqual(out['status'], 'strict', str(out.get('stage')))
                    self.assertTrue(out['retained'])
                    self.assertEqual([[i['text'] for i in page['items']] for page in out['pages']],
                                     list(TEXTS[:count]))
                    self.assertEqual(out['pages'], ref['pages'])
                    origins(doc, out['model'], count)

    def test_iso_without_backlink(self):
        doc = q.edit(deck(1, True), rels(note(1)), edge('rBack', 'slide', '../slides/slide1.xml'), '')
        for mode in ([], ['--compatible']):
            result = read(doc, mode)
            self.assertEqual(result['status'], 'strict')
            self.assertEqual(result['pages'], read(deck(1, False), mode)['pages'])
            origins(doc, result['model'], 1, backlink=False)

    def test_simple_arbitrary_part_names(self):
        # No implicit ownership by filename, position or page number. Only
        # the second displayed slide (s1) has a note. No notes theme required.
        ref = simple('Transitional', 'base')
        doc = add(ref, 'p.xml', '<p:sldIdLst>', RID)
        for owner, path, role, xml in [('p.xml', 'nm.xml', 'notesMaster', note_xml(0)),
                                       ('s1.xml', 'n.xml', 'notesSlide', note_xml(1))]:
            doc = add(doc, CT, '</Types>', f'<Override PartName="/{path}" ContentType="{MIME}{role}+xml"/>')
            doc[path] = xml
            doc = add(doc, '_rels/'+owner+'.rels', '</Relationships>', edge('rNote', role, path))
        doc['_rels/n.xml.rels'] = (f'<Relationships xmlns="{NS}">'
                                   + edge('rMaster', 'notesMaster', 'nm.xml')
                                   + edge('rBack', 'slide', 's1.xml') + '</Relationships>').encode()
        for mode in ([], ['--compatible']):
            result = read(doc, mode)
            self.assertEqual(result['status'], 'strict')
            self.assertEqual(result['pages'], read(ref, mode)['pages'])

    def test_reject(self):
        for name, doc in invalid():
            for mode in ([], ['--compatible']):
                with self.subTest(name=name, mode=mode):
                    out = read(doc, mode)
                    self.assertFalse(out.get('pages'))
                    expected = {
                        'external': ('Opc', 'forbidden'),
                        'script': ('Structure', 'unsupported'),
                        'duplicate-id': ('Structure', 'invalid'),
                        'wrong-id': ('Structure', 'invalid'),
                        'missing-list': ('Structure', 'invalid'),
                        'wrong-root': ('Structure', 'invalid'),
                    }
                    self.assertEqual((out['stage'], out['status']), expected.get(name, ('Opc', 'invalid')))
                    if name == 'missing-list':
                        self.assertEqual((out['part'], out['byte']),
                                         (list(doc).index(q.P)+1, doc[q.P].index(b'<p:presentation')))

    def test_ct232_edges(self):
        # CT-232 adds a single edge and part. Neither partial mutation is
        # evidence of a valid deck. Both encounter the original invalid
        # axis before presentation validation. Test missing-list separately.
        data = ZipFile(ROOT/'tests/fixtures/office-fix/fixtures.zip').read('sample.pptx')
        for i in (1, 0):
            doc = attach(q.parts(data), i)
            self.assertEqual(len(doc), 47)
            for mode in ([], ['--compatible']):
                with self.subTest(index=i, mode=mode):
                    self.assertEqual(read(doc, mode), dict(stage='Structure', status='invalid',
                                                           part=8, byte=2140))

    def test_original_axis(self):
        data = ZipFile(ROOT/'tests/fixtures/office-fix/fixtures.zip').read('sample.pptx')
        for mode in ([], ['--compatible']):
            out = q.run_cli(OFFICE, data, *mode)
            self.assertEqual((out['stage'], out['status'], out['part'], out['byte']),
                             ('Structure', 'invalid', 8, 2140))
            self.assertFalse(out.get('pages'))


if __name__ == '__main__':
    if not __debug__:
        sys.exit('A18-1 requires assertions')
    if len(sys.argv) > 1:
        OFFICE = Path(sys.argv.pop())
    unittest.main()
