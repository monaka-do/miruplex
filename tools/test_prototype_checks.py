import unittest

from prototype_checks import FORMATS, verify_tests
from verify import SUITES


class ExecutionTest(unittest.TestCase):
    def test_missing_ignored_and_inconsistent(self):
        success = "test ooxml::part::c01_ids ... ok\ntest result: ok. 1 passed; 0 failed; 0 ignored;"
        self.assertEqual(verify_tests(success, ("c01",)), {"c01": 1})
        for bad in ("", "test result: ok. 0 passed; 0 failed; 0 ignored;",
                    success.replace("... ok", "... ignored"),
                    success.replace("1 passed", "2 passed"),
                    success.replace("c01_ids", "other_c01_ids")):
            with self.subTest(output=bad), self.assertRaises(ValueError):
                verify_tests(bad, ("c01",))
        with self.assertRaises(ValueError):
            verify_tests(success, ("c01", "c02"))

    def test_each_format_needs_success_and_rejection(self):
        def report(names):
            return "".join(f"test {n} ... ok\n" for n in names) + (
                f"test result: ok. {len(names)} passed; 0 failed; 0 ignored;")

        for group, module in FORMATS.items():
            names = [f"ooxml::{module}::tests::{group}_{case}_sample"
                     for case in ("ok", "reject")]
            self.assertEqual(verify_tests(report(names), (group,)), {group: 2})
            for bad in (names[:1], names[1:], names * 2,
                        [names[0], names[1].replace(module, "other")]):
                with self.subTest(names=bad), self.assertRaises(ValueError):
                    verify_tests(report(bad), (group,))

    def test_default_policy_exercises_every_group(self):
        names = [f"ooxml::tests::{group}_sample"
                 for group in ("c01", "c02", "c03", "c04", "integration")]
        names.extend(f"ooxml::{module}::{group}_{case}_sample"
                     for module, group in (("word", "w01"), ("excel", "x01"), ("slides", "p01"),
                                           ("visibility", "w02"), ("values", "x02"), ("scene", "p02"),
                                           ("parts", "implicit"))
                     for case in ("ok", "reject"))

        def run(selected):
            return verify_tests("".join(f"test {name} ... ok\n" for name in selected)
                                + f"test result: ok. {len(selected)} passed; 0 failed; 0 ignored;")

        run(names)
        for missing in names:
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                run([name for name in names if name != missing])

    def test_checked_on_rust_changes(self):
        commands = SUITES["rust"]
        self.assertTrue(any("tools/prototype_checks.py" in command for command in commands))
        self.assertTrue(any({"ooxml-prototype", "wasm32-unknown-unknown"} <= set(command)
                            for command in commands))


if __name__ == "__main__":
    unittest.main()
