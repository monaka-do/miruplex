"""A13. Ensure the workbook probes measure the live binary in both routes."""
import hashlib
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
import measure_excel as excel


def success():
    return dict(status='strict', kind='excel', retained=True, model={'profile': 'Transitional'},
                pages=[{'items': [dict(row=1, col=1, text='7', rect=[0, 0, 61, 28])]}])


class ExcelProbes(unittest.TestCase):
    def test_controlled_input_order_and_no_snapshot(self):
        seen = []

        def observe(binary, data, compatible):
            seen.append((hashlib.sha256(data).hexdigest(), compatible))
            return success()

        with patch.object(excel, '_run', side_effect=observe):
            rows, checks = excel.measure('fake')
            forward = seen[:]
            seen.clear()
            self.assertEqual((rows, checks), excel.measure('fake', reverse=True))
        self.assertEqual(len(forward), 108)
        self.assertEqual(seen, list(reversed(forward)))
        self.assertEqual(len(set(forward)), 88)
        self.assertEqual(len(rows), 36)
        self.assertEqual(len(checks), 18)
        self.assertTrue(all(c['result'] == 'gap' for c in checks))
        # The witness always returned the same visible value. A previous
        # pass for a boundary pair must disappear, regardless of baseline.
        name = next(r for r in rows if (r['path'], r['axis'], r['rule']) ==
                    ('excel-book', 'office', 'sheet-name'))
        self.assertEqual((name['result'], name['observed']), ('gap', '受理 → 受理'))

    def test_missing_and_incorrect_diagnostic(self):
        doc = success()
        doc['status'] = 'invalid'
        self.assertEqual(excel._diagnostic(doc, 'sheet-id'), 'unimplemented')
        doc['office_diagnostics'] = {'sheet-id': {'attribute': 'sheetId', 'valid': False}}
        self.assertEqual(excel._diagnostic(doc, 'sheet-id'), 'invalid')
        self.assertEqual(excel._diagnostic(doc, 'sheet-name'), 'unimplemented')
        doc['office_diagnostics']['sheet-id']['attribute'] = 'name'
        self.assertEqual(excel._diagnostic(doc, 'sheet-id'), 'malformed')

    def test_mode_divergence(self):
        with patch.object(excel, '_run', side_effect=[success(), dict(status='invalid')]):
            with self.assertRaises(ValueError):
                excel.measure('fake')

    def test_all_rejected_or_empty_cannot_pass(self):
        empty = success()
        empty['pages'][0]['items'] = []
        for doc in (dict(status='unsupported', stage='Structure'), empty):
            with patch.object(excel, '_run', return_value=doc):
                with self.assertRaises(ValueError):
                    excel.measure('fake')


if __name__ == '__main__':
    unittest.main()
