"""Negative controls for the screenshot comparison gate."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image
from visual_diff import compare, report


class VisualTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.old, self.new, self.out = [Path(tmp.name)/n for n in ("old", "new", "report")]
        self.old.mkdir()
        self.new.mkdir()
        self.im = Image.new("RGB", (12, 10), "white")

    def check(self, code):
        result = compare(self.old, self.new, self.out)
        with redirect_stdout(StringIO()):
            self.assertEqual(report(result, self.out), code)
        return json.loads((self.out/"results.json").read_text())

    def test_encoding(self):
        self.im.save(self.old/"same.png", compress_level=0)
        self.im.convert("RGBA").save(self.new/"same.png")
        self.assertEqual(self.check(0)["same.png"]["status"], "pass")

    def test_pixel(self):
        for name, pixel in [("red.png", (254,255,255,255)), ("alpha.png", (255,255,255,254))]:
            self.im.save(self.old/name)
            after = self.im.convert("RGBA")
            after.putpixel((4,5), pixel)
            after.save(self.new/name)
        for name, row in self.check(1).items():
            self.assertEqual(row, {"status":"changed", "pixels":1, "bbox":[4,5,5,6]})
            for prefix in ("expected", "actual", "diff"):
                self.assertTrue((self.out/(prefix+"-"+name)).is_file())

    def test_inventory(self):
        for name in ("missing", "resized", "unreadable"):
            self.im.save(self.old/(name+".png"))
        self.im.save(self.new/"unreviewed.png")
        self.im.resize((10,12)).save(self.new/"resized.png")
        (self.new/"unreadable.png").write_bytes(b"broken")
        result = self.check(1)
        self.assertEqual(len(result), 4)
        for name, row in result.items():
            self.assertEqual(name, row["status"]+".png")

    def test_empty(self):
        with self.assertRaises(ValueError):
            compare(self.old, self.new, self.out)


if __name__ == "__main__":
    unittest.main()
