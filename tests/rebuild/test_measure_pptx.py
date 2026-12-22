"""A13. Observer controls can run without building the reader."""
from hashlib import sha256
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rebuild'))
import measure_pptx as pptx


class PowerPointMeasurement(unittest.TestCase):
    def test_rotation_and_provenance(self):
        # Part and byte point to the explicit rot attribute, not just the shape.
        case, = [row for row in pptx.cases() if row.rule == 'rotate']
        item = dict(turn=1, sources=[35, 37], origin={'rot': [35, 480, True]})
        def observe(**changes):
            return case.observe({}, [{**item, **changes}])
        self.assertEqual(observe(), '時計回り90度')
        self.assertEqual(observe(turn=3), '反時計回り90度')
        self.assertEqual(observe(turn=2), '180度')
        self.assertEqual(observe(origin={}), '出典不一致')
        for changes in [dict(origin={'rot': [35, 481, True]}),
                        dict(origin={'rot': [35, 480, False]}),
                        dict(sources=[37]), dict(turn=True)]:
            self.assertNotEqual(observe(**changes), case.expected)

    def test_order_and_inputs(self):
        cases = pptx.cases()
        self.assertEqual(len(cases), 20)
        self.assertEqual(len({(c.axis, c.rule) for c in cases}), 20)
        def sample():
            return [sha256(pptx.package(c.parts)).digest() for c in pptx.cases()]
        self.assertEqual(len(set(sample())), 20)
        self.assertEqual(sample(), sample())

    def test_missing_reader_cannot_use_saved_results(self):
        with patch.object(pptx, 'run_cli', side_effect=FileNotFoundError):
            with self.assertRaises(FileNotFoundError):
                pptx.measure(Path('/nonexistent'))


if __name__ == '__main__':
    unittest.main()
