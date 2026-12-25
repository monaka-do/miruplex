"""A13. Run against the native office example after cargo build."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rebuild'))
import measure_stops as stops
from load_summary import OFFICE


class StopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = stops.measure(OFFICE)

    def test_order_and_redaction(self):
        stops.validate(self.report)
        with patch.object(stops, 'run_cli', wraps=stops.run_cli) as calls:
            reverse = stops.measure(OFFICE, reverse=True)
        self.assertEqual(reverse, self.report)
        self.assertEqual(len(self.report['originals']), 24)
        self.assertEqual(len(self.report['contrasts']), 4)
        for flag, total in (('--summary', 16), ('--summary-compatible', 12)):
            self.assertEqual(sum(flag in c.args[2:] for c in calls.call_args_list), total)
        payload = json.dumps(reverse)
        for token in ('.pptx', '.docx', '.xlsx', 'file:', 'https:', '<', 'Target='):
            self.assertNotIn(token, payload)

    def test_reject_forged_origin_or_missing_positions(self):
        cases = [('source', 'direct'), ('byte', None), ('rule', None),
                 ('relationship', 'image'), ('part_name', None)]
        for key, value in cases:
            with self.subTest(key=key):
                report = deepcopy(self.report)
                item = next(r for r in report['originals'] if r['source'] == 'inferred')
                item[key] = value
                with self.assertRaises(ValueError):
                    stops.validate(report)
        for i in range(4):
            report = deepcopy(self.report)
            report['contrasts'][i]['byte'] += 1
            with self.assertRaises(ValueError):
                stops.validate(report)

    def test_new_stops_cannot_replace_reference_or_lose_direct_evidence(self):
        with self.assertRaises(ValueError):
            stops.validate(self.report, current=False)
        for identity in stops.CURRENT_STOPS:
            group = 'originals' if len(identity) == 8 else 'contrasts'
            for key, value in [('source', 'inferred'), ('part_name', None), ('rule', None)]:
                report = deepcopy(self.report)
                item = next(r for r in report[group] if r['sha256'].startswith(identity))
                item[key] = 'forged' if item[key] == value else value
                with self.assertRaises(ValueError):
                    stops.validate(report)

    def test_media_budget_current_only(self):
        for prefix, part, name in [('8042790f',33,'ppt/media/Slide-1-image-1.png'),
                                   ('af4dfc3a',29,'ppt/media/image-1-1.jpg')]:
            digest, = [h for h in stops.PINS if h.startswith(prefix)]
            for mode in ('strict', 'compatible'):
                reference = stops.expected_row(digest, mode, 'originals', current=False)
                self.assertEqual((reference['a0'],reference['rule']),('U03','override-without-part'))
            rows = {r['mode']:r for r in self.report['originals'] if r['sha256']==digest}
            self.assertEqual(rows['strict'],stops.expected_row(digest,'strict','originals',current=False))
            expected = dict(reason='Structure.limit',part=part,part_name=name,byte=0,
                            element=None,position_note='binary-media',source='direct',a0=None,rule=None)
            self.assertEqual({k:rows['compatible'][k] for k in expected},expected)
            for key,value in [('position_note','xml-declaration'),('part',part+1),('byte',1),
                              ('element','p:pic'),('source','inferred'),('a0','S03'),('stage','Read')]:
                report = deepcopy(self.report)
                row = next(r for r in report['originals'] if r['sha256']==digest and r['mode']=='compatible')
                row[key] = value
                with self.assertRaisesRegex(ValueError,'safety-regression'):
                    stops.validate(report)

    def test_a21_current_only(self):
        for prefix, key, expected, forged in (
                ('6cb576b8', 'rule', 'P-MASTER-OVERRIDE-01/1.0', None),
                ('6cb576b8', 'reason', 'compatible', 'strict'),
                ('6875b104', 'byte', None, 1217),
                ('6875b104', 'element', None, 'p:graphicFrame'),
                ('6875b104', 'rule', 'P-MASTER-OVERRIDE-01/1.0', None),
                ('6875b104', 'reason', 'compatible', 'strict'),
                ('6875b104', 'position_note', 'read-success', 'xml-declaration')):
            report = deepcopy(self.report)
            row = next(r for r in report['originals'] if r['sha256'].startswith(prefix)
                       and r['mode'] == 'compatible')
            self.assertEqual(row[key], expected)
            for mode in ('strict', 'compatible'):
                reference = stops.expected_row(row['sha256'], mode, 'originals', current=False)
                self.assertEqual(reference['a0'], 'U03')
            row[key] = forged
            with self.assertRaises(ValueError):
                stops.validate(report)

    def test_current_changes_are_explained_but_never_auto_approved(self):
        for prefix, donor, label in [('6875b104', 'a214c5e3', 'new-read'),
                                     ('6875b104', '189e01f6', 'stop-changed'),
                                     ('a214c5e3', '6cb576b8', 'lost-read'),
                                     ('28e617cd', 'a214c5e3', 'safety-regression')]:
            report = deepcopy(self.report)
            def row(key):
                return next(r for r in report['originals'] if r['sha256'].startswith(key)
                            and r['mode'] == 'strict')
            target = row(prefix)
            target.update(row(donor), sha256=target['sha256'])
            with self.assertRaisesRegex(ValueError, label):
                stops.validate(report)

    def test_identity_and_mode(self):
        for defect in ('missing', 'duplicate', 'mode'):
            report = deepcopy(self.report)
            rows = report['originals']
            if defect == 'missing':
                rows.pop()
            elif defect == 'duplicate':
                rows[1] = rows[0]
            else:
                rows[0]['mode'] = 'other'
            with self.assertRaises(ValueError):
                stops.validate(report)

    def test_unknown_input_before_any_process(self):
        with patch.object(stops, 'inputs', return_value=[b'private']), patch.object(stops, 'run_cli') as witness:
            with self.assertRaises(ValueError):
                stops.measure(OFFICE)
            witness.assert_not_called()


if __name__ == '__main__':
    unittest.main()
