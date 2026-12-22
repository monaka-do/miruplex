"""Word stories: protect the input gate separately from the distinct-ID controls."""
from pathlib import Path
import runpy
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tests/rebuild'))
from formats import run
from rich_word import word
from rich_screen import DUPLICATES, distinct


class WordStories(unittest.TestCase):
    def test_story_visibility_and_identity(self):
        subprocess.run(['cargo','build','--locked','--manifest-path','src/rebuild/Cargo.toml',
                        '--target-dir','target/rebuild-vertical','--example','office'],cwd=ROOT,check=True)
        inputs = runpy.run_path(str(ROOT/'tests/fixtures/rc0/truth.py'))['inputs']
        for key in DUPLICATES:
            r = run(inputs[key])
            self.assertEqual((r['status'],r['stage'],r['part'],r['byte']),('invalid','Structure',15,1453))
            self.assertFalse(r.get('pages'))
            inputs[key] = distinct(inputs[key])
        self.assertGreaterEqual(len(word(inputs)),29)
