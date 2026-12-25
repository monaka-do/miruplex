"""A28-25. Original diagnostics and small synthetic JPEG controls."""
from io import BytesIO
import re
import unittest
from PIL import Image
from a28 import pictures, scan, q, n, PIC, pinned, inputs

KEY = 'P-JPG-MIME-01/1.0'
PATH = 'ppt/media/image-1-1.jpg'


def jpeg(width=16, height=12):
    out = BytesIO()
    Image.new('RGB',(width,height),(15,45,90)).save(out,format='JPEG')
    return out.getvalue()


def sample(alias=True,count=1):
    # Replace the picture on a single slide by its checked JPEG counterpart.
    source = pictures()
    doc = n.deck(1, False)
    slide = n.slide(1)
    pic, = re.findall(b'<p:pic>.*?</p:pic>',source[PIC],re.S)
    pic=pic.replace(b'10058400',b'914400')
    pics=[]
    links=[]
    for i in range(count):
        rid=f'rPic{i}'
        pics.append(pic.replace(b'id="41"', f'id="{41+i}"'.encode()).replace(b'rPic',rid.encode()))
        links.append(f'<Relationship Id="{rid}" Type="{n.REL}/image" Target="../media/image-1-1.jpg"/>'.encode())
    doc[slide]=re.sub(b'<p:sp>.*?</p:spTree>',b''.join(pics)+b'</p:spTree>',doc[slide],flags=re.S)
    doc[n.rels(slide)]=doc[n.rels(slide)].replace(b'</Relationships>',b''.join(links)+b'</Relationships>')
    typ='image/jpg' if alias else 'image/jpeg'
    doc[n.CT]=doc[n.CT].replace(b'</Types>',f'<Default Extension="jpg" ContentType="{typ}"/></Types>'.encode())
    doc[PATH]=jpeg()
    return doc


from a289 import duplicate, replace_second
def combined():
    doc = sample()
    slide = n.slide(1)
    shape, = re.findall(rb'<p:sp>.*?</p:sp>', replace_second(duplicate(), b'')[slide], re.S)
    shape = shape.replace(b'</a:rPr>',b'<a:hlinkClick r:id="link"/></a:rPr>')
    doc[slide] = doc[slide].replace(b'</p:spTree>',shape+b'</p:spTree>')
    edge = f'<Relationship Id="link" Type="{n.REL}/hyperlink" Target="https://example.invalid/PRIVATE_PATH" TargetMode="External"/>'.encode()
    doc[n.rels(slide)] = doc[n.rels(slide)].replace(b'</Relationships>',edge+b'</Relationships>')
    return doc


def with_table():
    from a2827 import pair, SLIDE
    doc = pair()
    del doc['ppt/media/probe.png']
    doc['ppt/media/probe.jpg'] = jpeg(24,18)
    doc[n.CT] = doc[n.CT].replace(b'Extension="png" ContentType="image/png"',
                                  b'Extension="jpg" ContentType="image/jpg"')
    path = n.rels(SLIDE)
    doc[path] = doc[path].replace(b'probe.png', b'probe.jpg')
    return doc


class Jpeg(unittest.TestCase):
    def test_merged_table(self):
        from a2827 import pair
        doc = with_table()
        self.assertEqual(n.read(doc, [])['status'], 'invalid')
        self.assertEqual(scan(q.package(doc), True)['warnings'], [KEY])
        expected = n.read(pair(), [])['pages'][0]['items']
        items = n.read(doc, ['--compatible'])['pages'][0]['items']
        self.assertEqual(len(items), 10)
        self.assertTrue(items[0]['image'])
        self.assertEqual(items[0]['rect'], expected[0]['rect'])
        self.assertEqual(items[1:], expected[1:])

    def test_combined(self):
        raw = q.package(combined())
        self.assertEqual(scan(raw, True)['warnings'], ['P-WEB-OFF-01/1.0', KEY])
        self.assertEqual(scan(raw)['load'], 'rejected')

    def test_single(self):
        doc=sample()
        self.assertEqual(n.read(doc,[])['status'],'invalid')
        result=n.read(doc,['--compatible'])
        self.assertEqual(result['status'],'compatible')
        self.assertEqual(result['compatibility']['rule'],KEY)
        self.assertEqual(len(result['pages'][0]['items']),1)
        self.assertEqual(n.read(sample(False),[])['status'],'strict')


    def test_findings(self):
        for alias, count in [(False,1),(False,4),(True,1),(True,4)]:
            doc=sample(alias,count)
            report=scan(q.package(doc),True)
            expected = (['jpg-mime'] if alias else []) + (['jpeg-target-reuse'] if count>1 else [])
            rows = report['findings']
            self.assertEqual([r['rule'] for r in rows],expected)
            self.assertTrue(all(r['stage']=='Opc' and r['errorPart']==list(doc).index(PATH)+1 for r in rows))
            if count>1:
                self.assertEqual(rows[-1]['relationships'],count)
                self.assertEqual(report['primary']['status'],'unsupported')
                self.assertEqual(report['warnings'],[])

    def test_charge_each_id(self):
        for alias in (True,False):
            doc=sample(alias,4)
            for width,reason in [(512,'unsupported'),(513,'limit')]:
                doc[PATH]=jpeg(width,512)
                report=scan(q.package(doc),True)
                self.assertEqual(report['primary']['status'],reason)
                self.assertEqual(report['fatal'],reason=='limit')
                self.assertEqual(report['warnings'],[])
                if reason=='limit':
                    self.assertEqual(report['primary']['part'],list(doc).index(PATH)+1)
            self.reject(q.edit(doc,n.rels(n.slide(1)),'Id="rPic3"','Id="rPic1"'),'Opc')
            self.reject(q.edit(doc,n.slide(1),'r:embed="rPic3"','r:embed="rPic0"'),'Structure')

    def reject(self,doc,stage):
        result=n.read(doc,['--compatible'])
        self.assertEqual(result['stage'],stage)
        self.assertFalse(result.get('pages'))
        self.assertNotIn('compatibility',result)
        self.assertNotIn(KEY,scan(q.package(doc),True)['warnings'])

    def test_spoof(self):
        doc=sample()
        for b in [jpeg()[:-1],jpeg()[:-6]+jpeg()[-2:],jpeg()+b'x',b'not a jpeg',jpeg(1600,1200),
                  pictures()['ppt/media/image-1-1.png']]:
            self.reject({**doc, PATH:b},'Structure')
        self.reject(q.edit(doc,n.CT,'image/jpg','image/JPG'),'Opc')
        self.reject(q.edit(doc,n.CT,'</Types>',
                '<Override PartName="/ppt/media/image-1-1.jpg" ContentType="image/jpeg"/></Types>'),'Opc')
        self.reject(q.edit(doc,n.slide(1),'r:embed="rPic0"','r:embed="missing"'),'Structure')

    def test_original(self):
        raw=next(v for k,v in pinned(inputs()).items() if k.startswith('af4dfc3a'))
        from measure_stops import observe
        from load_summary import OFFICE
        row = observe(OFFICE, raw, 'compatible')
        self.assertEqual((row['part'],row['byte'],row['element'],row['position_note']),
                         (29,0,None,'binary-media'))
        self.assertEqual(scan(raw)['primary']['rule'],'override-without-part')
        report=scan(raw,True)
        self.assertEqual([(v['a0'],v['part'],v['errorPart']) for v in report['findings']],
                         [('U03',1,29),('U03',1,30),('U04',17,30)])
        self.assertEqual(report['findings'][-1]['relationships'],4)
        self.assertEqual(report['warnings'],['P-MASTER-OVERRIDE-01/1.0'])
        self.assertEqual(report['primary']['part'],29)
        self.assertEqual(report['primary']['status'],'limit')
        self.assertTrue(report['fatal'])
        corrected=q.edit(q.parts(raw),n.CT,'image/jpg','image/jpeg')
        control=scan(q.package(corrected),True)
        self.assertEqual(control['findings'],report['findings'][2:])
        self.assertEqual(control['primary'],report['primary'])


if __name__ == '__main__':
    unittest.main()
