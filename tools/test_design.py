import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from check_design import DOCUMENT, check
from work import advance, assign, catalog


class DesignTest(unittest.TestCase):
    def test_missing_duplicate_and_broken(self):
        text = DOCUMENT.read_text()
        check(text)
        for changed in (text.replace("| G2 |", "| G1 |"),
                        text.replace("| X02 |", "| X99 |"),
                        text + "\n[bad](../../outside.md)"):
            with self.assertRaises(ValueError):
                check(changed)

    def test_milestones_and_rules(self):
        text = DOCUMENT.read_text()
        for old, new in (("| 試作前 |", "| 形式別評価 |"), ("| W01、W02 |", "| W01、X02 |"),
                         ("| P01 |\n", "| P99 |\n"), ("| X-VALUE |", "| UNKNOWN |")):
            with self.subTest(old=old):
                self.assertIn(old, text)
                with self.assertRaises(ValueError):
                    check(text.replace(old, new))

    def test_assignment_cannot_escape_docs(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            (root / "tracking").mkdir()
            (root / "tracking/work.yaml").write_text(
                "- {id: design, priority: 1, files: [docs/../private.md], goal: design, acceptance: review}")
            with self.assertRaises(ValueError):
                catalog(root)

    def test_dependency_edit_blocks_approval(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            (root / "docs").mkdir()
            (root / "tracking").mkdir()
            (root / "tracking/work.yaml").write_text(
                "- {id: design, priority: 1, files: [docs/a.md], goal: design, acceptance: review}")
            (root / "docs/a.md").write_text("draft")
            tasks = catalog(root)
            self.assertIn("design", tasks["design"]["checks"])
            row = assign(root, tasks, {}, ["author", "reviewer"])
            (root / "docs/a.md").write_text("revised")
            with patch("work.run_checks", return_value=unittest.mock.Mock(returncode=0, stdout="ok")):
                advance(root, row, "submit", "author", "ready")
            (root / "docs/source.md").write_text("new assumption")
            with self.assertRaises(ValueError):
                advance(root, row, "approve", "reviewer", "stale")


if __name__ == "__main__":
    unittest.main()
