"""Offline controls for investigation reports. No private documents required."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from investigate import build_id, compare, displayed, font_fingerprint, page_map, report


class InvestigationTest(unittest.TestCase):
    def test_hidden_pages(self):
        self.assertEqual(page_map(53, 52, [48], [49, 53]), {49: 48, 53: 52})
        with self.assertRaises(ValueError):
            page_map(53, 52, [], [])
        with self.assertRaises(ValueError):
            page_map(53, 52, [48], [48])

    def test_failed_navigation(self):
        self.assertFalse(displayed(2, "1", 0))
        self.assertFalse(displayed(2, "2", 1))
        self.assertTrue(displayed(2, "2", 0))

    def test_rounding_and_regression(self):
        ref = Image.new("RGB", (16, 9))
        before = Image.new("RGB", (16, 10))
        after = before.copy()
        after.putpixel((0, 0), (255, 255, 255))
        result = compare(ref, before, after)
        self.assertEqual(result["bbox"], (0, 0, 1, 1))
        self.assertAlmostEqual(result["delta"], 255 / 144)
        self.assertLess(compare(ref, after, before)["delta"], 0)
        with self.assertRaises(ValueError):
            compare(Image.new("RGB", (16, 16)), before, after)

    @patch("investigate.subprocess.check_output")
    def test_font_fingerprint(self, output):
        output.side_effect = [b"B\tBold\t1\nA\tRegular\t2\n", b"A\tRegular\t2\nB\tBold\t1\n",
                              b"B\tBold\t1\nA\tRegular\t3\n"]
        original = font_fingerprint()
        self.assertRegex(original, r"^[0-9a-f]{64}$")
        self.assertEqual(original, font_fingerprint())
        self.assertNotEqual(original, font_fingerprint())
        for failure in (b"  \n", FileNotFoundError(), subprocess.TimeoutExpired("fc-list", 10),
                        subprocess.CalledProcessError(1, "fc-list")):
            with self.subTest(failure=failure):
                output.side_effect = [failure]
                self.assertIsNone(font_fingerprint())

    @patch("investigate.subprocess.check_output", return_value=b"/private/font\tBold\t1\n")
    def test_report_escapes_details_and_build_identity(self, output):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            original = build_id(out)
            data = dict(status="error", detail="<script>alert(1)</script>")
            rows = [dict(slide=2, result="error", before=data, after=data)]
            report(out, rows, "test", {"before": original}, font_fingerprint(), font_fingerprint())
            html = (out/"index.html").read_text()
            result = json.loads((out/"results.json").read_text())
            self.assertEqual(result["slides"], rows)
            self.assertEqual(result["builds"], {"before": original})
            self.assertEqual(result["chromium"], "test")
            self.assertEqual(result["viewport"], {"width": 1440, "height": 1100})
            self.assertEqual(result["dpr"], 1)
            self.assertEqual(result["fontconfig_status"], "stable")
            self.assertIn(result["fontconfig_sha256"], html)
            self.assertNotIn("/private/", html + json.dumps(result))
            self.assertNotIn("<script>", html)
            self.assertNotEqual(original, build_id(out))

    def test_report_omits_unconfirmed_font_fingerprint(self):
        digest = "a" * 64
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for before, after, state, label in (
                (digest, "b" * 64, "changed", "撮影前後で変化"),
                (None, digest, "unavailable", "取得不能"),
                (digest, None, "unavailable", "取得不能"),
                (None, None, "unavailable", "取得不能"),
            ):
                with self.subTest(before=before, after=after):
                    report(out, [], "test", {}, before, after)
                    result = json.loads((out/"results.json").read_text())
                    self.assertIsNone(result["fontconfig_sha256"])
                    self.assertEqual(result["fontconfig_status"], state)
                    self.assertIn(label, (out/"index.html").read_text())


if __name__ == "__main__":
    unittest.main()
