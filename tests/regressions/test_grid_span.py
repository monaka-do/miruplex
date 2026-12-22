"""CT-269. Include the rebuild crate's diagnostic boundary in Word regressions."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]


class WordGridSpan(unittest.TestCase):
    def test_nonpositive_span(self):
        result = subprocess.run(['cargo', 'test', '--locked', '--manifest-path', 'src/rebuild/Cargo.toml',
                                 '--target-dir', 'target/rebuild-vertical', '--test', 'meaning',
                                 '--', '--exact', 'grid_span_sign_and_range'], cwd=ROOT,
                                text=True, stdout=subprocess.PIPE, check=True)
        self.assertIn('1 passed', result.stdout)
