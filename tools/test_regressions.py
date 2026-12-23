import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import regressions

from regressions import generate, run, test_path as regression_path, validate


class RegressionTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.name = "tests/regressions/test_probe.py"
        self.path = regression_path(self.root, self.name)
        self.path.parent.mkdir(parents=True)

    def test_assertion_must_fail_then_pass(self):
        for statement, red, green in (("pass", False, True), ("self.fail()", True, False),
                                      ("self.skipTest('skip')", False, False),
                                      ("raise RuntimeError()", False, False)):
            self.path.write_text("import unittest\nclass Probe(unittest.TestCase):\n"
                                 f"    def test_value(self): {statement}\n")
            for before, expected in ((True, red), (False, green)):
                with self.subTest(statement=statement, before=before):
                    if expected:
                        run(self.path, red=before)
                    else:
                        with self.assertRaises(ValueError):
                            run(self.path, red=before)
        self.path.write_text("")
        with self.assertRaises(ValueError):
            run(self.path)

    def test_shared_script_still_validates_each_criterion(self):
        with patch.object(regressions, "run") as run_script, patch.object(regressions, "validate") as check:
            check.side_effect = [self.path, self.path, self.path, ValueError("changed criterion")]
            rows = [dict(regression_test=self.name, id=n) for n in range(2)]
            regressions.run_registered(rows)
            run_script.assert_called_once_with(self.path)
            self.assertEqual(check.call_count, 2)
            with self.assertRaisesRegex(ValueError, "changed criterion"):
                regressions.run_registered(rows)
            run_script.assert_called_once_with(self.path)

    def test_generated_literals_and_drift(self):
        generate(self.path, {"body": "'\nraise RuntimeError()", "text": "a"})
        self.assertNotIn("boundaries", self.path.read_text())
        self.assertIn("src/rebuild/Cargo.toml", self.path.read_text())
        compile(self.path.read_text(), self.name, "exec")
        digest = hashlib.sha256(self.path.read_bytes()+b"\0a").hexdigest()
        row = dict(id="CT-x", regression_test=self.name, regression_digest=digest,
                   resolution={"criterion": "a"})
        validate(row, self.root)
        self.path.write_text("pass")
        with self.assertRaises(ValueError):
            validate(row, self.root)
        with self.assertRaises(ValueError):
            regression_path(self.root, "tests/regressions/../../test_probe.py")


if __name__ == "__main__":
    unittest.main()
