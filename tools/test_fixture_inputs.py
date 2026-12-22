"""CT-279: immutable inputs belong to tests, including the D1 regression."""
import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class FixtureInputs(unittest.TestCase):
    def test_pinned_inputs(self):
        for pin in ('inputs.json', 'format-pins.json'):
            entries = json.loads((ROOT/'tests/rebuild'/pin).read_text())
            for name, expected in entries.items():
                with self.subTest(name=name):
                    self.assertTrue(name.startswith(('docs/rebuild/', 'tests/fixtures/')))
                    self.assertEqual(hashlib.sha256((ROOT/name).read_bytes()).hexdigest(), expected)

    def test_observation_images(self):
        folder = ROOT/'tests/fixtures/advance/before'
        pages = json.loads((folder/'observations.json').read_text())['pages']
        # Same five historical screenshots as advance_controls. The sixth
        # observation (narrow) was recorded without a retained screenshot.
        names = set(pages) - {'narrow.xlsx-1'}
        self.assertEqual(len(names), 5)
        self.assertEqual({p.stem for p in folder.glob('*.png')}, names)
        for name in names:
            image = (folder/(name+'.png')).read_bytes()
            self.assertEqual(hashlib.sha256(image).hexdigest(), pages[name]['screenshot'])

    def test_title(self):
        path = 'tests/fixtures/ppt-compat/title.pptx'
        self.assertIn(f'include_bytes!("../../{path}")',
                      (ROOT/'src/ooxml/scene.rs').read_text())
        self.assertEqual(hashlib.sha256((ROOT/path).read_bytes()).hexdigest(),
                         'f79ce78d8af0596d467d0778c0069575b29b80787632d3cf833be236e72c5ef6')


if __name__ == '__main__':
    unittest.main()
