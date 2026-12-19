import unittest

from check_policy import required_checks
from verify import BROWSER, SUITES


class PolicyTest(unittest.TestCase):
    def test_isolated_and_shared_inputs(self):
        for path in ("tests/word/reader.rs", "tests/word/word.ts", "tests/word/preflight.py"):
            self.assertEqual(required_checks([path], []), ["word"])
        for path in ("src/error.rs", "src/package.rs", "src/opc.rs", "Cargo.toml", "Cargo.lock"):
            self.assertEqual(set(required_checks([path], [])), {"rust", "build", "pptx_browser", "word"})

    def test_union_independent_of_order_and_duplicates(self):
        paths = ["tracking/cases.yaml", "tools/work.py", "web/main.ts", "web/main.ts"]
        rows = [{"scope": "word"}, {"scope": "pptx", "category": "charts"}]
        checks = required_checks(paths, rows)
        self.assertEqual(checks, required_checks(paths[::-1], rows[::-1]))
        self.assertEqual(len(checks), len(set(checks)))
        self.assertTrue({"word", "spec", "work", "node", "build", "charts_browser", "pptx_browser"} <= set(checks))

    def test_registered_suites(self):
        for path, check in (("tests/gradient_browser.py", "gradient_browser"),
                            ("tests/word/timing.py", "word_timing"),
                            ("tests/word/test_timing.py", "word_timing"),
                            ("src/pptx/render/text.rs", "wrap_browser"),
                            ("src/pptx/render/effects.rs", "depth_browser"),
                            ("src/pptx/render/charts/chart.rs", "plots_browser"),
                            ("tools/investigate.py", "investigation"), ("demo/demo.css", "demo"),
                            ("tests/build.test.mjs", "node"), ("tracking/categories.yaml", "spec")):
            checks = required_checks([path], [])
            self.assertIn(check, checks)
            self.assertTrue(set(checks) <= set(SUITES) | set(BROWSER))

    def test_unknown_scope_or_location(self):
        for scope in ("excel", "unregistered", None):
            with self.assertRaises(ValueError):
                required_checks(["tools/work.py"], [{"scope": scope}])
        for path in ("unknown/file", "/src/lib.rs", "tests/../web/main.ts"):
            with self.assertRaises(ValueError):
                required_checks([path], [])


if __name__ == "__main__":
    unittest.main()
