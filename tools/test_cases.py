"""Exercise release isolation and query output without changing the ledger."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

import cases


class CasesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        common = dict(id="CT-01", scope="shared", category="tables", tags=["privacy"],
                      priority="P1", status="tested", release_blocker=True, title="表の確認",
                      verification={"unit_test": {"status": "passed"},
                                    "integration_test": {"status": "pending"}})
        cls.rows = [common, common | dict(id="CT-02", scope="word", priority="P0"),
                    common | dict(id="CT-03", scope="pptx", release_blocker=False)]

    def cli(self, *args):
        with patch("cases.load_cases", return_value=self.rows), redirect_stdout(StringIO()) as out:
            code = cases.main([*args, "--json"])
        return code, json.loads(out.getvalue())

    def test_filters(self):
        code, found = self.cli("--scope", "word", "--category", "tables", "--tag", "privacy",
                               "--status", "tested", "--search", "表", "--blockers", "--priority", "P0",
                               "--verification", "unit_test=passed", "--verification", "integration_test=pending")
        self.assertEqual(code, 0)
        self.assertEqual([r["id"] for r in found], ["CT-02"])
        self.assertEqual(self.cli("--search", "ct-02", "--verification", "integration_test=passed"), (0, []))
        self.assertEqual(len(self.cli("--search", "ct-02")[1]), 1)

    def test_summary(self):
        _, report = self.cli("--blockers", "--summary")
        self.assertEqual(report["blockers"], 2)
        self.assertEqual(report["category"], {"tables": 2})
        self.assertEqual(self.cli("--scope", "excel", "--summary")[1]["total"], 0)

    def test_shared_blockers_cannot_be_hidden(self):
        code, result = self.cli("--check-release", "word")
        self.assertEqual(code, 1)
        self.assertEqual([r["id"] for r in result["blockers"]], ["CT-01", "CT-02"])
        self.assertEqual(self.cli("--check-release", "pptx")[0], 1)
        self.rows = self.rows[1:]
        code, result = self.cli("--check-release", "pptx")
        self.assertEqual(code, 0)
        self.assertIn("別途レビュー", result["notice"])

    def test_bad_arguments_or_invalid_ledger(self):
        with redirect_stderr(StringIO()):
            for args in (["--check-release", "word", "--scope", "pptx"],
                         ["--check-release", "word", "--check-release", "pptx"],
                         ["--check-release", "word", "--search", ""],
                         ["--verification", "lean=error"], ["--tag", "missing"]):
                with self.subTest(args=args), self.assertRaises(SystemExit) as err:
                    self.cli(*args)
                self.assertEqual(err.exception.code, 2)
            with patch("cases.check", side_effect=ValueError("invalid")), self.assertRaises(SystemExit) as err:
                cases.main(["--check-release", "word"])
            self.assertEqual(err.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
