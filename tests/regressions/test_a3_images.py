"""CT-241–247. Check the native reader separately from the Chromium pixel oracle."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/rebuild"))
from images import controls, distinct, document, pictures, rejections
from image_controls import main as layout_and_thumbnail


class Images(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(["cargo", "build", "--locked", "--manifest-path", "src/rebuild/Cargo.toml",
                        "--target-dir", "target/rebuild-vertical", "--example", "office"],
                       cwd=ROOT, check=True)
        cls.office = ROOT / "target/rebuild-vertical/debug/examples/office"
        cls.base = distinct(controls()[0]["quarter/sample.docx"][0])

    def read(self, ext, data):
        return json.loads(subprocess.check_output([self.office], timeout=10,
                          input=document(self.base, ext, data)))

    def test_formats(self):
        accepted = [self.read(ext, data)["status"] for _, ext, data, _ in pictures()]
        self.assertEqual(accepted, ["strict"] * 7)

    def test_rejections(self):
        for label, ext, data, reason in rejections():
            with self.subTest(label=label):
                result = self.read(ext, data)
                self.assertEqual((result.get("stage"), result["status"]), ("Structure", reason))

    def test_palette_reference(self):
        data = next(raw for name, _, raw, _ in pictures() if name == "palette")
        i = data.index(b"PLTE")
        end = i + 8 + int.from_bytes(data[i-4:i], "big")
        chunk = data[i:i+7]  # one entry, still referenced by indices greater than zero
        forged = data[:i-4] + (3).to_bytes(4, "big") + chunk + zlib.crc32(chunk).to_bytes(4, "big") + data[end:]
        result = self.read("png", forged)
        self.assertEqual((result.get("stage"), result["status"]), ("Structure", "invalid"))

    def test_trial_preserves_strict_diagnostic(self):
        from rich_screen import bad_filter
        raw = bad_filter(controls()[0]["quarter/sample.docx"][0])
        def result(*options):
            return json.loads(subprocess.check_output([self.office, *options], input=raw, timeout=10))
        strict = result()
        self.assertEqual(strict["status"], "invalid")
        self.assertEqual(result("--trial"), strict)

    def test_ownership_and_layout(self):
        layout_and_thumbnail(self.office)
