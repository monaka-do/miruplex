"""A28-9. CT_TextParagraph §21.1.2.2.6/7, one explicit Transitional exception."""
import re
import unittest

from a21 import ORDER, inverse
from a28 import PIC, SLIDE, inputs, n, pinned, q, scan

RULE = 'P-DUP-PPR-01/1.0'
PPR = b'<a:pPr algn="ctr" indent="0" marL="0"><a:buNone/></a:pPr>'


def duplicate(*, mixed=False, notes=False):
    """Use a single text box from the synthetic second slide, with test-only labels."""
    source = q.parts(next(v for h, v in pinned(inputs()).items() if h.startswith('6875b104')))
    boxes = [s for s in re.findall(rb'<p:sp>.*?</p:sp>', source[PIC], re.S) if s.count(PPR) == 2]
    assert len(boxes) == 3
    labels = iter((b'A', b'B'))
    box, count = re.subn(rb'<a:t>.*?</a:t>', lambda _: b'<a:t>'+next(labels)+b'</a:t>', boxes[0])
    assert count == 2
    if not mixed:
        first, second = re.findall(rb'<a:rPr .*?</a:rPr>', box)
        box = box.replace(second, first)
    doc = n.deck(1, notes)
    doc[q.P] = doc[q.P].replace(b'9144000', b'12192000').replace(b'screen4x3', b'screen16x9')
    doc[SLIDE] = re.sub(rb'<p:sp>.*?</p:spTree>', box+b'</p:spTree>', doc[SLIDE], flags=re.S)
    return doc


def replace_second(doc, replacement):
    before, marker, after = doc[SLIDE].rpartition(PPR)
    assert marker and PPR in before
    return {**doc, SLIDE:before+replacement+after}


class DuplicateParagraph(unittest.TestCase):
    def test_explicit_only(self):
        doc = duplicate()
        normalized = replace_second(doc, b'')
        raw = q.package(doc)
        control = n.read(normalized, [])
        self.assertEqual(control['status'], 'strict')
        strict = n.read(doc, [])
        self.assertEqual(strict['stage'], 'Structure')
        self.assertEqual(strict['byte'], doc[SLIDE].rindex(PPR))
        self.assertEqual(n.read(doc, ['--trial']), strict)
        self.assertEqual(scan(raw)['warnings'], [])
        result = n.read(doc, ['--compatible'])
        self.assertEqual(result.get('load'), 'compatible', str(result)[:150])
        from load_summary import diagnostic
        self.assertEqual(diagnostic(result, True), ("Read", "compatible", None))
        self.assertEqual(result['pages'], control['pages'])
        self.assertEqual(n.read(normalized, ['--compatible'])['load'], 'strict')
        self.assertEqual(result['compatibility']['rule'], RULE)
        self.assertEqual(result['compatibility']['original'], strict)
        self.assertEqual(result['compatibility']['changes'], [[strict['part'], strict['byte']]])
        self.assertTrue(result['compatibility']['notice'])
        self.assertEqual(scan(raw, True)['warnings'], [RULE])
        self.assertEqual(q.package(doc), raw)
        page, = result['pages']
        item, = page['items']
        self.assertEqual((item['text'], item['align'], item['bold'], item['px'], item['ink']),
                         ('AB', 1, True, 96, 'C0504D'))
        for name, attr in [('align', b'algn='), ('size', b'sz='), ('bold', b'b="1"'),
                           ('ink', b'val="accent2"')]:
            self.assertEqual(item['origin'][name], [page['part'], doc[SLIDE].index(attr), True])

    def test_three_shapes(self):
        doc = duplicate()
        box = re.search(rb'<p:sp>.*?</p:sp>', doc[SLIDE])[0]
        shapes = b''.join(box.replace(b'id="4"', f'id="{4+i}"'.encode())
                          .replace(b'x="731520"', f'x="{731520+3749040*i}"'.encode())
                          for i in range(3))
        doc[SLIDE] = doc[SLIDE].replace(box, shapes)
        result = n.read(doc, ['--compatible'])
        page, = result['pages']
        positions = [m.start() for m in re.finditer(PPR, doc[SLIDE])]
        self.assertEqual(len(positions), 6)
        self.assertEqual(result['compatibility']['changes'], [[page['part'], p] for p in positions[1::2]])
        self.assertEqual([item['rect'][0] for item in page['items']], [76.8, 470.4, 864])
        self.assertEqual([item['origin']['align'] for item in page['items']],
                         [[page['part'], p+len(b'<a:pPr '), True] for p in positions[::2]])

    def test_existing_notice(self):
        doc = inverse(duplicate(notes=True))
        ref = n.read(replace_second(doc, b''), ['--compatible'])
        result = n.read(doc, ['--compatible'])
        self.assertEqual(result.get('load'), 'compatible')
        self.assertEqual(result['pages'], ref['pages'])
        detail = result['compatibility']
        self.assertEqual(detail['rule'], ORDER)
        self.assertIn(ref['compatibility']['notice'], detail['notice'])
        extra, = detail['additional']
        self.assertEqual(extra['rule'], RULE)
        self.assertIn(extra['notice'], detail['notice'])
        self.assertEqual(scan(q.package(doc), True)['warnings'], [ORDER, RULE])

    def test_reject_near_misses(self):
        doc = duplicate()
        slide = doc[SLIDE]
        a, b = re.findall(rb'<a:r>.*?</a:r>', slide)
        mc = (b'<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
              b'xmlns:z="urn:unknown"><mc:Choice Requires="z"><a:br/></mc:Choice>'
              b'<mc:Fallback/></mc:AlternateContent>')
        for bad in [
                PPR.replace(b'"ctr"', b'"r"'), PPR.replace(b'"0"', b'"1"', 1),
                PPR.replace(b'algn=', b'lvl="0" algn='), PPR.replace(b'<a:buNone/>', b''),
                PPR.replace(b'<a:buNone/>', b'<a:buNone/><a:buNone/>'),
                PPR.replace(b'<a:buNone/>', b'<a:buNone hidden="1"/>'),
                PPR + PPR, b'<a:br/>'+PPR, mc+PPR]:
            with self.subTest(replacement=bad):
                self.reject(replace_second(doc, bad))
        for before, after in [
                (PPR+a+PPR+b, PPR+PPR+a+b), (PPR+a+PPR+b, PPR+a+b+PPR),
                (PPR+a+PPR+b, a+PPR+b), (PPR+a+PPR+b, PPR+a+PPR+b+b),
                (b'<p:sld ', b'<p:sld show="0" '), (b'<p:cNvPr id="4"', b'<p:cNvPr hidden="1" id="4"'),
                (b'<p:cNvPr id="1"', b'<p:cNvPr hidden="1" id="1"'),
                (b'txBox="1"', b'txBox="0"'), (b'</p:txBody>', b'<a:p/></p:txBody>'),
                (b'indent="0"', b'indent="1"'), (b'algn="ctr"', b'algn="r"')]:
            with self.subTest(change=after):
                self.assertIn(before, slide)
                self.reject({**doc, SLIDE:slide.replace(before, after)})

    def reject(self, doc):
        result = n.read(doc, ['--compatible'])
        self.assertNotIn('pages', result)
        self.assertNotIn(RULE, scan(q.package(doc), True)['warnings'])

    def test_mixed_runs_keep_style_and_repair(self):
        doc = duplicate(mixed=True)
        normalized = replace_second(doc, b'')
        strict = n.read(doc, [])
        self.assertEqual((strict['stage'],strict['byte']),('Structure',doc[SLIDE].rindex(PPR)))
        result = n.read(doc, ['--compatible'])
        self.assertEqual(result['load'], 'compatible')
        self.assertEqual(result['compatibility']['rule'], RULE)
        self.assertEqual(result['compatibility']['original'], strict)
        repaired = result['pages'][0]['items'][0]
        clean = n.read(normalized, [])['pages'][0]['items'][0]
        self.assertEqual(repaired['text'], 'AB')
        self.assertEqual(repaired['runs'], [1,96,True,False,'C0504D','none',2,2000/75,False,False,'1F497D','none'])
        for key in ('text','runs','rect'):
            self.assertEqual(repaired[key], clean[key])


if __name__ == '__main__':
    unittest.main()
