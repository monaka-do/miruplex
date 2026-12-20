"""Only mutate synthetic ledgers in private temporary directories."""
import hashlib
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import yaml

import check_tracking as ledger
import review_finding as finding


class FindingTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = self.root = Path(temp.name).resolve()
        (root/"tracking").mkdir()
        (root/"spec").mkdir()
        (root/"tests/regressions").mkdir(parents=True)
        shutil.copyfile(ledger.ROOT/"tracking/categories.yaml", root/"tracking/categories.yaml")
        (root/"spec/invariants.yaml").write_text("properties: {EC-02: {}}")
        (root/"spec/benchmark-plan.yaml").write_text("fixtures: {W01: {}}")
        self.md = root/"counterexamples.md"
        self.path = root/"tracking/cases.yaml"
        cases = [dict(id=f"CT-{i:02d}", title=f"既存{i}", scope="word", category="visibility",
                      tags=[], priority="P0", release_blocker=True, target_version="v1",
                      status="identified", targets=["EC-02"], fixtures=["W01"],
                      resolution=dict(policy="proposed", criterion="期待"),
                      verification={k: dict(required=True, status="pending")
                                    for k in ("lean", "unit_test", "integration_test", "benchmark")})
                 for i in range(1, 33)]
        self.md.write_text("\n".join(f"- {r['id']}　{r['title']}" for r in cases))
        self.path.write_text(yaml.safe_dump(dict(cases=cases), allow_unicode=True))
        self.data = dict(title="新しい反例", scope="word", category="visibility", priority="P0",
                         release_blocker=True, target_version="v1", target="EC-02", fixture="W01",
                         reproduce="![link](https://invalid.example/)", expected="表示しない",
                         actual="表示された", test="tests/regressions/test_visibility.py")
        (root/self.data["test"]).write_text("raise RuntimeError('must not execute on registration')")
        mock = patch.object(ledger, "ROOT", root)
        mock.start()
        self.addCleanup(mock.stop)

    def before(self):
        return self.md.read_bytes(), self.path.read_bytes()

    def test_append(self):
        old_md, old_cases = self.before()
        self.assertEqual(finding.register(self.root, self.data), "CT-33")
        self.assertTrue(self.md.read_bytes().startswith(old_md))
        self.assertTrue(self.path.read_bytes().startswith(old_cases))
        self.assertNotIn("![link](", self.md.read_text())
        doc = ledger.load(self.path)
        ledger.check(doc)
        row = doc["cases"][-1]
        self.assertEqual(row["resolution"]["policy"], "proposed")
        self.assertEqual(row["status"], "identified")
        self.assertEqual(row["regression_test"], self.data["test"])
        self.assertEqual(row["regression_digest"], hashlib.sha256(
            (self.root/self.data["test"]).read_bytes()+b"\0"+self.data["expected"].encode()).hexdigest())
        self.assertTrue(all(c["status"] == "pending" for c in row["verification"].values()))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            finding.register(self.root, self.data | {"title": "別名"})

    def test_retired_numbers_and_titles_are_reserved(self):
        doc = ledger.load(self.path)
        doc = {"retired": {"CT-33": {"title": "旧試作", "reason": "不採用"}}, **doc}
        with self.assertRaisesRegex(ValueError, "last for append"):
            ledger.check(dict(reversed(doc.items())))
        self.path.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False))
        with self.assertRaisesRegex(ValueError, "reopen CT-33"):
            finding.register(self.root, self.data | {"title": "旧試作"})
        self.assertEqual(finding.register(self.root, self.data), "CT-34")
        updated = ledger.load(self.path)
        ledger.check(updated)
        self.assertEqual(updated["retired"], doc["retired"])
        for bad in ({}, {"CT-01": doc["retired"]["CT-33"]},
                    {"CT-33": {"title": "旧試作", "reason": ""}},
                    {"CT-33": {"title": "旧試作", "reason": "不採用", "release_blocker": True}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ledger.check(updated | {"retired": bad})

    def test_refuse(self):
        before = self.before()
        for changes in ({"title": "既存1"}, {"reproduce": "a\n- CT-34　injected"},
                        {"test": "tests/regressions/../bad.py"}, {"release_blocker": "false"},
                        {"status": "resolved"}, {"actual": " "}, {"target": "invalid"},
                        {"test": "tests/regressions/test_absent.py"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                finding.register(self.root, self.data | changes)
            self.assertEqual(before, self.before())

    def test_rollback(self):
        before = self.before()
        original = finding._replace

        def fail(path, content):
            if path == self.path:
                raise OSError("no space")
            original(path, content)

        with patch.object(finding, "_replace", fail), self.assertRaises(OSError):
            finding.register(self.root, self.data)
        self.assertEqual(before, self.before())


if __name__ == "__main__":
    unittest.main()
