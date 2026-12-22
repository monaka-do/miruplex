"""Exercise the release document checker offline, including its JSON contract."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from links import valid_reference

HERE = Path(__file__).resolve().parent
RELEASE = HERE.parents[1] / 'docs/rebuild/release'


class LinkTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name) / "repo"
        self.checker = root / 'evidence/load-plan/check.py'
        shutil.copytree(HERE, self.checker.parent, ignore=shutil.ignore_patterns('*.json', '*.log'))
        shutil.copy(HERE / 'original-backlog.json', self.checker.parent)
        self.docs = root / 'docs/rebuild/release'
        self.docs.mkdir(parents=True)
        shutil.copy(RELEASE / 'backlog.json', self.docs)
        # Preserve the arithmetic fixture without importing its real links.
        lines = (RELEASE / 'loading.md').read_text().splitlines()
        (self.docs / 'loading.md').write_text('\n'.join(line for line in lines if '](' not in line))
        (self.docs.parent / 'layers.md').write_text(
            '### A0 読み手が判断する順序\n## Again!\n## Again!\n```md\n## Example\n```\n')
        (self.docs / 'example.rs').write_text('one\ntwo\n')

    def run_check(self, checker):
        return subprocess.run([sys.executable, '-B', checker], capture_output=True, text=True)

    def test_anchor_and_line_boundaries(self):
        root = self.docs.parents[2]
        source = self.docs / 'guide.md'
        self.assertTrue(valid_reference(root, source, '../layers.md#again-1'))
        self.assertFalse(valid_reference(root, source, '../layers.md#example'))
        self.assertTrue(valid_reference(root, source, 'example.rs#L2'))
        self.assertFalse(valid_reference(root, source, 'example.rs#L3'))

    def test_symlink_cannot_leave_repository(self):
        root = self.docs.parents[2]
        outside = root.parent / 'outside'
        outside.write_text('fixture')
        (self.docs / 'link').symlink_to(outside)
        self.assertFalse(valid_reference(root, self.docs / 'guide.md', 'link#L1'))

    def test_release_documents(self):
        result = self.run_check(HERE / 'check.py')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)['rows']), 14)

    def test_valid_links(self):
        refs = ['../release/', '../layers.md', '../layers.md#a0-読み手が判断する順序', '../layers.md#again-1',
                '#local', 'example.rs#L2', 'example.rs#L1-L2',
                'https://www.w3.org/TR/xml/', 'http://example.invalid:8080/doc?q=1#part']
        (self.docs / 'guide.md').write_text('# Local\n' + '\n'.join(f'[ref]({ref})' for ref in refs))
        result = self.run_check(self.checker)
        self.assertEqual(result.returncode, 0, result.stderr)

    def reject(self, refs):
        for ref in refs:
            with self.subTest(ref=ref):
                (self.docs / 'guide.md').write_text(f'[ref]({ref})')
                result = self.run_check(self.checker)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(ref, result.stderr)

    def test_missing_or_invalid_local_target(self):
        outside = self.docs.parents[3] / 'outside'
        outside.write_text('fixture')
        self.reject(['gone/', 'example.rs/', '../release', '../release/#local', 'gone.md', 'gone.md#name', 'missing.rs#L1', '../layers.md#example',
                     '#absent', '../layers.md#again-2', 'example.rs#L0', 'example.rs#L3',
                     'example.rs#L2-L1', 'example.rs#L1-L3', 'example.rs#Lx', 'example.rs#',
                     str(outside), '../../../../outside', '../layers.md#bad%ZZ'])

    def test_bad_url(self):
        self.reject(['javascript:alert', 'file:///example.txt', '//example.org', 'https:///no-host',
                     'https://bad host/', 'https://-bad.example', 'https://example.org:65536',
                     'http://example.org/%zz', 'https://example.org:bad/path'])


if __name__ == '__main__':
    unittest.main()
