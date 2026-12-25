"""CT-358. DrawingML roundRect with a separate foreground label."""
import unittest
from a2813 import n, q, SLIDE, deck_guard


def card(adj=4688, rect=(100, 80, 400, 155), opacity=None):
    doc = deck_guard('roundRect', opacity, rect)
    if adj is not None:
        doc = q.edit(doc, SLIDE, '<a:avLst/>',
                     f'<a:avLst><a:gd name="adj" fmla="val {adj}"/></a:avLst>')
    return doc


def outlined(color='000000', dash='solid', width=12700, rect=(100, 80, 400, 155), shadow=False):
    style = (f'<a:ln w="{width}"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
             f'<a:prstDash val="{dash}"/></a:ln>')
    if shadow:
        style += ('<a:effectLst><a:outerShdw sx="100000" sy="100000" kx="0" ky="0" algn="bl" '
                  'rotWithShape="0" blurRad="76200" dist="38100" dir="5400000">'
                  '<a:srgbClr val="000000"><a:alpha val="15000"/></a:srgbClr>'
                  '</a:outerShdw></a:effectLst>')
    return q.edit(card(rect=rect), SLIDE, '<a:ln/>', style)


class Cards(unittest.TestCase):
    def test_solid(self):
        for doc in (card(), outlined(), outlined(shadow=True), card(None, (100, 125, 400, 150)), card(0)):
            result = n.read(doc, [])
            self.assertEqual(result['status'], 'strict')
            bg, label = result['pages'][0]['items']
            self.assertEqual((bg['preset']['kind'], label['text']), ('roundRect', 'guard'))

    def test_guard(self):
        for doc in (card(50000, (100, 50, 125, 60)), card(opacity=50000),
                    outlined('001122'), outlined(dash='dash'), outlined(width=20 * 9525),
                    outlined(rect=(100, 455, 180, 60), shadow=True),
                    q.edit(card(), SLIDE, 'FFFFFF', '000000')):
            for mode in ([], ['--compatible']):
                result = n.read(doc, mode)
                self.assertEqual(result['status'], 'unsupported')
                self.assertFalse(result.get('pages'))
                self.assertNotIn('guard', str(result))


if __name__ == '__main__':
    unittest.main()
