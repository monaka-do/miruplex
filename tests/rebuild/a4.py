"""A4 – ISO/IEC 29500-2:2021 §§7.2.3.2.1, 7.2.3.5. Synthetic inputs only."""
import unittest
from zipfile import ZipFile

from formats import ROOT, run, trials, unpack
from rich import pack

CT = '[Content_Types].xml'


def default(ext, mime):
    return f'<Default Extension="{ext}" ContentType="{mime}"/>'.encode()


def append(files, row):
    assert files[CT].count(b'</Types>') == 1
    return {**files, CT: files[CT].replace(b'</Types>', row+b'</Types>')}


class Manifest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ZipFile(ROOT/'tests/fixtures/office-fix/fixtures.zip') as archive:
            cls.xlsx = unpack(archive.read('sample.xlsx'))

    def unchanged(self, files, changed):
        control = run(pack(files))
        self.assertEqual(control['status'], 'strict')
        got = run(pack(changed))
        self.assertEqual(got.get('load'), 'strict', (got.get('stage'), got['status']))
        # The native witness compares Book::parts() with each original ZIP member
        # including the entire [Content_Types].xml before setting retained.
        self.assertTrue(got['retained'])
        self.assertEqual(got, control)

    def test_ct_224(self):
        for ext, mime in [('jpg', 'image/jpeg'), ('jpeg', 'image/jpeg'), ('zpq', 'application/x-test')]:
            with self.subTest(ext=ext):
                self.unchanged(self.xlsx, append(self.xlsx, default(ext, mime)))

    def test_ct_225(self):
        old = b'/xl/workbook.xml'
        self.assertEqual(self.xlsx[CT].count(old), 1)
        self.unchanged(self.xlsx, {**self.xlsx, CT: self.xlsx[CT].replace(old, old.upper())})

    def test_formats(self):
        seen = set()
        for key, data, _, _ in trials():
            group, profile, case = key.split('/')
            if (group, case) not in [('D1', 'space'), ('X1', 'sparse'), ('P1', 'base')]:
                continue
            seen.add((group, profile))
            files = unpack(data)
            for ext, mime in [('webp', 'image/webp'), ('Zpq', 'application/vnd.demo+binary')]:
                with self.subTest(key=key, ext=ext):
                    row = default(ext, mime)
                    self.unchanged(files, append(files, row))
        self.assertEqual(len(seen), 6)

    def test_unused_jpg_and_missing_mapping(self):
        # An absent jpg maps no data. It is not an alias for image/jpeg.
        self.unchanged(self.xlsx, append(self.xlsx, default('jpg', 'image/jpg')))
        xml = self.xlsx[CT]
        mapping = default('rels', 'application/vnd.openxmlformats-package.relationships+xml')
        self.assertIn(mapping, xml)
        got = run(pack({**self.xlsx, CT:xml.replace(mapping, b'')}))
        self.assertEqual((got.get('stage'), got['status']), ('Opc', 'invalid'))

    def test_rejections(self):
        xml = self.xlsx[CT]
        unknown = default('webp', 'image/webp')
        line = b'<Override PartName="/XL/WORKBOOK.XML" ContentType="application/xml"/>'
        for row in [
            unknown+default('WebP', 'image/webp'), unknown+unknown,
            default('XML', 'application/xml'), line, line.replace(b'WORKBOOK', b'MISSING'),
            line.replace(b'/XL/WORKBOOK.XML', b'xl/workbook.xml'),
            b'<Default Extension="webp"/>', b'<Override PartName="/xl/workbook.xml"/>',
            b'<Default Extension="zpq" ContentType="image/webp" Other=""/>',
            *[default(ext, 'image/webp') for ext in ('', '.webp', 'a.b', 'a/b', 'a b', 'a%ZZ')],
            *[default('zpq', t) for t in ('', 'image', 'image/', '/x', 'a/b/c', 'image/x y',
                                         'image/*', 'application/xml;', 'text/plain;bad')],
        ]:
            with self.subTest(row=row):
                self.assertEqual(run(pack(append(self.xlsx, row))).get('stage'), 'Opc')
        for path in ['unused.WebP', 'unused.webp', 'unused.xml']:
            with self.subTest(path=path):
                files = append(self.xlsx, unknown)
                self.assertNotIn('load', run(pack({**files, path:b'unreferenced'})))
        for new in [b'', b'not/a valid type', b'image/png', b'application/x-fake+xml']:
            with self.subTest(override=new):
                mime = b'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml'
                self.assertIn(mime, xml)
                self.assertEqual(run(pack({**self.xlsx, CT:xml.replace(mime,new)})).get('stage'), 'Opc')


if __name__ == '__main__':
    unittest.main()
