"""A13. Contract checks must fail without the native reader."""
from copy import deepcopy
from unittest.mock import patch
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
import measure_live as live
import measure_office as app


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        mapping = app.bindings()
        self.rows = [{**r, **mapping['/'.join(app.key(r))]} for r in app.baseline()]

    def test_pinned_row_set(self):
        app.validate_rows(self.rows[::-1])
        for rows in (self.rows[:-1], self.rows[:-1] + [self.rows[0]]):
            with self.assertRaises(ValueError):
                app.validate_rows(rows)

    def test_same_observation_different_reader(self):
        a, b = [r for r in self.rows if r['axis'] == 'iso' and r['rule'] == 'cell-address']
        self.assertEqual(a['observed'], b['observed'])
        for field in ['path', 'id']:
            a[field], b[field] = b[field], a[field]
        with self.assertRaisesRegex(ValueError, 'different observation'):
            app.validate_rows(self.rows)

    def test_missing_location_or_input(self):
        for field in ('location', 'inputs', 'id', 'test'):
            rows = deepcopy(self.rows)
            del rows[0][field]
            with self.assertRaises(ValueError):
                app.validate_rows(rows)

    def test_replay_without_reader(self):
        cached = [r for r in self.rows if r['path'].startswith('excel-')]
        with patch.object(app.measure_excel, 'measure', return_value=(cached, [])):
            with self.assertRaisesRegex(ValueError, 'missing live'):
                app.collect(Path('absent'), {}, False)

    def test_word_replay_without_output(self):
        name = 'package::office::story::tests::a12_iso_indent'
        with patch.object(app.subprocess, 'run') as run:
            run.return_value.stdout = f'test {name} ... ok\nISO table 100px\n'
            with self.assertRaisesRegex(ValueError, 'Missing live'):
                app.word.probes.observe('absent', [name])

    def test_saved_results_are_not_execution(self):
        with self.assertRaises(ValueError):
            with live.record(Path('absent')) as witness:
                witness.require(['a' * 64])


if __name__ == '__main__':
    unittest.main()
