"""Replay the pinned scripts in isolation, including the actual release link tests."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/rebuild'))


class FixtureLayout(unittest.TestCase):
    def test_no_runtime_inputs_from_records(self):
        import check_candidate
        self.assertEqual(check_candidate.RC, ROOT/'tests/fixtures/rc0')

    def test_replay(self):
        from fixture_layout import fixture_dir
        for name in ('entry/p.py', 'rc0/controls.py', 'heritage/display.py',
                     'rebuild-next/browser.py', 'release-plan/baseline.py', 'load-plan/test_links.py'):
            group, file = name.split('/')
            script = fixture_dir(group)/file
            self.assertEqual(script.read_bytes(), (ROOT/'tests/fixtures'/name).read_bytes())
            self.assertFalse(script.resolve().is_relative_to(ROOT/'evidence'))
            self.assertEqual((script.resolve().parents[2]/'docs').resolve(), ROOT/'docs')
        subprocess.run([sys.executable, '-B', fixture_dir('load-plan')/'test_links.py'], check=True)


if __name__ == '__main__':
    unittest.main()
