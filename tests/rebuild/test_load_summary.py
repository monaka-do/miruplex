"""A1. Build the native office example before running this file."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools/rebuild/load_summary.py"
sys.path.insert(0, str(SCRIPT.parent))


class SummaryTests(unittest.TestCase):
    def test_a7_native_redaction(self):
        from load_summary import OFFICE
        data = (ROOT / "tests/fixtures/iso-refresh/examples/tracker.xlsx").read_bytes()
        for mode in ("--summary", "--summary-compatible"):
            result = subprocess.run([OFFICE, mode], input=data, capture_output=True, check=True)
            self.assertEqual(result.stderr, b"")
            self.assertEqual(list(json.loads(result.stdout)), ["load"])

    def test_a7_locations(self):
        from load_summary import directory_inputs, summarize
        result = summarize(directory_inputs(ROOT / "tests/fixtures/office-testset"))
        self.assertEqual(result["total"], 12)
        rows = {row["sha256"][:8]: row for row in result["documents"]}
        # A9. Part 2 §6.5.3.3 permits empty Relationships. Verify the
        # subsequent stop and its actual part on the fixed originals.
        from io import BytesIO
        from zipfile import ZipFile
        samples = {sha256(b).hexdigest()[:8]: b for b in
                   directory_inputs(ROOT / "tests/fixtures/office-testset")}
        # A10 §§17.3.1.12, 17.4.65–66. Left-only indent and multiple
        # paragraphs in a cell are valid. Both original controls must open.
        self.assertEqual({k for k, row in rows.items() if row["reason"] == "strict"},
                         {"b0b9c633", "a214c5e3"})
        for key, reason, path in [
                ("189e01f6", "Structure.unsupported", "word/document.xml"),
                ("ce752afd", "Structure.unsupported", "word/settings.xml")]:
            self.assertEqual(rows[key]["reason"], reason)
            with ZipFile(BytesIO(samples[key])) as package:
                self.assertEqual(rows[key]["part"], package.namelist().index(path) + 1)
        for key, code, rule in [
                ("6cb576b8", "U03", "override-without-part"),
                # A17-1. Part 4:2026 §19.5.2.12. VML no longer masks the next stop.
                ("31dd0f6c", "U07", "extension-namespace"),
                ("7cf89562", "S04", "external-target"),
                ("6875b104", "U03", "override-without-part"),
                ("82420251", "S04", "external-target"),
                ("28e617cd", "S06", "chart-xml-limit")]:
            self.assertEqual((rows[key]["a0"], rows[key]["rule"]), (code, rule))
        # A11. ISO/IEC 29500-2 §7.3.6 limits individual headers, not the
        # entry count. CT-231 retains the old archive API boundary separately.
        pptx = rows["6875b104"]
        with ZipFile(BytesIO(samples["6875b104"])) as package:
            self.assertEqual(len(package.infolist()), 51)
            self.assertEqual(package.namelist()[0], "[Content_Types].xml")
        self.assertEqual((pptx["stage"], pptx["reason"], pptx["part"], pptx["part_name"]),
                         ("Opc", "Opc.invalid", 1, "[Content_Types].xml"))
        self.assertIsNone(pptx["relationship"])
        self.assertEqual(rows["82420251"]["relationship"], "hyperlink")
        # A17-2 §§18.3.1.36, 20.5.2.33. Check the first failure after the drawing.
        for key, reason, path in [("28e617cd", "Xml.limit", "xl/charts/chart1.xml"),
                                  ("31dd0f6c", "Structure.unsupported", "xl/worksheets/sheet1.xml")]:
            row = rows[key]
            with ZipFile(BytesIO(samples[key])) as package:
                self.assertEqual((row["reason"], row["part_name"], row["part"], row["relationship"]),
                                 (reason, path, package.namelist().index(path) + 1, None))
        self.assertEqual(rows["6cb576b8"]["part_name"], "[Content_Types].xml")

    def test_private_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            data = b"private-content"
            (directory / "secret.DOCX").write_bytes(data)
            (directory / "ignore.txt").write_bytes(data)
            sub = directory / "secret"
            sub.mkdir()
            (sub / "copy.pptx").write_bytes(data)
            (sub / "link.xlsx").symlink_to(directory / "secret.DOCX")
            clean = ROOT / "tests/fixtures/iso-refresh/examples/tracker.xlsx"
            (sub / "accepted.xlsx").write_bytes(clean.read_bytes())
            result = subprocess.run([sys.executable, SCRIPT, directory],
                                    capture_output=True, check=True)
            self.assertEqual(result.stderr, b"")
            for token in (b"secret", b"private-content", b"model", b"pages", b".xlsx"):
                self.assertNotIn(token, result.stdout)
            report = json.loads(result.stdout)
            self.assertEqual((report["opened"], report["total"]), (1, 3))
            self.assertEqual(report["rejections"], [{"reason": "Zip.invalid", "count": 2}])
            rejected = [r for r in report["documents"] if r["stage"] == "Zip"]
            self.assertEqual(len(rejected), 2)
            for row in rejected:
                self.assertEqual(row["sha256"], sha256(data).hexdigest())
                self.assertIsNone(row["part"])
                self.assertEqual(row["reason"], "Zip.invalid")

    def test_read_is_distinct_from_layout(self):
        from load_summary import diagnostic
        self.assertEqual(diagnostic(dict(load="strict", stage="Layout", status="limit")),
                         ("Read", "strict", None))
        self.assertEqual(diagnostic(dict(stage="Structure", status="invalid", part=8)),
                         ("Structure", "Structure.invalid", 8))
        with self.assertRaises(ValueError):
            diagnostic(dict(stage="private", status="invalid", part=8))

    def test_image_rejections(self):
        from load_summary import diagnostic
        for reason in ("unsupported-png16", "unsupported-cmyk-jpeg"):
            self.assertEqual(diagnostic(dict(stage="Structure", status=reason, part=3)),
                             ("Structure", "Structure." + reason, 3))

    def test_frozen_inputs(self):
        from load_summary import baseline, summarize
        result = summarize(baseline())
        self.assertEqual(result["total"], 20)
        hashes = [r["sha256"] for r in result["documents"]]
        self.assertEqual(hashes, sorted(set(hashes)))
        counts = [c["count"] for c in result["rejections"]]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertEqual(sum(counts) + result["opened"], result["total"])
        self.assertTrue(any(r["part"] == 8 and r["reason"] == "Structure.invalid"
                            for r in result["documents"]))

    def test_isolate_structure_stops(self):
        """One synthetic change per accepted control. Keep outside the A1 denominator."""
        from io import BytesIO
        from zipfile import ZipFile
        from load_summary import summarize

        book = ROOT / "tests/fixtures/iso-refresh/examples/tracker.xlsx"
        deck = ROOT / "tests/fixtures/ppt-compat/title.pptx"
        variants = (
            # CT-285. ISO/IEC 29500-1 §§18.2.5, 18.17.2.3.1:
            # $1:$1 is an absolute row range. Repeating columns remain unsupported.
            (book, "xl/workbook.xml", b'_xlnm.Print_Area', b'_xlnm.Print_Titles', "strict"),
            (book, "xl/workbook.xml", b'_xlnm.Print_Area', b'_xlnm.Print_Titles', "unsupported"),
            (book, "xl/styles.xml", b'<alignment ', b'<alignment indent="1" ', "unsupported"),
            # CT-262. ISO/IEC 29500-1 §§19.3.1.1–3, pml.xsd EG_Background:
            # bgPr and bgRef are alternatives. One is required.
            (deck, "ppt/slides/slide1.xml", b'<p:spTree>', b'<p:bg/><p:spTree>', "invalid"),
            (deck, "ppt/slides/slide1.xml", b'<p:spTree>',
             b'<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>'
             b'</p:bgPr></p:bg><p:spTree>', "strict"),
        )
        self.assertEqual(summarize([book.read_bytes(), deck.read_bytes()])["opened"], 2)
        for source, part, old, new, status in variants:
            with self.subTest(part=part, status=status):
                out = BytesIO()
                with ZipFile(source) as src, ZipFile(out, "w") as dst:
                    for entry in src.infolist():
                        raw = src.read(entry)
                        if entry.filename == part:
                            self.assertIn(old, raw)
                            raw = raw.replace(old, new, 1)
                            if part == "xl/workbook.xml":
                                self.assertEqual(raw.count(b'!$A$1:$F$8'), 1)
                                reference = b'!$1:$1' if status == 'strict' else b'!$A:$A'
                                raw = raw.replace(b'!$A$1:$F$8', reference)
                        dst.writestr(entry, raw)
                row = summarize([out.getvalue()])["documents"][0]
                if status == "strict":
                    self.assertEqual((row["stage"], row["reason"], row["part"]), ("Read", "strict", None))
                    if source == deck:
                        # A18-3 §§19.3.1.1–3. An explicit white fill must survive projection.
                        from load_summary import OFFICE
                        from measure_pptx import invoke
                        for axis in ('iso', 'office'):
                            page = invoke(OFFICE, axis, out.getvalue())['pages'][0]
                            self.assertEqual(page['background'], ['FFFFFF'])
                            self.assertTrue(page['items'])
                else:
                    self.assertEqual(row["reason"], "Structure." + status)

    def test_drawing_id_estimate(self):
        """A2 forecast only. Controls never replace the measured inputs."""
        from io import BytesIO
        from zipfile import ZipFile
        from load_summary import summarize

        with ZipFile(ROOT / "tests/fixtures/office-fix/fixtures.zip") as corpus:
            for name in ("sample.docx", "variant.docx"):
                for both in (False, True):
                    out = BytesIO()
                    with ZipFile(BytesIO(corpus.read(name))) as src, ZipFile(out, "w") as dst:
                        for entry in src.infolist():
                            raw = src.read(entry)
                            index = {"word/header1.xml": 2, "word/footer1.xml": 3}.get(entry.filename)
                            if index:
                                ids = [("wp:docPr", 1)]
                                if both:
                                    ids.append(("pic:cNvPr", 0))
                                for tag, old in ids:
                                    token = f'<{tag} id="{old}"'.encode()
                                    self.assertEqual(raw.count(token), 1)
                                    raw = raw.replace(token, f'<{tag} id="{index}"'.encode())
                            dst.writestr(entry, raw)
                    self.assertEqual(summarize([out.getvalue()])["opened"], int(both))

    def test_missing_input_fails_without_disclosure(self):
        with tempfile.TemporaryDirectory() as tmp:
            for candidate in (Path(tmp), Path(tmp) / "secret"):
                result = subprocess.run([sys.executable, SCRIPT, candidate], capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn(tmp.encode(), result.stderr)
                self.assertFalse(result.stdout)


if __name__ == "__main__":
    unittest.main()
