"""Run against a private temporary workspace, never the live task board."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from work import ROOT, advance, assign, cancel, catalog, handoff, inputs, locked


class WorkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = {}
        self.file = self.root/"code"
        self.file.write_text("old")
        self.jobs = {k: dict(id=k, priority=p, files=[name], checks=["spec"],
                             goal=k, acceptance="test")
                     for k, p, name in [("later", 1, "code"), ("first", 0, "code"),
                                        ("other", 2, "elsewhere")]}
        self.job = assign(self.root, self.jobs, self.state, ["a", "b"])

    def step(self, action, actor, note="a finding"):
        return advance(self.root, self.job, action, actor, note)

    def test_catalog(self):
        # A completed queue is an empty YAML list, not a broken catalog.
        self.assertIsInstance(catalog(ROOT), dict)
        (self.root/"tracking").mkdir()
        board = self.root/"tracking/work.yaml"
        board.write_text("[]\n")
        self.assertEqual(catalog(self.root), {})
        with self.assertRaisesRegex(ValueError, "no unassigned task"):
            assign(self.root, catalog(self.root), {}, ["a", "b"])
        board.write_text("- id: broken\n  checks: [does-not-exist]\n")
        with self.assertRaisesRegex(ValueError, "unknown check"):
            catalog(self.root)

    def test_formal_and_demo_are_review_inputs(self):
        (self.root/"tracking").mkdir()
        for name in ["formal/Navigation.lean", "demo/demo.css"]:
            (self.root/"tracking/work.yaml").write_text(
                f"- id: scope\n  goal: check\n  priority: 1\n  acceptance: review\n"
                f"  checks: [spec]\n  files: [{name}]\n")
            self.assertEqual(catalog(self.root)["scope"]["files"], [name])
            before = inputs(self.root)
            (self.root/name).parent.mkdir()
            (self.root/name).write_text("changed")
            self.assertNotEqual(inputs(self.root), before)

    def test_conflicts(self):
        self.assertEqual(self.job["task"]["id"], "first")
        self.file.write_text("new")
        self.assertEqual((self.root/self.job["snapshot"]/"code").read_text(), "old")
        for pair in [["a", "c"], ["c", "b"], ["c", "c"]]:
            with self.assertRaises(ValueError):
                assign(self.root, self.jobs, self.state, pair)
        other = assign(self.root, self.jobs, self.state, ["c", "d"])
        self.assertEqual(other["task"]["id"], "other")

    @patch("work.subprocess.run")
    def test_review_and_revision(self, run):
        run.return_value.returncode = 0
        run.return_value.stdout = "PASS"
        with self.assertRaises(ValueError):
            self.step("submit", "a")
        self.file.write_text("one")
        self.step("submit", "a")
        for action, actor, note in [("approve", "a", "ok"), ("approve", "b", " ")]:
            with self.assertRaises(ValueError):
                self.step(action, actor, note)
        self.step("changes", "b")
        with self.assertRaises(ValueError):
            self.step("submit", "a")
        self.file.write_text("two")
        self.step("submit", "a")
        self.file.write_text("three")
        with self.assertRaises(ValueError):
            self.step("approve", "b")
        self.step("changes", "b")
        self.step("submit", "a")
        self.step("approve", "b")
        self.assertEqual(self.job["stage"], "done")
        self.assertEqual(run.call_count, 3)

    @patch("work.subprocess.run")
    def test_failure_and_race(self, run):
        self.file.write_text("change")
        run.return_value.returncode = 1
        run.return_value.stdout = "FAIL"
        with self.assertRaises(ValueError):
            self.step("submit", "a")
        run.return_value.returncode = 0
        def concurrent_edit(*args, **kwargs):
            self.file.write_text("edited during test")
            return run.return_value
        run.side_effect = concurrent_edit
        with self.assertRaises(ValueError):
            self.step("submit", "a")
        self.assertEqual(self.job["stage"], "develop")

    def test_cancel_and_reassign(self):
        cancel(self.state, "first", "developer unavailable")
        new = assign(self.root, self.jobs, self.state, ["a", "c"])
        self.assertEqual(handoff(new)["agent"], "a")
        self.assertEqual(self.job["stage"], "cancelled")
        self.assertEqual(len(self.state), 2)

    @patch("work.subprocess.run")
    def test_recheck_shared_inputs(self, run):
        run.return_value.returncode = 0
        run.return_value.stdout = "PASS"
        self.file.write_text("changed")
        self.step("submit", "a")
        self.assertEqual(handoff(self.job)["agent"], "b")
        (self.root/"web").mkdir()
        (self.root/"web/view.ts").write_text("updated")
        with self.assertRaises(ValueError):
            self.step("approve", "b")
        self.step("recheck", "a")
        self.step("approve", "b")
        self.assertEqual(self.job["stage"], "done")

    def test_transaction_abort(self):
        with locked(self.root) as data:
            data.update(self.state)
        with self.assertRaises(ValueError), locked(self.root) as data:
            data.clear()
            raise ValueError()
        self.assertEqual(json.loads((self.root/"state.json").read_text()), self.state)


if __name__ == "__main__":
    unittest.main()
