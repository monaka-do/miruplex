"""A24. ISO/IEC 29500-1 20.5.2.33. Cell markers are zero-based; offsets are EMU."""
import unittest

from a17_2 import DRAW, SHEET, invoke, parts, zip_parts
from load_summary import OFFICE


def grid(fmt='', rows='', columns=''):
    p = parts('line')
    if fmt:
        fmt = '<sheetFormatPr ' + fmt + '/>'
    if columns:
        columns = '<cols>' + columns + '</cols>'
    p[SHEET] = p[SHEET].replace('<sheetData>', fmt + columns + '<sheetData>')
    if rows:
        p[SHEET] = p[SHEET].replace('<row r="1">', '<row r="1" '+ rows +'>')
    return p


class Anchors(unittest.TestCase):
    def test_markers(self):
        for p, rect, cell in [
            (grid(), [84,50,400,240], [80,24]),
            (grid('defaultRowHeight="12"'), [65,34,305,160], [61,16]),
            (grid(rows='ht="30"'), [84,66,400,240], [80,40]),
            (grid(columns='<col min="1" max="3" width="10"/>'), [74,50,380,240], [70,24]),
            (grid('defaultRowHeight="15" baseColWidth="10"', 'ht="30" customHeight="1"',
                  '<col min="2" max="3" width="10"/>'), [79,62,365,200], [75,40]),
        ]:
            for flag in (None,'--compatible'):
                with self.subTest(rect=rect, flag=flag):
                    doc=invoke(OFFICE,zip_parts(p),flag)
                    self.assertEqual(doc['status'],'strict')
                    value, chart=doc['pages'][0]['items']
                    self.assertEqual(value['text'],'7')
                    self.assertEqual(value['rect'],[0,0,*cell])
                    self.assertEqual(chart['rect'],rect)
                    self.assertEqual(chart['chart'][0],'line')
                    self.assertEqual(chart['origin']['anchor'][1],p[DRAW].index('<xdr:twoCellAnchor>'))

    def test_refuse(self):
        covered=grid('defaultRowHeight="15"')
        covered[DRAW]=covered[DRAW].replace('<xdr:col>1<','<xdr:col>0<').replace('<xdr:row>2<','<xdr:row>0<')
        for p in [covered, grid('defaultRowHeight="0"'), grid(rows='hidden="1"'),
                  grid(rows='ht="0"'), grid(columns='<col min="1" max="3" hidden="1"/>'),
                  grid(columns='<col min="3" max="3" width="0"/>'),
                  grid(columns='<col min="1" max="6" width="255"/>'),
                  grid('defaultRowHeight="409"'), grid(rows='ht="NaN"')]:
            for flag in (None,'--compatible'):
                with self.subTest(flag=flag):
                    doc=invoke(OFFICE,zip_parts(p),flag)
                    self.assertNotIn('pages',doc)


if __name__ == '__main__':
    unittest.main()
