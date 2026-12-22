"""A10: mutation controls for the Word rule map; no external documents needed."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rebuild'))
import word_rules as wr


class WordRules(unittest.TestCase):
    def setUp(self):
        self.book = wr.load()
        self.names = wr.contract(self.book)
        self.passed = [f'test {name} ... ok' for name in self.names]

    def test_missing_rule_or_source(self):
        for change in (lambda b: b['rules'].pop(),
                       lambda b: b['rules'][0].pop('standard'),
                       lambda b: b['rules'][0]['sources'].clear(),
                       lambda b: b['sources']['ind'].pop('office_sha256')):
            book = deepcopy(self.book)
            change(book)
            with self.assertRaises(ValueError):
                wr.contract(book)

    def test_test_identity_and_polarity(self):
        for mode in ['same', 'swap', 'other']:
            book = deepcopy(self.book)
            rule = book['rules'][0]
            if mode == 'swap':
                rule['positive'], rule['negative'] = rule['negative'], rule['positive']
            else:
                rule['negative'] = rule['positive'] if mode == 'same' else book['rules'][1]['negative']
            with self.assertRaises(ValueError):
                wr.contract(book)

    def test_missing_or_stub_implementation(self):
        wr.function('fn apply(n: usize) {\n    check(n);\n}', 'apply')
        for text in ('// fn apply() {}', '/*\nfn apply() {\n do_work();\n}\n*/', 'fn apply_other() {}', 'fn apply() {\n}',
                     'fn apply() {\n    todo!()\n}'):
            with self.assertRaises(ValueError):
                wr.function(text, 'apply')

    def test_missing_ignored_failed_duplicate(self):
        wr.outcomes(self.names, self.passed)
        for replacements in [[], [self.passed[0]] * 2, ['test wrong ... ok'],
                             [self.passed[0][:-2] + 'ignored'],
                             [self.passed[0][:-2] + 'FAILED']]:
            with self.assertRaises(ValueError):
                wr.outcomes(self.names, replacements + self.passed[1:])

    def test_source_sections(self):
        iso = '17.4.80 trHeight (height) ... 10\n17.4.80   trHeight (height)\nBody\n17.4.81   trPr (row)'
        oi = '2.1.180 Part 1 Section 17.4.80, trHeight (height)\nWord rule'
        self.assertEqual(wr.iso_section(iso, '17.4.80', 'trHeight'),
                         wr.iso_section(iso.replace('Body', 'Body   '), '17.4.80', 'trHeight'))
        self.assertNotEqual(wr.iso_section(iso, '17.4.80', 'trHeight'),
                            wr.iso_section(iso.replace('Body', 'Change'), '17.4.80', 'trHeight'))
        self.assertEqual(wr.office_section(oi, '2.1.180', '17.4.80', 'trHeight'),
                         wr.office_section(oi+'\n2.1.181 Part 1 Section 17.4.83, vAlign (vertical)',
                                           '2.1.180', '17.4.80', 'trHeight'))
        with self.assertRaises(ValueError):
            wr.office_section(oi, '2.1.180', '17.4.81', 'trHeight')

    def test_schema_type_and_use(self):
        xml = (f'<x:schema xmlns:x="{wr.XSD}"><x:complexType name="CT_PPrBase"><x:sequence>'
               '<x:element name="ind" type="CT_Ind" minOccurs="0"/></x:sequence></x:complexType>'
               '<x:complexType name="CT_Ind"><x:attribute name="left" type="ST_SignedTwipsMeasure"/>'
               '</x:complexType></x:schema>')
        def extract(text):
            return wr.schema(wr.ET.fromstring(text), 'CT_PPrBase', 'ind')
        self.assertEqual(extract(xml)['type'], 'CT_Ind')
        self.assertNotEqual(extract(xml), extract(xml.replace('name="left"', 'name="left" use="required"')))
        with self.assertRaises(ValueError):
            extract(xml.replace('type="CT_Ind"', 'type="CT_Other"'))


if __name__ == '__main__':
    unittest.main()
