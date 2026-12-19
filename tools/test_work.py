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
        for name in ["formal/Navigation.lean", "demo/demo.css", "tracking/cases.yaml", "tracking/categories.yaml"]:
            (self.root/"tracking/work.yaml").write_text(
                f"- id: scope\n  goal: check\n  priority: 1\n  acceptance: review\n"
                f"  checks: [spec]\n  files: [{name}]\n")
            self.assertEqual(catalog(self.root)["scope"]["files"], [name])
            before = inputs(self.root)
            (self.root/name).parent.mkdir(exist_ok=True)
            (self.root/name).write_text("changed")
            self.assertNotEqual(inputs(self.root), before)

    @patch("work.load_cases")
    def test_linked_tasks(self, records):
        records.return_value = [
            dict(id="CT-01", scope="pptx", category="tables", priority="P2", release_blocker=False),
            dict(id="CT-02", scope="word", category="visibility", priority="P0", release_blocker=True),
        ]
        (self.root/"tracking").mkdir()
        board = self.root/"tracking/work.yaml"
        original = [
            dict(self.jobs["later"], files=["web/manual.ts"]),
            dict(self.jobs["other"], files=["web/other.ts"], cases=["CT-02"]),
            dict(id="both", files=["web/both.ts"], cases=["CT-01", "CT-02"],
                 checks=["spec"], goal="both", acceptance="both"),
        ]
        board.write_text(json.dumps(original))
        tasks = catalog(self.root)
        self.assertEqual(tasks["both"]["priority"], 0)
        self.assertEqual(tasks["other"]["priority"], 2)
        self.assertNotIn("cases", tasks["later"])
        self.assertEqual(catalog(self.root, scope="word", category="tables"), {})
        self.assertEqual(catalog(self.root, scope="pptx", blockers=True), {})
        self.assertEqual(list(catalog(self.root, category="tables")), ["both"])
        matches = catalog(self.root, scope="word", category="visibility", blockers=True)
        selected = assign(self.root, matches, self.state, ["c", "d"])
        self.assertEqual(selected["task"]["id"], "both")
        self.assertEqual(selected["task"]["cases"], ["CT-01", "CT-02"])
        selected["stage"] = "review"
        with self.assertRaisesRegex(ValueError, "no unassigned"):
            assign(self.root, matches, self.state, ["e", "f"])
        selected["stage"] = "done"
        self.assertEqual(assign(self.root, matches, self.state, ["e", "f"])["task"]["id"], "other")
        self.assertEqual(json.loads(board.read_text()), original)

    @patch("work.load_cases", return_value=[])
    def test_invalid_link(self, records):
        (self.root/"tracking").mkdir()
        board = self.root/"tracking/work.yaml"
        task = dict(self.jobs["later"], files=["web/task.ts"])
        for cases in ([], None, "CT-01", ["CT-01", "CT-01"], [{}], ["CT-999"]):
            board.write_text(json.dumps([dict(task, cases=cases)]))
            with self.subTest(cases=cases), self.assertRaisesRegex(ValueError, "case"):
                catalog(self.root)
        board.write_text("[]")
        for bad in ({"scope": "wrong"}, {"category": "wrong"}):
            with self.assertRaisesRegex(ValueError, "unknown"):
                catalog(self.root, **bad)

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

    @patch("work.subprocess.run")
    def test_omitted_checks_and_unlisted_changes(self, run):
        run.return_value.returncode = 0
        run.return_value.stdout = "PASS"
        (self.root/"tracking").mkdir()
        board = self.root/"tracking/work.yaml"
        task = dict(self.jobs["later"], files=["tests/word/reader.rs"])
        del task["checks"]
        board.write_text(json.dumps([task]))
        self.assertEqual(catalog(self.root)["later"]["checks"], ["word"])
        self.file.write_text("new")
        extra = self.root/"tests/word/word.ts"
        extra.parent.mkdir(parents=True)
        extra.write_text("new")
        self.step("submit", "a")
        self.assertEqual(self.job["changed"], ["tests/word/word.ts"])
        self.assertIn("word", run.call_args.args[0])
        extra.unlink()
        with self.assertRaises(ValueError):
            self.step("approve", "b")

    @patch("work.subprocess.run")
    def test_failed_recheck_invalidates_approval(self, run):
        run.return_value.stdout = "PASS"
        run.return_value.returncode = 0
        self.file.write_text("new")
        self.step("submit", "a")
        run.return_value.returncode = 1
        for attempt in range(3):
            with self.assertRaisesRegex(ValueError, "checks failed"):
                self.step("recheck", "a")
            with self.assertRaisesRegex(ValueError, "failed recheck"):
                self.step("approve", "b")
            self.assertEqual(handoff(self.job)["next"], "escalate" if attempt == 2 else "recheck")
        run.return_value.returncode = 0
        self.step("recheck", "a")
        self.step("approve", "b")

    def test_transaction_abort(self):
        with locked(self.root) as data:
            data.update(self.state)
        with self.assertRaises(ValueError), locked(self.root) as data:
            data.clear()
            raise ValueError()
        self.assertEqual(json.loads((self.root/"state.json").read_text()), self.state)


if __name__ == "__main__":
    unittest.main()
