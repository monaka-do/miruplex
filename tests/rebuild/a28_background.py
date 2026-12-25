"""A28-28. A slide-local PNG background, with no overlying shapes."""
import re
import struct
import unittest
import zlib

import a28

n, q = a28.n, a28.q
PIC = a28.PIC
MEDIA = 'ppt/media/image-1-1.png'
BG = (b'<p:bg><p:bgPr><a:blipFill dpi="0" rotWithShape="1">'
      b'<a:blip r:embed="rPic"><a:lum/></a:blip><a:srcRect/>'
      b'<a:stretch><a:fillRect/></a:stretch></a:blipFill>'
      b'<a:effectLst/></p:bgPr></p:bg>')


def png():
    def chunk(tag, data):
        return struct.pack('>I', len(data))+tag+data+struct.pack('>I', zlib.crc32(tag+data))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR', struct.pack('>IIBBBBB', 2,1,8,2,0,0,0))
            +chunk(b'IDAT', zlib.compress(b'\0\xff\0\0\0\0\xff'))+chunk(b'IEND', b''))


def sample():
    doc = a28.pictures()
    for part in (q.L, q.M):
        doc[part] = re.sub(rb'<p:sp>.*?</p:sp>', lambda m: b" "*len(m[0]), doc[part], flags=re.S)
    doc[PIC] = re.sub(rb'<p:pic>.*?</p:pic>', b'', doc[PIC], flags=re.S).replace(
        b'<p:spTree>', BG+b'<p:spTree>', 1)
    doc[MEDIA] = png()
    return doc


class Background(unittest.TestCase):
    def test_single_slide_background(self):
        doc = sample()
        result = n.read(doc, ['--compatible'])
        self.assertEqual(result.get('load'), 'compatible', result.get('status'))
        self.assertEqual(result['compatibility']['rule'], a28.AXIS)
        first, second = result['pages']
        self.assertEqual(first, n.read(a28.pictures(), ['--compatible'])['pages'][0])
        self.assertEqual(second['size'], [1280.,720.])
        item, = second['items']
        self.assertEqual(item['rect'], [0.,0.,1280.,720.])
        self.assertEqual(item['image'], list(doc).index(MEDIA)+1)
        self.assertEqual(item['sources'], [list(doc).index(k)+1 for k in (PIC, MEDIA)])
        self.assertEqual(item['text'], '')

    def test_strict_reuse(self):
        doc = sample()
        doc[a28.BAR] = a28.control()[a28.BAR]
        self.assertEqual(n.read(doc, [])['load'], 'strict')
        doc[a28.SLIDE] = doc[PIC]
        doc[n.rels(a28.SLIDE)] = doc[n.rels(PIC)]
        doc = {k:v for k,v in doc.items() if not k.startswith(('ppt/charts/', 'ppt/embeddings/'))}
        doc[n.CT] = re.sub(rb'<[^<]*(?:chart|xlsx)[^<]*>', b'', doc[n.CT])
        result = n.read(doc, [])
        self.assertEqual(result['load'], 'strict')
        self.assertEqual([page['items'][0]['image'] for page in result['pages']],
                         [list(doc).index(MEDIA)+1]*2)

    def test_no_hidden_pixels_or_metadata(self):
        from PIL import Image, PngImagePlugin
        from io import BytesIO
        doc = sample()
        for mode in ('RGB','RGBA'):
            buf = BytesIO()
            info = PngImagePlugin.PngInfo()
            if mode == 'RGB':
                info.add_text('tag', 'hidden')
            Image.new(mode, (2,1)).save(buf, 'PNG', pnginfo=info)
            self.rejected({**doc, MEDIA:buf.getvalue()})

    def test_original_and_small_copy(self):
        from a2828_admission import diagnostic
        raw, = [v for h,v in a28.pinned(a28.inputs()).items() if h.startswith('8042790f')]
        for ids, stop in [([], (33,0,'limit')), ([33], (34,0,'limit')),
                          ([34], (33,0,'limit')), ([33,34], (13,480,'unsupported'))]:
            with self.subTest(ids=ids):
                result = a28.scan(diagnostic(raw,ids,True) if ids else raw, True)
                self.assertEqual(result['load'], 'rejected')
                issue, = result['issues']
                self.assertEqual(issue['stage'], 'Structure')
                self.assertEqual((issue['part'],issue['byte'],issue['status']), stop)

    def rejected(self, doc):
        result = n.read(doc, ['--compatible'])
        self.assertIn(result['status'], ('invalid','unsupported','forbidden','limit'))
        self.assertFalse(result.get('pages'))

    def test_closed_profile(self):
        doc = sample()
        for before, after in [
            (b' r:embed="rPic"', b''),
            (b'r:embed="rPic"', b'r:embed="missing"'),
            (b'r:embed="rPic"', b'r:embed="rId1"'),
            (b'r:embed="rPic"', b'r:link="rPic"'),
            (b'<a:stretch><a:fillRect/></a:stretch>', b'<a:tile/>'),
            (b'<a:srcRect/>', b'<a:srcRect l="1000"/>'),
            (b'<a:fillRect/>', b'<a:fillRect t="1000"/>'),
            (b'<a:lum/>', b'<a:lum bright="50000"/>'),
            (b'<a:lum/>', b'<a:alphaModFix amt="50000"/>'),
            (b'<a:effectLst/>', b'<a:effectLst><a:blur rad="9525"/></a:effectLst>'),
            (b'<a:lum/>', b'<a:lum/><a:lum/>'),
            (BG, BG+BG),
            (b'<p:sld ', b'<p:sld show="0" '),
        ]:
            with self.subTest(token=after[:60]):
                self.assertIn(before, doc[PIC])
                self.rejected({**doc, PIC:doc[PIC].replace(before,after,1)})

    def test_relationship_and_bytes(self):
        doc = sample()
        owner, other = n.rels(PIC), n.rels(a28.SLIDE)
        edge = re.search(rb'<Relationship Id="rPic"[^>]+/>', doc[owner])[0]
        wrong = doc[other].replace(b'</Relationships>',edge+b'</Relationships>')
        detached = doc[owner].replace(edge,b'')
        self.rejected({**doc,owner:detached})
        self.rejected({**doc,owner:detached,other:wrong})
        external = edge.replace(b'Target="../media/image-1-1.png"',
                                b'TargetMode="External" Target="https://invalid.example/x.png"')
        self.assertNotEqual(edge, external)
        self.rejected({**doc,owner:doc[owner].replace(edge,external)})
        self.rejected({**doc,MEDIA:png()[:-8]})
        self.rejected({**doc,MEDIA:png()[:-1]+bytes([png()[-1]^1])})
        self.rejected({k:v for k,v in doc.items() if k!=MEDIA})

    def test_no_unverified_overlay(self):
        doc = sample()
        shape = (b'<p:sp><p:nvSpPr><p:cNvPr id="42" name="cover"/><p:cNvSpPr/>'
                 b'<p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="0" y="0"/>'
                 b'<a:ext cx="914400" cy="914400"/></a:xfrm><a:prstGeom prst="rect">'
                 b'<a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="000000"/>'
                 b'</a:solidFill></p:spPr></p:sp>')
        for part in (PIC, q.L, q.M):
            with self.subTest(owner=part):
                self.assertIn(b'</p:spTree>',doc[part])
                self.rejected({**doc,part:doc[part].replace(b'</p:spTree>',shape+b'</p:spTree>',1)})
        pic = re.search(rb'<p:pic>.*?</p:pic>', a28.pictures()[PIC],re.S)[0]
        self.rejected({**doc,PIC:doc[PIC].replace(b'</p:spTree>',pic+b'</p:spTree>')})


if __name__ == '__main__':
    unittest.main()
