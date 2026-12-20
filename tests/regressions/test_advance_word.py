"""An invalid auxiliary part must never enable Word drawing-ID recovery."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tests/rebuild'))
from advance_word import denied, trial
from formats import run
from rich_screen import controls, DUPLICATES, distinct


class TrialGuard(unittest.TestCase):
    def test_auxiliary_parts(self):
        subprocess.run(['cargo','build','--locked','--manifest-path','src/rebuild/Cargo.toml',
                        '--target-dir','target/rebuild-vertical','--example','office'],cwd=ROOT,check=True)
        raw = controls()[0][DUPLICATES[0]][0]
        expected = run(raw)
        self.assertEqual((expected['status'],expected['stage'],expected['part'],expected['byte']),
                         ('invalid','Structure',15,1453))
        broken = dict(denied(raw))
        for name in ('wrong-tab','two-tab','charset','size','date'):
            with self.subTest(name=name):
                strict = run(broken[name])
                self.assertEqual(strict['status'],'invalid')
                self.assertFalse(strict.get('pages'))
                self.assertEqual(trial(broken[name]),strict)
                self.assertTrue(trial(distinct(raw))['pages'])
