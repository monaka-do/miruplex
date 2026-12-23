"""A6: one internal picture, three owners. Use only synthetic A3 and P1/X1 inputs."""
import json
import subprocess
import unittest
from functools import lru_cache

from formats import BIN, ROOT, run, trials, unpack
from images import controls, distinct, document, pictures, rejections
from rich import pack

R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
XDR = 'http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing'
CT = '[Content_Types].xml'


@lru_cache
def bases():
    result = {'word': distinct(controls()[0]['quarter/sample.docx'][0])}
    for key, data, _, _ in trials():
        if key == 'P1/Transitional/base':
            result['pptx'] = data
        if key == 'X1/Transitional/sparse':
            result['excel'] = data
    return result


def rels(body):
    return (f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{body}</Relationships>').encode()


def package(kind, ext, data):
    if kind == 'word':
        return document(bases()[kind], ext, data)
    files = unpack(bases()[kind])
    mime = 'jpeg' if ext == 'jpg' else ext
    files[CT] = files[CT].replace(b'</Types>', f'<Default Extension="{ext}" ContentType="image/{mime}"/></Types>'.encode())
    name = 'tile.'+ext
    files[name] = data
    link = f'<Relationship Id="img" Type="{R}/image" Target="/{name}"/>'
    p = 'p' if kind == 'pptx' else 'xdr'
    pic = (f'<{p}:pic><{p}:nvPicPr><{p}:cNvPr id="51" name="tile"/><{p}:cNvPicPr/>'
           + ('<p:nvPr/>' if p == 'p' else '') + f'</{p}:nvPicPr>'
           f'<{p}:blipFill><a:blip r:embed="img"/><a:stretch><a:fillRect/></a:stretch></{p}:blipFill>'
           f'<{p}:spPr><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></{p}:spPr></{p}:pic>')
    if kind == 'pptx':
        files['s1.xml'] = files['s1.xml'].replace(b'</p:spTree>', pic.encode()+b'</p:spTree>')
        path = '_rels/s1.xml.rels'
        files[path] = files[path].replace(b'</Relationships>', link.encode()+b'</Relationships>')
    else:
        files[CT] = files[CT].replace(b'</Types>', b'<Override PartName="/draw.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/></Types>')
        sheet = 'xl/worksheets/a.xml'
        files[sheet] = files[sheet].replace(b'</worksheet>', f'<drawing xmlns:r="{R}" r:id="draw"/></worksheet>'.encode())
        files['xl/worksheets/_rels/a.xml.rels'] = rels(f'<Relationship Id="draw" Type="{R}/drawing" Target="/draw.xml"/>')
        files['_rels/draw.xml.rels'] = rels(link)
        files['draw.xml'] = (f'<xdr:wsDr xmlns:xdr="{XDR}" xmlns:a="{A}" xmlns:r="{R}">'
                             '<xdr:absoluteAnchor><xdr:pos x="0" y="0"/><xdr:ext cx="914400" cy="304800"/>'
                             f'{pic}<xdr:clientData/></xdr:absoluteAnchor></xdr:wsDr>').encode()
    return pack(files)


def invoke(data, *args):
    return json.loads(subprocess.check_output([BIN, *args], input=data, timeout=15))


class Shared(unittest.TestCase):
    def test_support(self):
        table = invoke(b'', '--image-table')
        rows = {row['variant']:row for row in table}
        cases = list(pictures()) + list(rejections())[:2]
        self.assertEqual(len(rows), len(table))
        self.assertEqual(set(rows), {name for name, *_ in cases} | {'webp','unknown'})
        for name in ('webp','unknown'):
            row = rows[name]
            self.assertFalse(row['decode'])
            self.assertEqual(row['decision'], 'stop')
            for kind in bases():
                raw = package(kind, name, b'RIFF'+bytes(4)+b'WEBP')
                audit = invoke(raw, '--images')
                self.assertEqual((audit['decision'], audit['status']), ('stop', row['reason']))
                self.assertFalse(audit['images'])
        self.assertEqual(set(bases()), {'word','excel','pptx'})
        for name, ext, data, expected in cases:
            row = rows[name]
            drawable = name not in ('CMYK','I;16')
            self.assertTrue(row['validation'])
            self.assertEqual(row['decode'], drawable)
            self.assertEqual(row['decision'], 'drawable' if drawable else 'verified-unsupported')
            self.assertEqual(row['reason'], 'ok' if drawable else expected)
            for kind in bases():
                with self.subTest(variant=name, kind=kind):
                    raw = package(kind, ext, data)
                    files = unpack(raw)
                    path = ('word/media/image1.' if kind == 'word' else 'tile.')+ext
                    self.assertEqual(files[path], data)
                    part = list(files).index(path)+1
                    audit = invoke(raw, '--images')
                    self.assertIn(dict(row, part=part), audit['images'])
                    self.assertEqual(audit['decision'], row['decision'])
                    self.assertEqual(audit['placement'], row['placement'][kind])
                    if kind == 'word':
                        self.assertNotIn(list(files).index('docProps/thumbnail.jpeg')+1,
                                         [r['part'] for r in audit['images']])
                    self.assertEqual(row['placement'][kind], 'inline' if kind=='word' else 'unsupported')
                    result = run(raw)
                    status = ('strict' if kind=='word' else 'unsupported') if drawable else expected
                    self.assertEqual(result['status'], status)
                    self.assertEqual(audit['status'], status)
                    if kind != 'word':
                        self.assertEqual(audit['placement'], 'unsupported')
                    if status != 'strict':
                        self.assertNotIn('pages', result)
                    for mode in ('--trial', '--compatible'):
                        self.assertEqual(invoke(raw, mode), result)

    def test_damage(self):
        for label, ext, raw, reason in list(rejections())[2:]:
            with self.subTest(label=label):
                data = package('excel', ext, raw)
                self.assertEqual(run(data)['status'], reason)
                self.assertEqual(invoke(data, '--images')['decision'], 'stop')
        for label, ext, raw, _ in list(rejections())[:2]:
            for kind in bases():
                with self.subTest(label=label, kind=kind):
                    data = package(kind, ext, raw[:-5])
                    self.assertEqual(invoke(data,'--images')['decision'],'stop')
                    self.assertEqual(run(data), invoke(data,'--trial'))
                    self.assertEqual(run(data), invoke(data,'--compatible'))

    def test_late_corruption(self):
        files = unpack(package('word', *next(rejections())[1:3]))
        key = 'word/media/image2.png'
        files[key] = files[key][:-12]
        raw = pack(files)
        self.assertEqual(run(raw)['status'], 'invalid')
        self.assertEqual(invoke(raw, '--images')['decision'], 'stop')

    def test_reference(self):
        _, ext, data, _ = next(pictures())
        for kind, path, rels_path, end in [('pptx', 's1.xml', '_rels/s1.xml.rels', b'</p:sld>'),
                                          ('excel', 'draw.xml', '_rels/draw.xml.rels', b'</xdr:wsDr>')]:
            files = unpack(package(kind, ext, data))
            blip = b'<a:blip r:embed="img"/>'
            for member, changed in [
                (path,files[path].replace(blip,b'').replace(end,blip+end)),
                (path,files[path].replace(blip,b'<a:blip r:embed="missing"/>')),
                (path,files[path].replace(blip,b'<a:blip r:link="img"/>')),
                (rels_path,files[rels_path].replace(b'Id="img"',b'Id="img" TargetMode="External"')),
                (CT,files[CT].replace(b'image/png',b'image/jpeg')),
                ('tile.png',next(rejections())[2]),
                ('tile.png',b'RIFF'+bytes(4)+b'WEBP'),
            ]:
                self.assertNotEqual(changed, files[member])
                with self.subTest(kind=kind, member=member):
                    raw = pack({**files,member:changed})
                    self.assertEqual(invoke(raw,'--images')['decision'],'stop')
                    self.assertNotIn('load',run(raw))
        files = unpack(package('excel', ext, data))
        owner = 'xl/worksheets/_rels/a.xml.rels'
        files[owner] = rels(f'<Relationship Id="draw" Type="{R}/image" Target="/tile.png"/>')
        del files['draw.xml'], files['_rels/draw.xml.rels']
        files[CT] = files[CT].replace(b'<Override PartName="/draw.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>', b'')
        got = run(pack(files))
        self.assertEqual((got.get('stage'), got['status']), ('Opc', 'invalid'))
        raw = package('pptx', 'webp', b'RIFF'+bytes(4)+b'WEBP')
        self.assertEqual(invoke(raw,'--images')['decision'],'stop')
        self.assertEqual(run(raw)['stage'],'Zip')

    def test_unverified_metadata(self):
        import zlib
        from struct import pack as number
        for name, ext, raw, _ in list(rejections())[:2]:
            if ext == 'png':
                payload = b'gAMA'
                bad = raw[:33]+number('>I',0)+payload+number('>I',zlib.crc32(payload))+raw[33:]
            else:
                bad = raw[:2]+b'\xff\xe1\x00\x05bad'+raw[2:]
            with self.subTest(name=name):
                self.assertEqual(run(package('excel', ext, bad))['status'], 'unsupported')

    def test_chart_diagnostics(self):
        # CT-256: placement cannot mask an earlier structural error.
        from formats import digest
        compare = {'3345584595','fc79017837'}
        found = set()
        for data, _ in controls()[0].values():
            key = digest(data)[:10]
            if key in compare:
                found.add(key)
                got = run(data)
                self.assertEqual((got['stage'], got['status'], got['part']),
                                 ('Structure', 'invalid', 8))
                self.assertEqual(invoke(data, '--images')['decision'], 'stop')
        self.assertEqual(found, compare)
        path, = (ROOT/'tests/fixtures/office-testset').glob('xlsx-04_*.xlsx')
        data = path.read_bytes()
        self.assertEqual(digest(data), '28e617cdca7170d2d2ca08d233ac06e0be5e7481e8e39b45437e66456369a021')
        result = run(data)
        # A17-2 §§18.3.1.36, 20.5.2.33. The drawing now binds both
        # charts. The XML budget must stop chart1 before any projection.
        self.assertEqual(result, dict(stage='Xml', status='limit', part=7, byte=106344))
        self.assertEqual(invoke(data, '--images'),
                         dict(decision='stop', status='limit', images=[], placement=None))

    def test_unused(self):
        _, ext, data, _ = next(pictures())
        files = unpack(package('pptx', ext, data))
        xml = files['s1.xml']
        files['s1.xml'] = xml[:xml.index(b'<p:pic>')] + xml[xml.index(b'</p:pic>')+8:]
        unused = pack(files)
        result = run(unused)
        self.assertEqual((result.get('stage'),result['status']), ('Structure','unsupported'))
        self.assertEqual(invoke(unused,'--images')['decision'],'stop')
        self.assertEqual(invoke(unused,'--trial'),result)
        files['s1.xml'] = xml.replace(b'r:embed="img"', b'r:embed="missing"')
        self.assertEqual(run(pack(files))['status'], 'invalid')

    def test_cut(self):
        for label, ext, raw, _ in list(rejections())[:2]:
            for kind in bases():
                with self.subTest(label=label, kind=kind):
                    result = run(package(kind, ext, raw[:-5]))
                    self.assertEqual((result.get('stage'), result['status']), ('Structure', 'invalid'))

    def test_unsupported(self):
        for label, ext, raw, reason in list(rejections())[:2]:
            for kind in bases():
                with self.subTest(label=label, kind=kind):
                    self.assertEqual(run(package(kind, ext, raw))['status'], reason)


if __name__ == '__main__':
    unittest.main()
