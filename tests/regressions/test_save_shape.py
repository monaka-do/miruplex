"""CT-268. Pin the observed Word stops separately from the full E5 matrix."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tests/rebuild'))
from e5 import W, inputs, pack, probes, run


class WordSaveShape(unittest.TestCase):
    def test_edit_id_and_section(self):
        subprocess.run(['cargo', 'build', '--locked', '--manifest-path', 'src/rebuild/Cargo.toml',
                        '--target-dir', 'target/rebuild-vertical', '--example', 'office'],
                       cwd=ROOT, check=True)
        route, _, files, part = next(row for row in inputs() if row[:2] == ('Strict', W))
        shapes = dict(probes(W, files[part].decode(), False))
        for key in ('W0', 'W3', 'W9'):
            with self.subTest(route=route, case=key):
                result = run(pack({**files, part: shapes[key].encode()}))
                if key == 'W0':
                    self.assertEqual(result['status'], 'strict')
                else:
                    self.assertEqual((result['status'], result['stage']), ('unsupported', 'Structure'))
                    self.assertFalse(result.get('load'))
