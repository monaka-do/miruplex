"""A21. Presentation list order, composable warnings and pinned deck controls."""
import unittest

import a18_1 as notes
from a18_1 import CT, RID, q

ORDER = 'P-NOTES-ORDER-01/1.0'
MASTER = 'P-MASTER-OVERRIDE-01/1.0'


def inverse(doc, between=''):
    removed = q.edit(doc, q.P, RID, '')
    return q.edit(removed, q.P, '</p:sldIdLst>', '</p:sldIdLst>' + between + RID)


def compatible(doc):
    return notes.read(doc, ['--compatible'])


class Order(unittest.TestCase):
    def test_simple_order_diagnostic(self):
        ref = notes.simple('Transitional', 'base')
        doc = q.edit(ref, 'p.xml', '</p:sldIdLst>', '</p:sldIdLst>' + RID)
        doc = notes.add(doc, CT, '</Types>',
                        f'<Override PartName="/nm.xml" ContentType="{notes.MIME}notesMaster+xml"/>')
        doc['nm.xml'] = notes.note_xml(0)
        doc = notes.add(doc, '_rels/p.xml.rels', '</Relationships>',
                        notes.edge('rNote', 'notesMaster', 'nm.xml'))
        failure = notes.read(doc, [])
        self.assertEqual(failure['status'], 'invalid')
        recovered = compatible(doc)
        self.assertEqual(recovered['compatibility']['original'], failure)
        self.assertEqual(recovered['pages'], compatible(ref)['pages'])

    def test_only_adjacent_lists(self):
        doc = notes.deck(2, True)
        correct = compatible(doc)
        self.assertEqual(correct['load'], 'strict')
        changed = inverse(doc)
        for flag in ([], ['--trial']):
            failed = notes.read(changed, flag)
            self.assertEqual(failed['stage'], 'Structure')
            self.assertEqual(failed['byte'], changed[q.P].index(b'<p:notesMasterIdLst>'))
        result = compatible(changed)
        self.assertEqual(result.get('load'), 'compatible')
        self.assertEqual(result['pages'], correct['pages'])
        self.assertEqual(result['model'], correct['model'])
        self.assertTrue(result['retained'])
        detail = result['compatibility']
        self.assertEqual(detail['rule'], ORDER)
        self.assertTrue(detail['notice'])
        self.assertEqual(detail['changes'], [changed[q.P].index(x) for x in
                                            (b'<p:sldIdLst>', b'<p:notesMasterIdLst>')])
        self.assertEqual(detail['original'], failed)
        double = notes.add(changed, CT, '</Types>',
                           '<Override PartName="/ppt/slideMasters/slideMaster9.xml" ContentType="'
                           + notes.MIME + 'slideMaster+xml"/>')
        self.assertEqual(notes.read(double, [])['stage'], 'Opc')
        both = compatible(double)
        self.assertEqual(both['pages'], correct['pages'])
        self.assertTrue(both['retained'])
        self.assertEqual(both['compatibility']['rule'], MASTER)
        self.assertEqual(both['compatibility']['additional'], [detail])
        self.assertIn(detail['notice'], both['compatibility']['notice'])

    def test_near_misses(self):
        doc = notes.deck(2, True)
        other = '<p:handoutMasterIdLst/>'
        alternate = ('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
                     'xmlns:x="urn:unknown"><mc:Choice Requires="x"><p:handoutMasterIdLst/>'
                     '</mc:Choice><mc:Fallback/></mc:AlternateContent>')
        for bad in (inverse(doc, other), inverse(doc, alternate), inverse(doc, RID),
                    q.edit(inverse(doc), q.P, 'r:id="rNote"', 'r:id="rId1"'),
                    q.edit(inverse(doc), q.P, '<p:notesMasterId r:id="rNote"/>', ''),
                    inverse(notes.add(doc, notes.MASTER, '</p:notesMaster>', '<script/>'))):
            self.assertNotIn('load', compatible(bad))



GUID = '{12345678-ABCD-1234-1234-123456789ABC}'
FAMILY = ('<a:extLst><a:ext uri="{05A4C25C-085E-4340-85A3-A5531E510DB2}">'
          '<t:themeFamily xmlns:t="http://schemas.microsoft.com/office/thememl/2012/main" '
          f'name="{notes.TOKEN}" id="{GUID}" vid="{GUID}"/></a:ext></a:extLst>')
FLAGS = '<p:hf sldNum="0" hdr="false" dt="0" ftr="0"/>'
STYLE = ('<p:notesStyle><a:lvl1pPr><a:defRPr sz="1200"/></a:lvl1pPr>'
         '<a:lvl9pPr marL="0"/></p:notesStyle>')


class Private(unittest.TestCase):
    def setUp(self):
        self.doc = notes.deck(1, True)

    def same(self, doc):
        expected = notes.read(self.doc, [])['pages']
        # Inserting a style can relocate later inherited properties without
        # changing their identity. Check the exact offset change as well.
        for page in expected:
            maps = [page['backgroundOrigin']] + [i['origin'] for i in page['items']]
            for origins in maps:
                for origin in origins.values():
                    part, byte, inherited = origin
                    path = list(doc)[part-1]
                    old, new = self.doc[path], doc[path]
                    if new[:byte+1] != old[:byte+1]:
                        origin[1] += len(new) - len(old)
                        self.assertEqual(new[origin[1]:], old[byte:])
        for mode in ([], ['--compatible']):
            result = notes.read(doc, mode)
            self.assertEqual(result['status'], 'strict')
            self.assertTrue(result['retained'])
            self.assertEqual(result['pages'], expected)
            notes.origins(doc, result['model'], 1)

    def rejected(self, doc):
        for mode in ([], ['--compatible']):
            self.assertIn(notes.read(doc, mode)['status'], ('unsupported', 'invalid'))

    def test_private_styles(self):
        def styled(style):
            return notes.add(self.doc, notes.MASTER, '</p:notesMaster>', style)
        self.same(styled(STYLE))
        for bad in (STYLE + STYLE, STYLE.replace('lvl9', 'lvl1'),
                    STYLE.replace('1200', '99'), STYLE.replace('lvl9', 'lvl10'),
                    STYLE.replace('lvl9', 'unknown')):
            self.rejected(styled(bad))
        self.rejected(notes.add(self.doc, notes.note(1), '</p:notes>', STYLE))

    def test_private_placeholder(self):
        xml = self.doc[notes.MASTER]
        # The slide image has no text body. It is never a visible shape.
        start, end = xml.index(b'<p:txBody>'), xml.index(b'</p:txBody>') + len(b'</p:txBody>')
        shape = (xml[:start] + xml[end:]).replace(b'type="body"', b'type="sldImg"')
        shape = shape.replace(b'<p:cNvSpPr/>', b'<p:cNvSpPr><a:spLocks noChangeAspect="1" noRot="true"/></p:cNvSpPr>')
        shape = shape.replace(b'<p:spPr/>', b'<p:spPr><a:ln w="20116800"><a:solidFill>'
                              b'<a:prstClr val="black"/></a:solidFill></a:ln></p:spPr>')
        self.same({**self.doc, notes.MASTER: shape})
        for token, repl in ((b'true', b'bad'), (b'20116800', b'20116801'),
                            (b'black', b'unknown'), (b'sldImg', b'other')):
            self.rejected({**self.doc, notes.MASTER: shape.replace(token, repl)})

    def test_master(self):
        def header(tag):
            return notes.add(self.doc, notes.q.M, '<p:txStyles>', tag)
        self.same(header(FLAGS))
        for invalid in (FLAGS + FLAGS, FLAGS.replace('false', 'bad'), FLAGS.replace('false', 'true')):
            self.rejected(header(invalid))

    def test_family(self):
        def themed(ext):
            return notes.add(self.doc, notes.THEME, '</a:theme>', ext)
        self.same(themed(FAMILY))
        for bad in (FAMILY + FAMILY, FAMILY.replace('05A4', '05A5'), FAMILY.replace('2012', '2013'),
                    FAMILY.replace(GUID, 'bad'), FAMILY.replace('vid=', 'unknown='),
                    FAMILY.replace('/></a:ext>', '><a:ext/></t:themeFamily></a:ext>')):
            self.rejected(themed(bad))

    def test_matrix(self):
        def transform(value):
            xml = self.doc[notes.THEME]
            token = b'<a:schemeClr val="phClr"/>'
            self.assertIn(token, xml)
            return {**self.doc, notes.THEME: xml.replace(token,
                    f'<a:schemeClr val="phClr"><a:lumMod val="{value}"/></a:schemeClr>'.encode(), 1)}
        self.same(transform('110000'))
        self.rejected(transform('2147483648'))
        self.rejected(transform('1%2'))



class Original(unittest.TestCase):
    def test_every_shape_and_text(self):
        from audit_stops import pinned, inputs, unpack
        from xml.etree import ElementTree as ET

        raw, = [d for h, d in pinned(inputs()).items() if h.startswith('6cb576b8')]
        parts = unpack(raw)
        self.assertEqual(len(parts), 32)
        result = q.run_cli(notes.OFFICE, raw, '--compatible')
        self.assertEqual(result.get('load'), 'compatible')
        self.assertEqual(result['status'], 'compatible')
        self.assertTrue(result['retained'])
        self.assertEqual(len(result['model']['links']), 33)
        self.assertEqual(len(result['model']['parts']), sum(
            path != CT and not path.endswith('.rels') for path in parts))
        detail = result['compatibility']
        self.assertEqual(detail['rule'], MASTER)
        self.assertEqual(detail['changes'], [1414, 1692, 1970])
        self.assertEqual(detail['original']['a0'], 'U03')
        order, = detail['additional']
        self.assertEqual(order['rule'], ORDER)
        self.assertEqual(order['changes'], [411, 560])
        self.assertTrue(order['notice'] and order['notice'] in detail['notice'])
        self.assertEqual(order['original'], dict(stage='Structure', status='unsupported', part=7, byte=560))
        pages = result['pages']
        self.assertEqual([p['part'] for p in pages], [13, 17, 21, 25])
        for number, (page, count, strings) in enumerate(zip(pages, [5, 17, 17, 25], [2, 9, 10, 13]), 1):
            name = notes.slide(number)
            self.assertEqual(page['size'], [960, 720])
            self.assertFalse(page['hidden'])
            self.assertEqual(list(parts)[page['part'] - 1], name)
            shapes = ET.fromstring(parts[name]).findall('{*}cSld/{*}spTree/{*}sp')
            self.assertEqual(len(shapes), count)
            self.assertEqual(len(page['items']), count)
            self.assertEqual(sum(bool(item['text']) for item in page['items']), strings)
            for shape, item in zip(shapes, page['items']):
                # Do not place private text in a failed assertion's message.
                self.assertTrue(item['text'] == ''.join(t.text or '' for t in shape.iterfind('.//{*}t')))
                prop = shape.find('{*}spPr')
                kind = prop.find('{*}prstGeom').get('prst')
                if shape.find('{*}nvSpPr/{*}cNvSpPr').get('txBox') in ('1', 'true'):
                    kind = 'textBox'
                self.assertEqual(item['preset']['kind'], kind)
                transform = prop.find('{*}xfrm')
                frame = [int(transform.find('{*}'+tag).get(key))/9525
                         for tag, key in (('off', 'x'), ('off', 'y'), ('ext', 'cx'), ('ext', 'cy'))]
                self.assertEqual(item['preset']['frame'], frame)
                self.assertIn(page['part'], item['sources'])
                for key in ('off', 'ext', 'geometry'):
                    part, offset, _ = item['origin'][key]
                    self.assertEqual(part, page['part'])
                    self.assertTrue(parts[name].startswith(
                        b'prst=' if key == 'geometry' else b'<a:' + key.encode(), offset))


def deck_guard(kind=None,alpha=None,rect=(250,220,100,60)):
    def shape(i,prst,box,style,text=''):
        x,y,w,h=[n*9525 for n in box]
        spec=' txBox="1"' if text else ''
        return (f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="Box"/><p:cNvSpPr{spec}/><p:nvPr/></p:nvSpPr><p:spPr>'
            f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
            f'<a:prstGeom prst="{prst}"><a:avLst/></a:prstGeom>{style}<a:ln/></p:spPr>{text}</p:sp>')
    body=('<p:txBody><a:bodyPr anchor="ctr"/><a:lstStyle/><a:p><a:pPr algn="ctr"/>'
          '<a:r><a:rPr sz="1500"><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill></a:rPr>'
          '<a:t>guard</a:t></a:r></a:p></p:txBody>')
    fill='<a:solidFill><a:srgbClr val="000000">'+(f'<a:alpha val="{alpha}"/>' if alpha else '')+'</a:srgbClr></a:solidFill>'
    shapes=shape(2,kind,(100,50,400,400),fill) if kind else ''
    shapes+=shape(3,'rect',rect,'<a:noFill/>',body)
    doc=notes.deck(1,False)
    old=doc[q.S].decode().split('<p:sp>',1)[1].split('</p:spTree>',1)[0]
    return q.edit(doc,q.S,'<p:sp>'+old,shapes)


class Visibility(unittest.TestCase):
    def test_line_ink(self):
        doc = deck_guard('rect')
        src = doc[q.S]
        start = src.index(b'<p:spPr>')
        end = src.index(b'</p:spPr>') + len(b'</p:spPr>')
        style = (b'<p:spPr><a:xfrm><a:off x="952500" y="2238375"/><a:ext cx="3810000" cy="0"/>'
                 b'</a:xfrm><a:prstGeom prst="line"><a:avLst/></a:prstGeom><a:noFill/>'
                 b'<a:ln w="952500"><a:solidFill><a:srgbClr val="000000"/></a:solidFill>'
                 b'<a:prstDash val="solid"/></a:ln></p:spPr>')
        xml = src[:start] + style + src[end:].replace(b'FFFFFF', b'000000')
        bad = compatible({**doc, q.S: xml})
        self.assertEqual((bad.get('stage'), bad['status']), ('Layout', 'unsupported'))
        self.assertNotIn('guard', str(bad))
        self.assertEqual(compatible({**doc, q.S: xml.replace(b'000000"', b'112233"', 1)})['status'], 'strict')

        # The outline reaches 50px beyond the geometry and covers earlier text.
        frame = style.replace(b'2238375', b'2476500').replace(b'cy="0"', b'cy="1524000"')
        frame = frame.replace(b'prst="line"', b'prst="rect"').replace(
            b'<a:noFill/>', b'<a:solidFill><a:srgbClr val="112233"/></a:solidFill>')
        after = q.edit(deck_guard(), q.S, 'FFFFFF', '000000')
        shape = b'<p:sp><p:nvSpPr><p:cNvPr id="8" name="Box"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>' + frame + b'</p:sp>'
        covered = compatible(notes.add(after, q.S, '</p:spTree>', shape.decode()))
        self.assertEqual((covered.get('stage'), covered['status']), ('Layout', 'unsupported'))

    def test_cover(self):
        for args in [(), ('donut',), ('rect', 1), ('rect', 99999),
                     ('ellipse', None, (100, 51, 100, 60))]:
            with self.subTest(args=args):
                r = compatible(deck_guard(*args))
                self.assertEqual((r.get('stage'), r['status']), ('Layout', 'unsupported'))
                self.assertNotIn('guard', str(r))
        for kind in ('rect', 'ellipse', 'wedgeRoundRectCallout'):
            with self.subTest(kind=kind):
                r = compatible(deck_guard(kind))
                self.assertEqual(r['status'], 'strict')
                self.assertEqual(r['pages'][0]['items'][-1]['text'], 'guard')


class EditingMetadata(unittest.TestCase):
    def test_sections_guides(self):
        base = notes.deck(2, True)
        ext = ('<p:extLst><p:ext uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}">'
               '<x:sectionLst xmlns:x="http://schemas.microsoft.com/office/powerpoint/2010/main">'
               '<x:section name="PRIVATE_SECTION" id="{e5d17206-69aa-585f-adff-7a061ad581af}">'
               '<x:sldIdLst><x:sldId id="256"/><x:sldId id="257"/></x:sldIdLst>'
               '</x:section></x:sectionLst></p:ext><p:ext uri="{EFAFB233-063F-42B5-8137-9DF3F51BA10A}">'
               '<x:sldGuideLst xmlns:x="http://schemas.microsoft.com/office/powerpoint/2012/main"/>'
               '</p:ext></p:extLst>')
        def add(value):
            return notes.add(base, q.P, '</p:presentation>', value)
        result = compatible(add(ext))
        self.assertEqual(result['status'], 'strict')
        self.assertEqual(result['pages'], compatible(base)['pages'])
        self.assertNotIn('PRIVATE_SECTION', str(result))
        self.assertEqual(compatible(inverse(add(ext)))['pages'], result['pages'])
        dup = ext.split('<x:section name=')[1].split('</x:section>')[0]
        dup = '<x:section name=' + dup.replace('e5d17206','E5D17206').replace('<x:sldId id="256"/>','') + '</x:section>'
        duplicate_id = ext.replace('<x:sldId id="257"/>','').replace('</x:sectionLst>',dup+'</x:sectionLst>')
        reverse = ext.replace('256','258').replace('257','256').replace('258','257')
        for bad in (duplicate_id, reverse, '<p:extLst/>'+ext, ext+ext, ext.replace('257','256'), ext.replace('257','258'),
                    ext.replace('2012/main','2013/main'), ext.replace('e5d17206','bad'),
                    ext.replace('521415D9','00000000'), ext.replace('main"/>','main"><x:guide/></x:sldGuideLst>'),
                    ext.replace('<x:sldId id="257"/>',''),ext.replace('257"/>','257">X</x:sldId>')):
            self.assertNotIn(compatible(add(bad))['status'], ('compatible','strict'))

    def test_mac_wrap(self):
        base = deck_guard('rect')
        ext = ('<a:extLst><a:ext uri="{C572A759-6A51-4108-AA02-DFA0A04FC94B}">'
               '<m:wrappingTextBoxFlag xmlns:m="http://schemas.microsoft.com/office/mac/drawingml/2011/main"'
               ' val="0"/></a:ext></a:extLst>')
        def read(value, end='</p:spPr>'):
            return compatible({**base, q.S:base[q.S].replace(end.encode(),(value+end).encode(),1)})
        self.assertEqual(read(ext)['status'], 'strict')
        # Match the byte positions of subsequent text provenance.
        self.assertEqual(read(ext)['pages'], read(' '*len(ext))['pages'])
        for bad in ('<a:extLst/>'+ext, ext+ext, ext.replace('2011','2012'), ext.replace('val="0"','val="1"'),
                    ext.replace('val="0"','val="0" other="1"')):
            self.assertNotIn(read(bad)['status'], ('compatible','strict'))
        self.assertNotIn(read(ext,'</p:sp>')['status'], ('compatible','strict'))


class EmbeddedWorkbook(unittest.TestCase):
    """A28-2. Mutate only pinned in-memory copies. Never print private cells."""
    def test_embedded_sources(self):
        from audit_stops import pinned, inputs
        from io import BytesIO
        from zipfile import ZipFile
        from xml.etree import ElementTree as ET
        raw, = [d for h,d in pinned(inputs()).items() if h.startswith('6875b104')]
        with ZipFile(BytesIO(raw)) as outer:
            doc = {p:outer.read(p) for p in outer.namelist()}
        books = [p for p in doc if p.startswith('ppt/embeddings/')]
        self.assertEqual(len(books),2)
        def check(original, path, old, new, extra=None):
            buf = BytesIO()
            with ZipFile(BytesIO(doc[original])) as before, ZipFile(buf,'w') as after:
                for entry in before.infolist():
                    data = before.read(entry)
                    if entry.filename == path:
                        self.assertIn(old,data)
                        data = data.replace(old,new,1)
                    after.writestr(entry,data)
                if extra:
                    after.writestr(extra,b'not a workbook')
            return compatible({**doc,original:buf.getvalue()})
        def stop(r):
            self.assertEqual(set(r), {'stage','status','part','byte'})
            self.assertEqual(r['stage'],'Structure')
            return r['part'],r['byte']
        result = compatible(doc)
        self.assertEqual((result['load'], result['status']), ('compatible', 'compatible'))
        self.assertEqual([len(p['items']) for p in result['pages']], [3, 13, 6, 24, 17, 2])
        self.assertEqual(sum('chart' in i for i in result['pages'][2]['items']), 2)
        sheet = 'xl/worksheets/sheet1.xml'
        for book in books:
            chart, = [p for p in doc if p.startswith('ppt/charts/chart') and
                      ET.fromstring(doc['ppt/charts/_rels/'+p.split('/')[-1]+'.rels'])[0].get('Target')[3:]==book[4:]]
            location = list(doc).index(chart)+1,doc[chart].index(b'<c:externalData')
            for path, old, new in (
                (sheet,b'<dimension ref="A1:',b'<dimension ref="B1:'),
                ('xl/workbook.xml',b'sheetId="1"',b'sheetId="bogus"'),
                ('xl/sharedStrings.xml',b' count="',b' count="bad'),
                ('xl/styles.xml',b'</fonts>',b'<f>1+2</f></fonts>'),
                (sheet,b'<row ',b'<row hidden="1" '),
                (sheet,b'<sheetData>',b'<cols><col min="1" max="3" hidden="1"/></cols><sheetData>'),
                (sheet,b'<c r="B2">',b'<c r="B2"><f>1+1</f>'),
                (sheet,b'<c r="B2"><v>',b'<c r="B2"><v>999'),
                ('xl/workbook.xml',b'<sheet ',b'<sheet state="veryHidden" '),
                ('xl/styles.xml',b'</styleSheet>',b'<cellXfs count="1"><xf numFmtId="1"/></cellXfs></styleSheet>'),
                ('xl/_rels/workbook.xml.rels',b' Target=',b' TargetMode="External" Target='),
                ('xl/sharedStrings.xml',b'<t>',b'<t>PRIVATE_CELL'),
                ('xl/tables/table1.xml',b'</table>',b'<autoFilter ref="A1:B2"/></table>'),
                ('xl/',b'',b'x'),
            ):
                self.assertEqual(stop(check(book,path,old,new)),location)
            self.assertEqual(stop(check(book,sheet,b'',b'','xl/embeddings/nested.xlsx')),location)
            with ZipFile(BytesIO(doc[book])) as archive:
                raw_sheet = archive.read(sheet)
            data_block = raw_sheet[raw_sheet.index(b'<sheetData>'):raw_sheet.index(b'</sheetData>')+12]
            alt = (b'<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
                   b'xmlns:x99="urn:unknown"><mc:Choice Requires="x99"/><mc:Fallback>'+data_block+
                   b'</mc:Fallback></mc:AlternateContent>')
            self.assertEqual(stop(check(book,sheet,data_block,alt)),location)
            if b'<c:barChart>' in doc[chart]:
                line = doc[chart].replace(b'c:barChart',b'c:lineChart')
                self.assertEqual(stop(compatible({**doc,chart:line})),(location[0],line.index(b'<c:externalData')))
            for old,new in ((b'$B$2',b'$B$3'),(b'idx="0"',b'idx="9"')):
                start = doc[chart].index(b'<c:ser>')
                data = doc[chart][:start]+doc[chart][start:].replace(old,new,1)
                self.assertNotEqual(data,doc[chart])
                self.assertEqual(stop(compatible({**doc,chart:data})),location)


if __name__ == "__main__":
    unittest.main()
