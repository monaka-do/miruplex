"""CT-361. One supported picture, original 4x3 grid; never score as the full file."""
from io import BytesIO
import re
import unittest
from zipfile import ZipFile

from PIL import Image
from a2812 import numbered, SHAPE, n, SLIDE, q, pinned, inputs
import a2821


def original():
    return next(v for h, v in pinned(inputs()).items() if h.startswith('af4dfc3a'))


def pair(mode='both'):
    src = q.parts(original())
    frame, = re.findall(rb'<p:graphicFrame>.*?</p:graphicFrame>',src[SLIDE],re.S)
    doc = numbered()
    doc[q.P] = doc[q.P].replace(b'12192000" cy="6858000" type="screen16x9"',
                               b'7562088" cy="10689336" type="custom"')
    # Substitute a small synthetic photo; use a distinct shape id and a
    # validated PNG instead of bypassing the original's header/size checks.
    pic = b''
    if mode != 'table':
        raw = BytesIO()
        pixels = Image.new('RGB',(24,18),(11,55,99))
        for x in range(24):
            for y in range(18):
                if y > 5+abs(x-9):
                    pixels.putpixel((x,y),(89,168,120))
        pixels.save(raw,'PNG')
        doc['ppt/media/probe.png'] = raw.getvalue()
        doc[n.CT] = doc[n.CT].replace(b'</Types>',b'<Default Extension="png" ContentType="image/png"/></Types>')
        edge = f'<Relationship Id="rPic" Type="{n.REL}/image" Target="../media/probe.png"/>'.encode()
        path = n.rels(SLIDE)
        doc[path] = doc[path].replace(b'</Relationships>',edge+b'</Relationships>')
        pic = (b'<p:pic><p:nvPicPr><p:cNvPr id="41" name="Probe"/>'
               b'<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/>'
               b'</p:nvPicPr><p:blipFill><a:blip r:embed="rPic"/><a:stretch><a:fillRect/>'
               b'</a:stretch></p:blipFill><p:spPr><a:xfrm><a:off x="0" y="0"/>'
               b'<a:ext cx="7562088" cy="5669280"/></a:xfrm>'
               b'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
    if mode == 'photo':
        frame = b''
    doc[SLIDE] = doc[SLIDE].replace(SHAPE, frame+pic if mode=='reverse' else pic+frame)
    return doc


def expected():
    cards = {}
    for k,v in pinned(inputs()).items():
        if a2821.PINS[k][0]=='PPTX':
            with ZipFile(BytesIO(v)) as z:
                cards[k]=a2821.Package(z).card(k[:8])
    if a2821.digest(cards) != a2821.PIN:
        raise ValueError('scorecard changed')
    first = next(v['slides'][0] for k,v in cards.items() if k.startswith('af4dfc3a'))
    pic, = [i for i in first['items'] if i['kind']=='pic']
    table, = [i['cells'] for i in first['items'] if 'cells' in i]
    yield [v/9525 for v in pic['box']], None
    for r,row in enumerate(table):
        for c,item in enumerate(row):
            if (r,c) in ((0,2),(2,0),(3,2)):
                if item['text'] != a2821.digest([]):
                    raise ValueError('unexpected continuation payload')
                continue
            x,y,w,h = item['box']
            if (r,c) in ((0,1),(3,1)):
                w += row[c+1]['box'][2]
            if (r,c)==(1,0):
                h += table[r+1][c]['box'][3]
            yield [v/9525 for v in (x,y,w,h)],item['text']


class Pair(unittest.TestCase):
    def read(self, mode):
        result = n.read(pair(mode),[])
        self.assertEqual(result['status'],'strict',str(result)[:120])
        return result['pages'][0]['items']

    def test_original_grid(self):
        items = self.read('both')
        self.assertEqual(len(items),10)
        for item,(box,text) in zip(items,expected(),strict=True):
            for a,b in zip(item['rect'],box,strict=True):
                self.assertLess(abs(a-b),.01)
            if text is None:
                self.assertTrue(item['image'])
            else:
                self.assertEqual(a2821.digest([[item['text']]]),text)
                self.assertEqual(item['cellBorderEmu'],6350)
                self.assertEqual(item['cellBorder'],'B8AFA0')
        def key(items):
            return [(i['rect'],i['text'],bool(i['image']),i.get('fill')) for i in items]
        photo,table = self.read('photo'),self.read('table')
        self.assertEqual(key(items),key(photo+table))
        self.assertEqual(key(self.read('reverse')),key(table+photo))

    def test_overlap(self):
        for variant in ('both','reverse'):
            doc=q.edit(pair(variant),SLIDE,'y="7223760"','y="914400"')
            result=n.read(doc,[])
            self.assertEqual((result['stage'],result['pages']),('Layout',[]))
            self.assertEqual(result['status'],'unsupported')

    def test_reject(self):
        for token,change in [
            ('id="41"','id="2"'), ('r:embed="rPic"','r:embed="other"'),
            ('w="6350"','w="9525"'), ('w="6350"','w="6351"'),
            ('gridSpan="2"','gridSpan="3"'), ('rowSpan="2"','rowSpan="5"'),
            ('rowSpan="2"','rowSpan="2" gridSpan="2"'),
            ('hMerge="1"','vMerge="1"'), ('vMerge="1"','vMerge="0"'),
            ('<a:tc hMerge="1">','<a:tc hMerge="1"><a:txBody/>'),
            ('<a:tc vMerge="1">','<a:tc>'),
            ('<a:tcPr/>','<a:tcPr><a:extLst/></a:tcPr>'),
            ('<a:tc hMerge="1"><a:tcPr/></a:tc>',''),
            ('/2006/table','/2006/chart'),
        ]:
            with self.subTest(old=token,new=change):
                doc=q.edit(pair(), SLIDE,token,change)
                for mode in ([],['--compatible']):
                    result=n.read(doc,mode)
                    self.assertIn(result['status'],('invalid','unsupported'))
                    self.assertNotIn('pages',result)

    def test_hidden_table(self):
        doc=q.edit(pair(),SLIDE,'<p:cNvPr id="2"','<p:cNvPr hidden="1" id="2"')
        items=n.read(doc,[])['pages'][0]['items']
        self.assertEqual(len(items),1)
        self.assertTrue(items[0]['image'])


if __name__ == '__main__':
    unittest.main()
