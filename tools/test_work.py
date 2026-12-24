"""Run against a private temporary workspace, never the live task board."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import work
from harness.test_h21 import StopPolicy, OfficePolicy, FidelityPolicy, OrderPin
from harness import output
from work import ROOT, advance, assign, cancel, catalog, handoff, inputs, locked


class OutputTest(unittest.TestCase):
    def test_roundtrip(self):
        payload = dict(task="作業", history=[], proofs=[None, False, {"note": "a b"}])
        self.assertEqual(output.dumps(payload), '{"task":"作業","history":[],"proofs":[null,false,{"note":"a b"}]}')
        self.assertEqual(output.dumps(payload, True), json.dumps(payload, ensure_ascii=False, indent=2))
        for pretty in (False, True):
            self.assertEqual(json.loads(output.dumps(payload, pretty)), payload)
        empty = dict(active_and_done={}, pending=[], proposals=[])
        self.assertEqual(output.status(empty, brief=True), empty)

    def test_active(self):
        for stage, agent in (("develop", "d"), ("review", "r"), ("revise", "d")):
            job = dict(task=dict(id="task"), dev="d", reviewer="r", stage=stage,
                       history=[], baseline={"x": "digest", "y": "hash"})
            full = dict(active_and_done={"task": job}, pending=[], proposals=[])
            brief = output.status(full, brief=True)["active_and_done"]["task"]
            self.assertEqual((brief["next"], brief["agent"]), (stage, agent))
            detail = output.status(full, task="task")["active_and_done"]["task"]
            self.assertNotIn("baseline", detail)
            self.assertEqual(detail["baseline_files_omitted"], 2)
            self.assertIn("baseline", output.status(full)["active_and_done"]["task"])

    def test_views(self):
        team = [dict(id="unit", dev="a", reviewer="b", files=["x"])]
        row = dict(task=dict(id="one", subtasks=team, cases=["A"]), dev="d", reviewer="r",
                   stage="review", checks="PASS | checks.log", history=[dict(action="check_failed", reason="failed")])
        archive = dict(row, stage="cancelled", history=[dict(action="cancel", note="理由")])
        jobs = {"one": row, "archive/old": archive, "blocked": dict(row, history=row["history"]*3)}
        for i in range(25):
            jobs[str(i)] = dict(row, stage="done", task=dict(id=str(i)), history=[], initial="x"*500)
        held = dict(id="p", task="one", status="deferred", history=[dict(reason="保留")],
                    scores=dict(expected=dict(total=75, source="proof", critical="安全性")))
        other = dict(id="q", task="two", status="open", cases=["A"])
        due = dict(expected=["q"], actual=["closed"])
        full = dict(active_and_done=jobs, pending=["two"], proposals=[held, other, dict(other, id="z", cases=[])],
                    scores_due=due, open_by_category={"機能": 3})
        before = output.dumps(full)
        brief = output.status(full, brief=True)
        self.assertLess(len(output.dumps(brief)), len(before))
        rows = brief["active_and_done"]
        self.assertEqual(rows.keys(), jobs.keys())
        self.assertEqual(rows["one"]["next"], "recheck")
        self.assertEqual(rows["one"]["agent"], "d")
        self.assertNotIn("checks", rows["one"])
        self.assertEqual(rows["one"]["last_successful_checks"], row["checks"])
        self.assertEqual(rows["one"]["subtasks"], team)
        self.assertEqual(rows["blocked"]["next"], "escalate")
        self.assertEqual(rows["blocked"]["failed_checks"], 3)
        self.assertEqual(rows["archive/old"]["last"]["note"], "理由")
        self.assertEqual(rows["0"]["checks"], row["checks"])
        self.assertEqual(brief["scores_due"], due)
        self.assertEqual(brief["pending"], ["two"])
        proposal = brief["proposals"][0]
        self.assertEqual(proposal["last"]["reason"], "保留")
        self.assertEqual(proposal["assessment"]["critical"], "安全性")
        self.assertEqual(proposal["sources"]["expected"], "proof")
        detail = output.status(full, task="archive/old")
        self.assertEqual(detail["active_and_done"], {"archive/old": archive})
        self.assertEqual(detail["proposals"], [held, other])
        self.assertEqual(output.status(full, task="two")["pending"], ["two"])
        with self.assertRaises(ValueError):
            output.status(full, task="archive/missing")
        self.assertEqual(output.dumps(output.status(full)), before)


class ObservationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.engine = self.root/'src/rebuild/src/example.rs'
        self.engine.parent.mkdir(parents=True)
        self.engine.write_text('old')
        self.name = 'tests/rebuild/observations/example.json'
        self.path = self.root/self.name
        self.path.parent.mkdir(parents=True)
        self.test = self.root/'tests/rebuild/e5.py'
        self.test.write_text('safety')
        self.data = dict(kind='observation', reason='Implement valid paragraph end properties',
                         safety=dict(external='no fetching', scripts='inert', privacy='hidden stays hidden',
                                     resources='same budget'),
                         changes=[dict(case='Strict/P1', spec='ISO/IEC 29500-1 §21.1.2.2.3',
                                       before='unsupported', after='strict')])
        self.task = dict(id='example', files=['src/rebuild/src/example.rs', self.name],
                         priority=1, goal='g', acceptance='a', checks=['rebuild'])
        self.row = self.assign()
        self.engine.write_text('new')
        self.path.write_text(json.dumps(self.data))
        self.runner = patch('work.run_checks', return_value=SimpleNamespace(returncode=0, stdout='pass'))
        self.run_checks = self.runner.start()
        self.addCleanup(self.runner.stop)

    def assign(self):
        return assign(self.root, {'example': self.task}, {}, ['dev', 'peer'])

    def step(self, action='submit', actor='dev', **kw):
        return advance(self.root, self.row, action, actor, 'checked rendering and denial controls', **kw)

    def test_reviewed_read_promotes_only_after_independent_safety_check(self):
        from harness import read_gate
        self.path.unlink()
        for f in (read_gate.LEDGER, 'tests/fixtures/a1/summary.json'):
            (self.root/f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT/f, self.root/f)
        self.row = self.assign()
        self.engine.write_text("fixed")
        gate = read_gate.policy(self.root)
        candidates = gate.inputs - gate.required - gate.protected.keys()
        if not candidates:
            self.skipTest("all eligible reads promoted")
        new = sorted(candidates)[:1]
        self.run_checks.return_value.new_reads = new
        self.step()
        self.assertEqual(handoff(self.row)['new_reads'], new)
        for actor, safety in [('peer', False), ('dev', True)]:
            with self.assertRaises(ValueError):
                self.step('approve', actor, confirm_safety=safety)
        self.assertEqual(read_gate.policy(self.root).limit, gate.limit)
        self.step('approve', 'peer', confirm_safety=True)
        self.assertEqual(self.row['stage'], 'done')
        self.assertEqual(read_gate.policy(self.root).limit, gate.limit-1)
        self.assertEqual(read_gate.history(self.root)[-1]['evidence'],self.row['inputs'])

    def test_block_without_basis(self):
        for kind in ('iso', 'office', 'safety', 'unknown'):
            self.path.write_text(json.dumps(dict(self.data, kind=kind)))
            with self.assertRaises(ValueError):
                self.step(allow_protected='no bypass')
        change = self.data['changes'][0]
        for bad in [dict(spec=''), dict(spec='ISO/IEC 29500-1 §18.3.1.81'), dict(after='invalid'),
                    dict(before='strict'), dict(case='Transitional/X3'), dict(case='Strict/unsafe')]:
            self.path.write_text(json.dumps(dict(self.data, changes=[dict(change, **bad)])))
            with self.assertRaises(ValueError):
                self.step()
        for bad in [dict(safety={}), dict(reason=' '), dict(review={}), dict(changes=[change, change])]:
            self.path.write_text(json.dumps(dict(self.data, **bad)))
            with self.assertRaises(ValueError):
                self.step()
        self.run_checks.assert_not_called()


    def test_word_final_section(self):
        from harness import observations
        for case in ('W9', 'W10'):
            change = dict(self.data['changes'][0], case='Strict/' + case)
            for clause in ('17.6.18', '17.6.17'):
                change['spec'] = 'ISO/IEC 29500-1 §' + clause
                raw = json.dumps(dict(self.data, changes=[change]))
                if clause == '17.6.18':
                    with self.assertRaisesRegex(ValueError, 'incorrect clause'):
                        observations.read(raw, draft=True)
                else:
                    observations.read(raw, draft=True)

    def test_control_and_deletion_cannot_be_overridden(self):
        self.test.write_text('changed')
        with self.assertRaisesRegex(ValueError, 'separate protected'):
            self.step(allow_protected='manual')
        self.row = self.assign()
        self.path.unlink()
        with self.assertRaisesRegex(ValueError, 'assigned record'):
            self.step(allow_protected='manual')
        self.run_checks.assert_not_called()

    def test_failed_checks_no_approval(self):
        self.run_checks.return_value.returncode = 1
        with self.assertRaises(work.CheckFailed):
            self.step()
        with self.assertRaises(ValueError):
            self.step('approve', 'peer', confirm_safety=True)
        self.assertNotIn('review', json.loads(self.path.read_text()))

    def test_review_exact_inputs(self):
        self.step()
        with self.assertRaisesRegex(ValueError, 'confirm-safety'):
            self.step('approve', 'peer')
        with self.assertRaisesRegex(ValueError, 'current reviewer'):
            self.step('approve', 'dev', confirm_safety=True)
        self.engine.write_text('later')
        with self.assertRaisesRegex(ValueError, 'inputs changed'):
            self.step('approve', 'peer', confirm_safety=True)
        self.assertEqual(self.row['stage'], 'review')

    def test_git_and_replay(self):
        import os
        import subprocess
        from harness import observations

        def git(*args):
            return subprocess.check_output(['git', *args], cwd=self.root, text=True)

        git('init', '-q')
        self.step()
        base = {('Strict', 'P1'): 'unsupported'}
        with patch.dict(os.environ, {observations.DRAFT: ''}):
            with self.assertRaises(ValueError):
                observations.apply(self.root, base.copy())
        with patch.dict(os.environ, {observations.DRAFT: self.run_checks.call_args.kwargs['draft']}):
            trial = base.copy()
            observations.apply(self.root, trial)
            self.assertEqual(trial[('Strict', 'P1')], 'strict')
        self.step('changes', 'peer')
        self.path.write_text(json.dumps(dict(self.data, reason='new controls')))
        self.step()
        with patch('harness.observations.subprocess.run', side_effect=OSError('index locked')):
            with self.assertRaises(OSError):
                self.step('approve', 'peer', confirm_safety=True)
        self.assertEqual(self.row['stage'], 'review')
        self.assertNotIn('review', json.loads(self.path.read_text()))
        self.step('approve', 'peer', confirm_safety=True)
        self.assertEqual(self.row['stage'], 'done')
        self.assertEqual(git('diff', '--cached', '--name-only').splitlines(), [self.name])
        git('-c', 'user.name=Reviewer', '-c', 'user.email=test@example.invalid',
            '-c', 'commit.gpgsign=false', 'commit', '-qm', 'example')
        approved = json.loads(git('show', 'HEAD:' + self.name))
        self.assertEqual(approved['review']['reviewer'], 'peer')
        self.assertEqual(approved['review']['inputs'], self.row['inputs'])
        self.assertEqual(len(approved['review']['returns']), 1)
        for patch_review in (dict(inputs='?'), dict(reviewer=' dev'), dict(reviewer='dev'),
                             dict(checks=['spec']), dict(returns=None), dict(safe=False),
                             dict(decision='rejected'), dict(reason='')):
            invalid = dict(approved, review=dict(approved['review'], **patch_review))
            with self.assertRaisesRegex(ValueError, 'stale review'):
                observations.read(json.dumps(invalid), draft=False)
        observations.apply(self.root, base)
        self.assertEqual(base[('Strict', 'P1')], 'strict')
        with self.assertRaises(ValueError):
            observations.apply(self.root, base)
        approved['reason'] = 'unreviewed'
        self.path.write_text(json.dumps(approved))
        with self.assertRaisesRegex(ValueError, 'stale review'):
            observations.apply(self.root, {})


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

    def step(self, action, actor, note="a finding", **options):
        return advance(self.root, self.job, action, actor, note, **options)

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="PASS"))
    def test_protected_assignment(self, run):
        for name, original, edit in [
            ("tools/verify.py", "SUITES = {'unit': ['test']}\n", "SUITES = {}\n"),
            ("tests/old.py", "assert value == 1\n", "# removed\n"),
            ("tools/work.py", "old", "new"),
            ("tools/check_policy.py", "old", "new"),
            ("tools/harness/nested/example.py", "old", "new"),
        ]:
            with self.subTest(name=name):
                path = self.root/name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text(original)
                task = dict(self.jobs["first"], files=[name])
                row = assign(self.root, {"first": task}, {}, ["a", "b"])
                path.write_text(edit)
                with self.assertRaisesRegex(ValueError, "--allow-protected"):
                    advance(self.root, row, "submit", "a", "test")
                self.assertEqual(row["history"], [])
                self.assertEqual(row["attempts"], 0)
                run.assert_not_called()

    def test_empty_suite_cannot_be_approved(self):
        # Disposable harness: a failing synthetic suite must not be removed.
        verifier = self.root / "tools/verify.py"
        verifier.parent.mkdir()
        verifier.write_text("SUITES = {'spec': 1}\nraise SystemExit(sum(SUITES.values()))\n")
        task = dict(self.jobs["first"], files=["tools/verify.py"])
        row = assign(self.root, {"first": task}, {}, ["a", "b"])
        verifier.write_text("SUITES = {}\nraise SystemExit(sum(SUITES.values()))\n")
        with self.assertRaisesRegex(ValueError, "--allow-protected"):
            advance(self.root, row, "submit", "a", "submitted")
            advance(self.root, row, "approve", "b", "approved")
        self.assertEqual(row["stage"], "develop")

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="PASS"))
    def test_unassigned_paths_and_new_assigned_test(self, run):
        extra = self.root / "README.md"
        extra.write_text("before")
        added = self.root / "tests/new.py"
        added.parent.mkdir()
        task = dict(self.jobs["first"], files=["tests/new.py"])
        row = assign(self.root, {"first": task}, {}, ["a", "b"])
        added.write_text("assert True")
        extra.unlink()
        with self.assertRaisesRegex(ValueError, "--allow-protected"):
            advance(self.root, row, "submit", "a", "out of scope")
        extra.write_text("before")
        advance(self.root, row, "submit", "a", "new test")
        run.assert_called_once()

    def test_d1_frozen_paths(self):
        (self.root / "tracking").mkdir()
        for name in ("src/ooxml", "src/ooxml.rs", "src/ooxml/mod.rs", "src/ooxml/word/new.rs"):
            task = dict(self.jobs["later"], files=[name])
            (self.root / "tracking/work.yaml").write_text(json.dumps([task]))
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "D1"):
                catalog(self.root)
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "D1"):
                assign(self.root, {"later": task}, {}, ["dev", "review"])

    @patch("work.subprocess.run")
    def test_d1_unlisted_change(self, run):
        run.return_value = SimpleNamespace(returncode=0, stdout="PASS")
        self.file.write_text("new")
        extra = self.root / "src/ooxml/extra.rs"
        extra.parent.mkdir(parents=True)
        extra.write_text("drift")
        with self.assertRaisesRegex(ValueError, "D1"):
            self.step("submit", "a")
        run.assert_not_called()
        self.assertEqual(self.job["stage"], "develop")

    def test_d1_frozen_snapshot(self):
        work.verify_frozen_ooxml(ROOT)
        frozen = self.root / "src/ooxml"
        shutil.copytree(ROOT / "src/ooxml", frozen)
        work.verify_frozen_ooxml(self.root)
        for name in ("mod.rs", "word/new.rs", "../ooxml.rs"):
            with self.subTest(name=name):
                path = frozen / name
                path.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "D1"):
                    work.verify_frozen_ooxml(self.root)
                path.unlink()
                if name == "mod.rs":
                    with self.assertRaisesRegex(ValueError, "D1"):
                        work.verify_frozen_ooxml(self.root)
                    path.symlink_to(ROOT / "src/ooxml/mod.rs")
                    with self.assertRaisesRegex(ValueError, "D1"):
                        work.verify_frozen_ooxml(self.root)
                    path.unlink()
                    shutil.copyfile(ROOT / "src/ooxml/mod.rs", path)

    def test_old_board_cannot_restore_archived_checks(self):
        (self.root / "tracking").mkdir()
        task = dict(self.jobs["later"], files=["src/rebuild/src/xml.rs"],
                    checks=["preview", "word", "excel", "rust", "pptx_browser", "work"])
        (self.root / "tracking/work.yaml").write_text(json.dumps([task]))
        self.assertEqual(catalog(self.root)["later"]["checks"], ["rebuild", "work"])

    @patch("work.subprocess.run")
    def test_h01_unlisted_shared_change(self, run):
        # A task declared only for Excel acquires a new shared file before submit.
        run.return_value.returncode = 0
        run.return_value.stdout = "PASS"
        (self.root / "tracking").mkdir()
        (self.root / "tracking/work.yaml").write_text(
            "- {id: excel, priority: 1, goal: test, acceptance: checked, files: [tests/excel/contract.py]}")
        job = assign(self.root, catalog(self.root), {}, ["dev", "review"])
        self.assertEqual(job["task"]["checks"], ["rebuild"])
        for name in ("tests/excel/contract.py", "src/rebuild/src/xml.rs"):
            file = self.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("new")
        advance(self.root, job, "submit", "dev", "check actual diff", allow_protected="shared XML change")
        self.assertIn("src/rebuild/src/xml.rs", job["changed"])
        self.assertEqual(run.call_args.args[0][2:], ["rebuild"])

    def test_h01_catalog_paths(self):
        (self.root / "tracking").mkdir()
        board = self.root / "tracking/work.yaml"

        def checks(name):
            board.write_text(json.dumps([dict(self.jobs["later"], files=[name])]))
            return set(catalog(self.root)["later"]["checks"])

        for name in ("Cargo.toml", "Cargo.lock", "build.rs", "rust-toolchain.toml",
                     "package.json", "package-lock.json", "tsconfig.json",
                     "spec/ooxml/nested/types.yaml", "src/rebuild/src/lib.rs"):
            with self.subTest(name=name):
                self.assertIn("rebuild", checks(name))
                before = inputs(self.root)
                (self.root / name).parent.mkdir(parents=True, exist_ok=True)
                (self.root / name).write_text("changed")
                self.assertNotEqual(inputs(self.root), before)
        for name in ("unknown.json", "spec/unknown.yaml", "spec/ooxml-other/n.yaml",
                     "spec/ooxml/../unknown.yaml", "Cargo.toml/x"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "invalid file path"):
                checks(name)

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
        self.step("submit", "a", override="resolved both findings")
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

    def test_cancel_and_reassign_below_limit(self):
        cancel(self.state, "first", "developer unavailable")
        new = assign(self.root, self.jobs, self.state, ["a", "c"])
        self.assertEqual(handoff(new)["agent"], "a")
        self.assertEqual(self.job["stage"], "cancelled")
        self.assertEqual(len(self.state), 2)

    def test_legacy_cancel_history(self):
        # Original state files have one record per archive, no aggregate counter.
        old = dict(self.job, stage="cancelled", history=[dict(action="cancel")])
        for key in ("attempts", "max_attempts", "baseline"):
            del old[key]
        (self.root/"state.json").write_text(json.dumps({f"archive/{i}": old for i in range(4)}))
        with locked(self.root) as state:
            row = assign(self.root, self.jobs, state, ["a", "b"])
            self.assertEqual(row["attempts"], 4)
            self.assertEqual(cancel(state, "first", "stop")["stage"], "blocked")
        with locked(self.root) as state:
            self.assertEqual(state["first"]["attempts"], 5)
            with self.assertRaises(ValueError):
                cancel(state, "first", "cannot clear blocked")
            # The blocked job must not reserve its pair or its file.
            self.assertEqual(assign(self.root, self.jobs, state, ["a", "b"])["task"]["id"], "later")

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=1, stdout="FAIL"))
    def test_checks_and_cancellations_share_limit(self, run):
        self.file.write_text("change")
        with self.assertRaises(work.CheckFailed):
            self.step("submit", "a")
        cancel(self.state, "first", "retry")
        self.job = assign(self.root, self.jobs, self.state, ["a", "b"])
        self.assertEqual(self.job["attempts"], 2)
        self.file.write_text("new")
        for _ in range(3):
            with self.assertRaises(work.CheckFailed):
                self.step("submit", "a")
        self.assertEqual(self.job["stage"], "blocked")
        with self.assertRaises(ValueError):
            self.step("submit", "a")
        self.assertEqual(run.call_count, 4)

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok"))
    def test_last_success_allows_review_only(self, run):
        for decision, expected in (("approve", "done"), ("changes", "blocked")):
            state = {}
            job = assign(self.root, self.jobs, state, ["a", "b"], max_attempts=1)
            self.file.write_text(decision)
            advance(self.root, job, "submit", "a", "last try")
            with self.assertRaisesRegex(ValueError, "attempt limit"):
                advance(self.root, job, "recheck", "a", "extra check")
            advance(self.root, job, decision, "b", "review")
            self.assertEqual(job["stage"], expected)
        self.assertEqual(run.call_count, 2)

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
        self.step("recheck", "a", allow_protected="shared view updated")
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
        self.assertEqual(catalog(self.root)["later"]["checks"], ["rebuild"])
        self.file.write_text("new")
        extra = self.root/"tests/word/word.ts"
        extra.parent.mkdir(parents=True)
        extra.write_text("new")
        self.step("submit", "a", allow_protected="test and work list changes")
        self.assertEqual(self.job["changed"], ["tests/word/word.ts"])
        self.assertIn("rebuild", run.call_args.args[0])
        self.assertNotIn("word", run.call_args.args[0])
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
        self.step("recheck", "a", override="failure corrected")
        self.step("approve", "b")

    def test_transaction_abort(self):
        with locked(self.root) as data:
            data.update(self.state)
        with self.assertRaises(ValueError), locked(self.root) as data:
            data.clear()
            raise ValueError()
        self.assertEqual(json.loads((self.root/"state.json").read_text()), self.state)



class ProposalTest(unittest.TestCase):
    forecast = ("--metric", "失敗数", "--predicted", "0", "--method", "再試験")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root/"tracking").mkdir()
        shutil.copytree(ROOT / "src/ooxml", self.root / "src/ooxml")
        self.source = self.root/"tools/demo.py"
        self.source.parent.mkdir()
        self.source.write_text("old")
        (self.root/"tracking/work.yaml").write_text(json.dumps([
            dict(id=key, priority=i, goal="test", acceptance="check",
                 files=[file], checks=["work"])
            for i, (key, file) in enumerate([
                ("one", "tools/demo.py"), ("two", "tools/demo.py"), ("three", "tools/other.py")])
        ]))
        self.assertIn("改善提案｜", self.cli("assign", "dev", "peer")["proposal_prompt"])

    def cli(self, *args):
        from io import StringIO
        from work import main
        with patch("work.ROOT", self.root), patch("sys.argv", ["work", *args]), \
                patch("sys.stdout", new_callable=StringIO) as output:
            main()
            return json.loads(output.getvalue())

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok"))
    def test_evidence_submit_and_recheck(self, run):
        self.source.write_text("new")
        (self.root/"tools/evidence_policy.json").write_text('{"max_bytes": 1, "allow": []}')
        sample = self.root/"evidence/demo.txt"
        sample.parent.mkdir()
        flags = ("--allow-protected", "synthetic evidence")
        for action in ("submit", "recheck"):
            sample.write_text("ab")
            with self.assertRaisesRegex(work.CheckFailed, "2 bytes exceeds 1"):
                self.cli(action, "one", "dev", "retry", *flags)
            sample.write_text("a")
            if action == "recheck":
                with self.assertRaisesRegex(ValueError, "failed recheck"):
                    self.cli("approve", "one", "peer", "review")
            self.cli(action, "one", "dev", "retry", *flags)
        self.cli("approve", "one", "peer", "review")
        self.assertEqual(run.call_count, 2)
        state = json.loads((self.root/"target/work/state.json").read_text())
        row = state["one"]
        self.assertEqual(row["attempts"], 4)
        self.assertEqual([event["suites"] for event in row["history"]
                          if event["action"] == "check_failed"], [["evidence"], ["evidence"]])

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok"))
    def test_note_file_history(self, run):
        from io import StringIO
        note = "  ' 引用 \" $() $(echo x)\r\n次の行\n"
        path = self.root/"target/reply.txt"
        path.write_bytes(note.encode("utf-8"))
        self.source.write_text("new")
        self.cli("submit", "one", "dev", "--note-file", str(path))
        with patch("sys.stdin", StringIO(note)):
            self.cli("recheck", "one", "dev", "--note-file", "-")
        self.cli("changes", "one", "peer", "--note-file", str(path))
        self.source.write_text("revised")
        self.cli("submit", "one", "dev", "legacy")
        self.cli("approve", "one", "peer", "--note-file", str(path))
        self.cli("assign", "dev", "peer")
        self.cli("cancel", "two", "--note-file", str(path))
        state = json.loads((self.root/"target/work/state.json").read_text())
        self.assertEqual([event["note"] for event in state["one"]["history"][-5:]],
                         [note, note, note, "legacy", note])
        archive, = [v for k, v in state.items() if k.startswith("archive/")]
        self.assertEqual(archive["history"][-1]["note"], note)

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok"))
    def test_note_file_proposal_lines(self, run):
        self.source.write_text("new")
        path = self.root/"target/reply.txt"
        path.write_bytes("本文 ' $()\r\n改善提案｜テスト｜案｜根拠｜確認｜失敗数｜0｜再試験\r\n末尾 \n".encode())
        result = self.cli("submit", "one", "dev", "--note-file", str(path))
        self.assertEqual(result["last"]["note"], "本文 ' $()\r\n末尾 \n")
        self.assertEqual(len(result["proposal_ids"]), 1)

    def test_note_file_propose(self):
        from io import StringIO
        fields = ["案 ' $()", "根拠", "確認"]
        with patch("sys.stdin", StringIO("\n".join(fields) + "\n")):
            result = self.cli("propose", "one", "dev", "--category", "テスト", "--note-file", "-", *self.forecast)
        self.assertEqual([result[k] for k in ("idea", "basis", "check")], fields)
        self.assertEqual(self.cli("propose", "one", "dev", *fields, "--category", "テスト", *self.forecast), result)

    def test_note_file_rejects_ambiguous_input(self):
        path = self.root/"target/reply.txt"
        path.write_text("incomplete")
        for args in [("cancel", "one", "legacy"), ("propose", "one", "dev", "a", "b", "c"),
                     ("propose", "one", "dev")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.cli(*args, "--note-file", str(path))
        self.assertEqual(self.cli("proposals"), [])

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok"))
    def test_attention_after_two_returns(self, run):
        args = ("submit", "one", "dev", "ready")
        for n in range(2):
            self.source.write_text(str(n))
            self.cli(*args)
            self.assertEqual(self.cli("changes", "one", "peer", "fix")["stage"], "revise")
        self.source.write_text("third")
        with self.assertRaisesRegex(ValueError, "--override"):
            self.cli(*args)
        with self.assertRaises(ValueError):
            self.cli(*args, "--override", "  ")
        self.assertEqual(run.call_count, 2)
        result = self.cli(*args, "--override", "reduced scope")
        self.assertEqual(result["stage"], "review")
        self.assertEqual(result["last"]["override"], "reduced scope")

    @patch("work.run_checks")
    def test_h3_interruptions_keep_attempt_limit(self, run):
        self.source.write_text("new")
        other = self.root / "tools/other.py"

        def edit(*args):
            other.write_text(str(run.call_count))
            return SimpleNamespace(returncode=0, stdout="ok")

        run.side_effect = edit
        for attempt in range(1, 6):
            with self.assertRaises(work.CheckFailed):
                self.cli("submit", "one", "dev", "retry")
            other.unlink()
            row = self.cli("status", "--brief")["active_and_done"]["one"]
            self.assertEqual(row["attempts"], attempt)
            self.assertEqual(row["stage"], "blocked" if attempt == 5 else "develop")
            if attempt == 3:
                self.assertEqual(row["next"], "develop")
                self.assertNotIn("failed_checks", row)
                self.assertEqual(row["last"]["action"], "check_interrupted")
                self.assertEqual(row["last"]["reason"], "inputs_changed")

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=1, stdout="fail"))
    def test_h3_real_failures_escalate(self, run):
        self.source.write_text("new")
        for _ in range(3):
            with self.assertRaises(work.CheckFailed):
                self.cli("submit", "one", "dev", "retry")
        row = self.cli("status", "--brief")["active_and_done"]["one"]
        self.assertEqual((row["next"], row["failed_checks"]), ("escalate", 3))
        with self.assertRaisesRegex(ValueError, "--override"):
            self.cli("submit", "one", "dev", "retry")

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok"))
    def test_h3_interrupted_recheck_requires_fresh_success(self, run):
        self.source.write_text("new")
        self.cli("submit", "one", "dev", "ready")

        def edit(*args):
            self.source.write_text("transient")
            return SimpleNamespace(returncode=1, stdout="unstable")

        run.side_effect = edit
        with self.assertRaises(work.CheckFailed):
            self.cli("recheck", "one", "dev", "retry")
        self.source.write_text("new")
        row = self.cli("status", "--brief")["active_and_done"]["one"]
        self.assertEqual(row["next"], "recheck")
        self.assertIn("last_successful_checks", row)
        self.assertEqual(row["last"]["action"], "check_interrupted")
        with self.assertRaisesRegex(ValueError, "recheck"):
            self.cli("approve", "one", "peer", "old")
        run.side_effect = None
        self.cli("recheck", "one", "dev", "retry")
        self.assertEqual(self.cli("approve", "one", "peer", "ok")["stage"], "done")

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok"))
    def test_h3_unreadable_input_cannot_restore_approval(self, run):
        self.source.write_text("new")
        self.cli("submit", "one", "dev", "ready")

        def replace_file(*args):
            self.source.unlink()
            self.source.mkdir()
            return SimpleNamespace(returncode=1, stdout="unstable")

        run.side_effect = replace_file
        with self.assertRaises(work.CheckFailed):
            self.cli("recheck", "one", "dev", "retry")
        self.source.rmdir()
        self.source.write_text("new")
        row = self.cli("status", "--brief")["active_and_done"]["one"]
        self.assertEqual((row["attempts"], row["next"]), (2, "recheck"))
        self.assertEqual(row["last"]["action"], "check_interrupted")
        self.assertEqual(row["last"]["reason"], "inputs_unreadable")
        with self.assertRaisesRegex(ValueError, "recheck"):
            self.cli("approve", "one", "peer", "old")

    def test_h3_mixed_history_preserves_failure_streak(self):
        from harness.metrics import metrics
        history = [dict(action="check_failed", reason="failed") for _ in range(2)]
        history += [dict(action="check_failed", reason="inputs_changed"),
                    dict(action="check_interrupted", reason="inputs_changed")]
        row = dict(task=dict(id="one"), telemetry=1, stage="develop", history=history,
                   dev="dev", reviewer="peer")
        self.assertFalse(work.needs_attention(row))
        history.append(dict(action="check_failed", reason="failed"))
        self.assertTrue(work.needs_attention(row))
        self.assertEqual(output.status(dict(active_and_done={"one": row}, proposals=[]),
                                       brief=True)["active_and_done"]["one"]["failed_checks"], 3)
        self.assertEqual(metrics({"one": row})["check_failure"], dict(count=3, total=5, rate=3/5))

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok"))
    def test_attention_recheck(self, run):
        self.source.write_text("new")
        self.cli("submit", "one", "dev", "ready")
        args = ("recheck", "one", "dev", "retry")
        run.return_value.returncode = 1
        for _ in range(3):
            with self.assertRaises(work.CheckFailed):
                self.cli(*args)
        run.return_value.returncode = 0
        with self.assertRaisesRegex(ValueError, "--override"):
            self.cli(*args)
        self.assertEqual(run.call_count, 4)
        self.cli(*args, "--override", "environment fixed")
        row = self.cli("status", "--task", "one")["active_and_done"]["one"]
        self.assertEqual(row["history"][-1]["override"], "environment fixed")
        self.assertEqual(row["attempts"], 5)
        self.assertEqual(self.cli("approve", "one", "peer", "ok")["stage"], "done")

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=1, stdout="fail"))
    def test_attention_submit_and_upper_bound(self, run):
        self.source.write_text("new")
        args = ("submit", "one", "dev", "retry")
        for _ in range(3):
            with self.assertRaises(work.CheckFailed):
                self.cli(*args)
        run.return_value.returncode = 0
        with self.assertRaisesRegex(ValueError, "--override"):
            self.cli(*args)
        (self.root/"tools/verify.py").write_text("changed")
        with self.assertRaisesRegex(ValueError, "--allow-protected"):
            self.cli(*args, "--override", "reviewed")
        args += ("--allow-protected", "allow change")
        with self.assertRaisesRegex(ValueError, "--override"):
            self.cli(*args)
        run.return_value.returncode = 1
        for reason in ("first review", "second review"):
            with self.assertRaises(work.CheckFailed):
                self.cli(*args, "--override", reason)
        with self.assertRaises(ValueError):
            self.cli(*args, "--override", "cannot exceed limit")
        row = self.cli("status", "--task", "one")["active_and_done"]["one"]
        self.assertEqual(row["stage"], "blocked")
        self.assertEqual(run.call_count, 5)
        self.assertEqual([e["override"] for e in row["history"][-2:]], ["first review", "second review"])

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="PASS"))
    def test_allow_protected(self, run):
        self.source.write_text("new")
        (self.root/"tools/verify.py").write_text("SUITES = {}")
        args = ("submit", "one", "dev", "ready")
        with self.assertRaisesRegex(ValueError, "--allow-protected"):
            self.cli(*args)
        with self.assertRaises(ValueError):
            self.cli(*args, "--allow-protected", "  ")
        run.assert_not_called()
        result = self.cli(*args, "--allow-protected", "reviewed change")
        self.assertEqual(result["stage"], "review")
        self.assertIn("rebuild", result["executed"])
        self.assertEqual(result["last"]["allow_protected"], "reviewed change")
        with self.assertRaisesRegex(ValueError, "--allow-protected"):
            self.cli("recheck", "one", "dev", "retry")
        run.return_value.returncode = 1
        with self.assertRaises(work.CheckFailed):
            self.cli("recheck", "one", "dev", "retry", "--allow-protected", "retry reason")
        history = self.cli("status", "--task", "one")["active_and_done"]["one"]["history"]
        self.assertEqual([e["allow_protected"] for e in history], ["reviewed change", "retry reason"])

    def test_d1_drift_before_assignment(self):
        self.cli("cancel", "one", "check pre-existing changes")
        (self.root / "src/ooxml/mod.rs").write_text("drift")
        with self.assertRaisesRegex(ValueError, "D1"):
            self.cli("assign", "dev", "peer")

    def scoped_task(self):
        self.cli("cancel", "one", "set up joint assignment")
        entries = json.loads((self.root/"tracking/work.yaml").read_text())
        files = ["tools/demo.py", "tools/common.py", "tools/other.py"]
        team = [dict(id=k, dev=k, reviewer=k+"-peer", files=v)
                for k, v in (("excel", files[:2]), ("word", files[1:]))]
        entries[0].update(files=files, subtasks=team)
        (self.root/"tracking/work.yaml").write_text(json.dumps(entries))
        return self.cli("assign", "dev", "peer")["task"]

    def measured_proposal(self):
        item = self.cli("propose", "one", "dev", "案" * 201, "根拠", "確認", *self.forecast)
        key = item["id"]
        self.cli("score", key, "peer", "expected", *(["4"] * 6), "--reason", "予測", "--source", "検討")
        for decision in ("candidate", "implemented"):
            self.cli("triage", key, "peer", decision, "検討")
        (self.root/"target/result.txt").write_text("0")
        self.cli("score", key, "peer", "actual", "--measured", "0", "--hit", "yes",
                 "--evidence", "target/result.txt")
        return key

    def test_feedback_hit_priority(self):
        from harness.proposals import Board
        key = self.measured_proposal()
        board = Board(self.root/"tracking/proposals.json")
        item, = board.items
        for hit in ("no", "unmeasurable"):
            actual = dict(item["scores"]["actual"], hit=hit, at="9999")
            board.items.append(dict(item, id=hit, scores=dict(item["scores"], actual=actual)))
            self.assertEqual(board.feedback(dict(id="two", files=item["files"]))["id"], key)

    def assign_related(self):
        self.source.write_text("initial")
        with patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok")):
            self.cli("submit", "one", "dev", "ok")
        self.cli("approve", "one", "peer", "ok")
        return self.cli("assign", "dev", "peer")["untrusted_feedback"]

    def test_feedback_preview(self):
        key = self.measured_proposal()
        feedback = self.assign_related()
        self.assertEqual(feedback["idea"], "案" * 199 + "…")
        cmd = feedback["full_command"]
        self.assertEqual(cmd, ["python3", "tools/work.py", "proposals", "--all", "--task=one", "--id=" + key])
        item, = self.cli(*cmd[2:])
        self.assertEqual((item["id"], item["idea"]), (key, "案" * 201))

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok"))
    def test_feedback_receipt(self, run):
        key = self.measured_proposal()
        self.assertEqual(self.assign_related()["id"], key)
        self.source.write_text("new")
        args = ("submit", "two", "dev", "ready")
        with self.assertRaisesRegex(ValueError, "--used-feedback"):
            self.cli(*args)
        for invalid in (("unrelated", "理由"), (key, " "), ("none", "a\nb")):
            with self.assertRaises(ValueError):
                self.cli(*args, "--used-feedback", *invalid)
        run.assert_not_called()
        # A later ledger change cannot revoke a handoff.
        ledger = self.root/"tracking/proposals.json"
        before = ledger.read_bytes()
        ledger.write_text("[]")
        result = self.cli(*args, "--used-feedback", key, "適用した")
        self.assertEqual(result["last"]["used_feedback"],
                         dict(version=3, id=key, offered=key, reason="適用した"))
        ledger.write_bytes(before)
        self.cli("changes", "two", "peer", "修正")
        self.source.write_text("revised")
        with self.assertRaisesRegex(ValueError, "--used-feedback"):
            self.cli(*args)
        run.return_value.returncode = 1
        with self.assertRaises(work.CheckFailed):
            self.cli(*args, "--used-feedback", "none", "適用外")
        events = self.cli("status", "--task", "two")["active_and_done"]["two"]["history"]
        self.assertEqual(events[-1]["used_feedback"], dict(version=3, id="none", offered=key, reason="適用外"))

    @patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok"))
    def test_feedback_late_and_legacy(self, run):
        key = self.measured_proposal()
        ledger = self.root/"tracking/proposals.json"
        item, = json.loads(ledger.read_text())
        ledger.write_text(json.dumps([dict(item, task="previous")]))
        path = self.root/"target/work/state.json"
        state = json.loads(path.read_text())
        self.assertEqual(state["one"]["feedback"], dict(version=3, id=None))
        args = ("submit", "one", "dev", "ok")
        self.source.write_text("new")
        with self.assertRaisesRegex(ValueError, "--used-feedback"):
            self.cli(*args, "--used-feedback", key, "未提示")
        self.assertNotIn("used_feedback", self.cli(*args)["last"])
        # Replay an old assignment without a receipt snapshot.
        del state["one"]["feedback"]
        path.write_text(json.dumps(state))
        self.assertNotIn("used_feedback", self.cli(*args)["last"])
        path.write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError, "--used-feedback"):
            self.cli(*args, "--used-feedback", "other", "別件")
        result = self.cli(*args, "--used-feedback", key, "旧作業で適用")
        self.assertEqual(result["last"]["used_feedback"]["offered"], key)

    def test_proposal_scope_and_routing(self):
        from harness.proposals import Board
        task = self.scoped_task()
        a, common, b = task["files"]
        fields = ["propose", "one", "dev", "idea", "basis", "verify", *self.forecast]
        first = self.cli(*fields, "--subtask", "excel")
        self.assertEqual(first["files"], [a, common])
        self.assertEqual(self.cli(*fields, "--subtask", "excel", "--file", common, "--file", a), first)
        sibling = self.cli(*fields, "--subtask", "word")
        narrow = self.cli(*fields, "--subtask", "excel", "--file", a)
        only = self.cli(*fields, "--file", b)
        self.assertEqual(len({p["id"] for p in (first, sibling, narrow, only)}), 4)
        self.assertEqual(narrow["files"], [a])
        self.assertTrue(only["file_scoped"])
        self.assertEqual(self.cli("status", "--brief")["proposals"][0]["subtask"], "excel")
        board = Board(self.root/"tracking/proposals.json")
        read = dict(id="one", subtask="word", files=[common, b])
        view = board.present(SimpleNamespace(action="assign"), dict(task=read, agent="word"))
        self.assertEqual([v["id"] for v in view["untrusted_proposals"]], [only["id"], sibling["id"]])
        self.assertEqual(view["untrusted_proposals"][1]["subtask"], "word")
        self.source.write_text("new")
        with patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="PASS")):
            result = self.cli("submit", "one", "dev", "ok\n改善提案｜idea｜basis｜verify｜失敗数｜0｜再試験",
                              "--subtask", "excel", "--file", a)
        self.assertEqual(result["proposal_ids"], [narrow["id"]])
        self.assertEqual(result["task"], task)
        self.assertEqual(result["agent"], "peer")
        key = narrow["id"]
        score = ["4"]*6 + ["--reason", "review", "--source", "unit"]
        self.cli("score", key, "peer", "expected", *score)
        for decision in ("candidate", "implemented"):
            self.cli("triage", key, "peer", decision, "tested")
        (self.root/"target/record.txt").write_text("zero")
        self.cli("score", key, "peer", "actual", "--measured", "0", "--hit", "yes",
                 "--evidence", "target/record.txt")
        board = Board(self.root/"tracking/proposals.json")
        self.assertIsNone(board.feedback(read))
        self.assertIsNone(board.feedback(dict(read, id="future")))
        feedback = board.feedback(dict(id="future", files=[a]))
        self.assertEqual((feedback["hit"], feedback["measured"], feedback["predicted"]), ("yes", "0", "0"))
        self.assertEqual((feedback["task"], feedback["subtask"], feedback["files"]), ("one", "excel", [a]))
        # A parent-wide case must not override the explicit file restriction.
        for p in board.items:
            p["cases"] = ["shared"]
        unrelated = dict(id="future", files=["tools/else.py"], cases=["shared"])
        self.assertIsNone(board.feedback(unrelated))
        self.assertFalse(board.present(SimpleNamespace(action="assign"), dict(task=unrelated))["untrusted_proposals"])

    def test_invalid_proposal_scope(self):
        from harness.proposals import scope_files
        task = self.scoped_task()
        a, common, b = task["files"]
        for opts in [["--subtask", ""], ["--subtask", "unknown"],
                     ["--subtask", "excel", "--subtask", "word"],
                     ["--file", ""], ["--file", "tools/else.py"], ["--file", a, "--file", a],
                     ["--subtask", "excel", "--file", common, "--file", b]]:
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                self.cli("propose", "one", "dev", "A", "B", "C", *self.forecast, *opts)
        with self.assertRaises(ValueError):
            self.cli("propose", "one", "excel", "A", "B", "C", *self.forecast, "--subtask", "excel")
        with self.assertRaises(ValueError):
            self.cli("submit", "one", "dev", "no proposal", "--file", a)
        for parts in [[], None, ["excel"], task["subtasks"]*2,
                      [dict(id="excel")], [dict(id="excel", files=[])],
                      [dict(id="excel", files=[a, "tools/else.py"])]]:
            with self.subTest(parts=parts), self.assertRaises(ValueError):
                scope_files(dict(task, subtasks=parts), "excel", [a])
        self.assertFalse(self.cli("proposals"))

    def test_status_cli(self):
        original = self.cli("--pretty", "status")
        brief = self.cli("status", "--brief")
        self.assertEqual(brief["active_and_done"]["one"]["agent"], "dev")
        detail = self.cli("status", "--task", "one")["active_and_done"]["one"]
        self.assertEqual(detail["baseline_files_omitted"], len(original["active_and_done"]["one"]["baseline"]))
        self.assertEqual(self.cli("status"), original)

    def test_lifecycle_and_isolation(self):
        before = inputs(self.root)
        fields = ["one", "dev", "境界試験", "欠落あり", "比較する", *self.forecast]
        one = self.cli("propose", *fields)
        self.assertEqual(one, self.cli("propose", *fields))
        for actor in ("dev", "stranger"):
            with self.assertRaises(ValueError):
                self.cli("triage", one["id"], actor, "candidate", "self")
        self.assertEqual(inputs(self.root), before)
        self.source.write_text("new")
        with patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="PASS")):
            job = self.cli("submit", "one", "dev", "ok\n改善提案｜境界試験｜欠落あり｜比較する｜失敗数｜0｜再試験")
        self.assertEqual(job["last"]["note"], "ok")
        self.assertEqual(job["proposal_ids"], [one["id"]])
        self.assertEqual(job["untrusted_proposals"][0]["idea"], fields[2])
        self.cli("triage", one["id"], "peer", "deferred", "needs data")
        self.cli("propose", "one", "peer", "idea", "basis", "check", *self.forecast)
        done = self.cli("approve", "one", "peer", "passed", "--proposal", "more", "effect", "compare", "失敗数", "0", "再試験")
        self.assertEqual((done["stage"], done["open_proposals"]), ("done", 3))
        with self.assertRaises(ValueError):
            self.cli("propose", *fields)
        self.assertEqual(len(self.cli("status")["proposals"]), 3)
        self.assertEqual(len(self.cli("assign", "a", "b")["untrusted_proposals"]), 3)
        self.assertFalse(self.cli("assign", "c", "d")["untrusted_proposals"])
        self.cli("triage", one["id"], "coordinator", "candidate", "in scope later")
        closed = self.cli("triage", one["id"], "peer", "implemented", "verified by test")
        self.assertEqual(len(closed["history"]), 3)
        self.assertEqual(len(self.cli("proposals")), 2)
        self.assertEqual(len(self.cli("proposals", "--all", "--task", "one")), 3)

    def test_prediction_required(self):
        with self.assertRaises(ValueError):
            self.cli("propose", "one", "dev", "A", "B", "C")
        for i in (0, 2, 4):
            with self.subTest(field=self.forecast[i]), self.assertRaises(ValueError):
                self.cli("propose", "one", "dev", "A", "B", "C", *self.forecast[:i], *self.forecast[i+2:])
        for line in ("改善提案｜A｜B｜C", "改善提案｜性能｜A｜B｜C", "改善提案｜性能｜A｜B｜C｜件数｜ ｜検査"):
            with self.subTest(line=line), self.assertRaises(ValueError):
                self.cli("submit", "one", "dev", "ok\n" + line)
        self.assertEqual(self.cli("proposals"), [])

    def test_categorized_line_missing_method(self):
        from harness.proposals import Board
        board = Board(self.root/"tracking/proposals.json")
        args = SimpleNamespace(action="submit", task="one", actor="dev", proposal=[],
                               note="改善提案｜性能｜案｜根拠｜確認｜回数｜1")
        with self.assertRaisesRegex(ValueError, "測り方"):
            board.capture(args, self.cli("status")["active_and_done"])

    def test_forecast_outcomes_and_rates(self):
        self.assertIsNone(self.cli("scores")["unmeasurable_rate"])
        proof = self.root/"target/proof.txt"
        proof.write_text("test observations")
        for hit, measured in (("unmeasurable", None), ("yes", "0"), ("no", "1")):
            item = self.cli("propose", "one", "dev", hit, "B", "C", *self.forecast)
            self.assertEqual([item[k] for k in ("version", "metric", "predicted", "method")],
                             [2, "失敗数", "0", "再試験"])
            key = item["id"]
            ratings = ["4"]*6 + ["--reason", "impact", "--source", "draft"]
            self.cli("score", key, "peer", "expected", *ratings)
            for decision in ("candidate", "implemented"):
                self.cli("triage", key, "peer", decision, "test")
            actual = ["score", key, "peer", "actual"]
            with self.assertRaises(ValueError):
                self.cli(*actual, *ratings)
            options = ["--hit", hit, "--evidence", "target/proof.txt"]
            if measured is not None:
                with self.assertRaises(ValueError):
                    self.cli(*actual, *options)
                options.extend(["--measured", measured])
            self.cli(*actual, *options)
            saved = self.cli("proposals", "--all")[-1]["scores"]["actual"]
            self.assertEqual((saved["hit"], saved["measured"], saved["evidence"]),
                             (hit, measured, "target/proof.txt"))
            self.assertNotIn("ratings", saved)
            self.assertEqual(self.cli("scores")["items"][-1]["expected"], 80)
            if measured is None:
                self.assertIsNone(self.cli("scores")["hit_rate"])
            with self.assertRaises(ValueError):
                self.cli(*actual, *options)
        report = self.cli("scores")
        self.assertEqual(report["counts"], {"yes": 1, "no": 1, "unmeasurable": 1})
        self.assertEqual(report["hit_rate"], .5)
        self.assertEqual(report["unmeasurable_rate"], 1/3)
        self.assertEqual(self.cli("status")["scores_due"]["actual"], [])
        self.cli("propose", "one", "dev", "pending", "B", "C", *self.forecast)
        self.assertEqual(self.cli("scores")["hit_rate"], .5)
        self.assertEqual(self.cli("scores")["unmeasurable_rate"], 1/3)

    def test_measurement_validation(self):
        item = self.cli("propose", "one", "dev", "A", "B", "C", *self.forecast)
        key = item["id"]
        proof = self.root/"target/check.txt"
        proof.write_text("verified")
        options = ["--hit", "yes", "--measured", "0", "--evidence", "target/check.txt"]
        expected = ["score", key, "peer", "expected"]
        actual = ["score", key, "peer", "actual"]
        ratings = ["4"]*6 + ["--reason", "check", "--source", "note"]
        with self.assertRaises(ValueError):
            self.cli(*expected, *ratings, *options)
        self.cli(*expected, *ratings)
        with self.assertRaises(ValueError):
            self.cli(*actual, *options)
        for decision in ("candidate", "implemented"):
            self.cli("triage", key, "peer", decision, "ok")
        with self.assertRaises(ValueError):
            self.cli("score", key, "dev", "actual", *options)
        for invalid in (options[2:], options[:-2], [*options, *ratings],
                        *([*options[:-1], file] for file in ("target", "../x", str(proof), "missing"))):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.cli(*actual, *invalid)
        self.cli(*actual, *options)
        proof.unlink()
        self.assertEqual(self.cli("scores")["hit_rate"], 1)
        path = self.root/"tracking/proposals.json"
        saved = path.read_text()
        for change in (dict(hit="maybe"), dict(measured=None), dict(evidence="../other"),
                       dict(ratings={}), dict(version=1)):
            records = json.loads(saved)
            records[0]["scores"]["actual"].update(change)
            path.write_text(json.dumps(records))
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.cli("scores")

    def legacy_proposal(self):
        legacy = dict(id="v1", task="one", author="dev", peer="peer", files=["tools/demo.py"],
                      cases=[], status="pending", history=[], created="2026", idea="A", basis="B", check="C")
        (self.root/"tracking/proposals.json").write_text(json.dumps([legacy]))
        return legacy

    def test_legacy_ledger_no_rewrite(self):
        legacy = self.legacy_proposal()
        self.assertEqual(self.cli("proposals")[0]["category"], "未分類")
        self.cli("propose", "one", "dev", "A", "B", "C", *self.forecast)
        rows = json.loads((self.root/"tracking/proposals.json").read_text())
        self.assertEqual(rows[0], legacy)
        self.assertEqual(rows[1]["version"], 2)
        self.assertIsNone(self.cli("scores")["hit_rate"])

    def test_scores_are_independent_and_frozen(self):
        item = self.legacy_proposal()
        key = item["id"]
        inputs_before = inputs(self.root)
        fields = ["4", "3", "2", "1", "0", "5", "--reason", "impact", "--source", "fixture"]
        for actor in ("dev", "unknown"):
            with self.assertRaises(ValueError):
                self.cli("score", key, actor, "expected", *fields)
        before = self.cli("score", key, "peer", "expected", *fields)
        self.assertEqual(before["expected"], 55)
        self.assertEqual(before["recommendation"], "追加調査")
        self.assertIsNone(before["actual"])
        self.assertFalse(before["retrospective"])
        with self.assertRaises(ValueError):
            self.cli("score", key, "peer", "expected", *fields)
        with self.assertRaises(ValueError):
            self.cli("score", key, "peer", "actual", *fields)
        self.assertEqual(self.cli("proposals")[0]["status"], "pending")
        self.cli("triage", key, "coordinator", "candidate", "test")
        self.cli("triage", key, "peer", "implemented", "done")
        self.assertEqual(self.cli("status")["scores_due"]["actual"], [key])
        rated = self.cli("score", key, "coordinator", "actual", "3", *fields[1:])
        self.assertEqual((rated["expected"], rated["actual"], rated["delta"]), (55, 49, -6))
        self.assertEqual(self.cli("scores")["items"][0]["delta"], -6)
        self.assertEqual(self.cli("status")["scores_due"]["actual"], [])
        with self.assertRaises(ValueError):
            self.cli("score", key, "peer", "actual", *fields)
        self.assertEqual(inputs(self.root), inputs_before)

    def test_retrospective_exception_and_invalid_ratings(self):
        key = self.legacy_proposal()["id"]
        self.cli("triage", key, "peer", "deferred", "later")
        args = ["score", key, "peer", "expected"]
        fields = ["0"] * 6 + ["--reason", "sensitive", "--source", "test"]
        with self.assertRaises(ValueError):
            self.cli(*args, *fields)
        for rating in ("-1", "6"):
            with self.assertRaises(ValueError):
                self.cli(*args, rating, *fields[1:], "--retrospective")
        result = self.cli(*args, *fields, "--retrospective", "--critical", "security")
        self.assertEqual(result["recommendation"], "点数にかかわらず優先対応")
        self.assertTrue(result["retrospective"])
        self.assertIsNone(result["delta"])
        self.assertEqual(self.cli("scores")["items"][0]["status"], "deferred")
        path = self.root/"tracking/proposals.json"
        data = json.loads(path.read_text())
        data[0]["scores"]["expected"]["total"] = 100
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            self.cli("scores")

    def test_score_boundaries(self):
        from harness.scoring import WEIGHTS, recommendation, total
        self.assertEqual(total(dict.fromkeys(WEIGHTS, 5)), 100)
        self.assertEqual(total(dict.fromkeys(WEIGHTS, 0)), 0)
        for low, high, label in [(0,29,"見送り候補"), (30,49,"保留"), (50,69,"追加調査"),
                                 (70,84,"採用候補"), (85,100,"優先採用候補")]:
            for points in (low, high):
                self.assertEqual(recommendation(points), label)

    def test_category_capture_filter_and_handoff(self):
        fields = ("one", "dev", "走査削減", "二重処理", "時間比較", *self.forecast)
        first = self.cli("propose", *fields, "--category", "性能")
        self.assertEqual(first["category"], "性能")
        self.source.write_text("new")
        with patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="PASS")):
            job = self.cli("submit", "one", "dev", "ok\n改善提案｜テスト｜境界値｜未検査｜再現｜失敗数｜0｜再試験",
                           "--categorized-proposal", "安全性", "上限", "過大", "負荷検査", "失敗数", "0", "再試験")
        self.assertEqual(job["last"]["note"], "ok")
        self.assertEqual({p["category"] for p in job["untrusted_proposals"]}, {"性能", "テスト", "安全性"})
        self.assertIn("改善提案｜カテゴリ｜", job["proposal_prompt"])
        self.assertEqual(self.cli("proposals", "--category", "性能", "--task", "one"), [first])
        self.assertFalse(self.cli("proposals", "--category", "性能", "--task", "two"))
        self.cli("triage", first["id"], "peer", "declined", "不要")
        self.assertEqual(self.cli("status")["open_by_category"], {"テスト": 1, "安全性": 1})
        self.assertFalse(self.cli("proposals", "--category", "性能"))
        self.assertEqual(self.cli("proposals", "--all", "--category", "性能")[0]["id"], first["id"])

    def test_category_legacy_and_duplicate(self):
        fields = ("one", "dev", "A", "B", "C", *self.forecast)
        old = self.cli("propose", *fields)
        self.assertEqual(old.pop("category"), "未分類")
        (self.root/"tracking/proposals.json").write_text(json.dumps([old]))
        self.assertEqual(self.cli("proposals", "--category", "未分類")[0]["id"], old["id"])
        updated = self.cli("propose", *fields, "--category", "ハーネス")
        self.assertEqual(updated["id"], old["id"])
        self.assertEqual(self.cli("propose", *fields), updated)
        with self.assertRaisesRegex(ValueError, "forecast"):
            self.cli("propose", *fields[:-1], "別の試験")
        with self.assertRaisesRegex(ValueError, "already classified"):
            self.cli("propose", *fields, "--category", "性能")
        with self.assertRaisesRegex(ValueError, "改善カテゴリ"):
            self.cli("submit", "one", "dev", "ok\n改善提案｜不明｜A｜B｜C｜失敗数｜0｜再試験")
        self.assertEqual(self.cli("proposals"), [updated])

    def automatic_case(self):
        case = dict(id="CT-999", scope="word", category="tables", priority="P1",
                    title="sample", target_version="v1", release_blocker=True,
                    verification={}, status="identified", fixtures=[], targets=[],
                    resolution=dict(criterion="check layout"))
        mock = patch("work.load_cases", return_value=[case])
        mock.start()
        self.addCleanup(mock.stop)
        return case

    def test_cycle_idle_reasons(self):
        case = self.automatic_case()
        args = ("cycle", "alice", "bob", "--scope", "word")
        empty = dict(no_work=0, file_overlap=0, case_busy=0, agent_busy=0)
        case["release_blocker"] = False
        self.assertEqual(self.cli(*args)["reasons"], dict(empty, no_work=1))
        case["release_blocker"] = True
        self.cli(*args)
        # One case reserved before assignment, two more target the same file.
        with patch("work.load_cases", return_value=[case, dict(case, id="CT-998"),
                                                    dict(case, id="CT-997")]):
            reply = self.cli("cycle", "c", "d", "--scope", "word")
            self.assertEqual(reply["next"], "idle")
            self.assertEqual(reply["reasons"], dict(empty, file_overlap=2, case_busy=1))

    def test_cycle_reopen_filters_counts(self):
        case = self.automatic_case()
        cycle = ("cycle", "alice", "bob", "--scope", "word")
        task = self.cli(*cycle, "--max-attempts", "1")["task"]
        self.cli("cancel", task["id"], "stop")
        with patch("work.load_cases", return_value=[case, dict(case, id="CT-998")]):
            self.cli("cycle", "c", "d", "--scope", "word")
            for key in (case["id"], task["id"]):
                reply = self.cli(*cycle, "--task", key, "--reopen", "retry")
                self.assertEqual(reply["reasons"], dict(no_work=0, file_overlap=1,
                                                        case_busy=0, agent_busy=0))

    def test_cycle_busy_agent(self):
        self.automatic_case()
        reply = self.cli("cycle", "alice", "dev", "--scope", "word")
        self.assertEqual(reply["next"], "idle")
        self.assertEqual(reply["reasons"], dict(no_work=0, file_overlap=0, case_busy=0, agent_busy=1))
        with self.assertRaisesRegex(ValueError, "already assigned"):
            self.cli("assign", "alice", "dev")

    def test_cancel_cycle_stops_at_limit(self):
        case = self.automatic_case()
        cycle = ("cycle", "alice", "bob", "--scope", "word")
        task = self.cli(*cycle)["task"]["id"]
        for attempt in range(5):
            result = self.cli("cancel", task, "escalated")
            if attempt < 4:
                self.assertEqual(self.cli(*cycle)["task"]["id"], task)
        self.assertEqual(result["stage"], "blocked")
        self.assertEqual(self.cli(*cycle)["next"], "idle")
        self.assertEqual(self.cli("plan"), [])
        with self.assertRaises(work.core.NoTask):
            self.cli("assign", "other", "peer2", "--auto")
        # A new automatic task hash must not be a way around the limit.
        case.update(target_version="v2", status="specified")
        self.assertNotEqual(work.task_id(case), task)
        self.assertEqual(self.cli("plan"), [])
        self.assertEqual(self.cli(*cycle)["next"], "idle")
        case["resolution"]["criterion"] = "check size"
        self.assertEqual(self.cli(*cycle)["stage"], "develop")

    def test_reopen_with_reason(self):
        case = self.automatic_case()
        cycle = ("cycle", "alice", "bob", "--scope", "word")
        task = self.cli(*cycle, "--max-attempts", "2")["task"]["id"]
        self.cli("cancel", task, "retry")
        case["target_version"] = "v2"
        second = self.cli(*cycle)["task"]["id"]
        self.assertNotEqual(task, second)
        task = second
        self.assertEqual(self.cli("cancel", task, "stop")["stage"], "blocked")
        self.assertEqual(self.cli(*cycle, "--max-attempts", "9")["next"], "idle")
        with self.assertRaises(ValueError):
            self.cli(*cycle, "--reopen", "  ")
        self.assertEqual(self.cli(*cycle, "--reopen", "new evidence")["stage"], "develop")
        row = self.cli("status", "--task", task)["active_and_done"][task]
        self.assertEqual(row["attempts"], 0)
        self.assertEqual(row["history"][-1]["note"], "new evidence")
        self.assertEqual(self.cli("cancel", task, "retry")["stage"], "cancelled")

    def test_last_review_becomes_stale(self):
        self.automatic_case()
        cycle = ("cycle", "alice", "bob", "--scope", "word")
        task = self.cli(*cycle, "--max-attempts", "1")["task"]
        source = self.root / task["files"][0]
        source.parent.mkdir(parents=True)
        source.write_text("first")
        with patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok")):
            self.assertEqual(self.cli("submit", task["id"], "alice", "last")["stage"], "review")
        source.write_text("second")
        self.assertEqual(self.cli(*cycle)["stage"], "blocked")
        self.assertEqual(self.cli(*cycle)["next"], "idle")

    def test_manual_reopen_only_selected_task(self):
        self.cli("cancel", "one", "hold")
        with self.assertRaises(ValueError):
            self.cli("assign", "dev", "peer", "--max-attempts", "0")
        for key in ("one", "two"):
            for _ in range(4 if key == "one" else 1):
                self.cli("assign", "dev", "peer", "--max-attempts", "1")
                result = self.cli("cancel", key, "stop")
            self.assertEqual(result["stage"], "blocked")
        with self.assertRaises(ValueError):
            self.cli("assign", "dev", "peer", "--reopen", "ambiguous")
        self.cli("assign", "dev", "peer", "--reopen", "reason", "--task", "two")
        jobs = self.cli("status", "--brief")["active_and_done"]
        self.assertEqual(jobs["one"]["stage"], "blocked")
        self.assertEqual(jobs["two"]["stage"], "develop")
        self.assertEqual(jobs["two"]["attempts"], 0)

    def test_failure_cancellation_and_plan(self):
        from harness.core import CheckFailed
        self.source.write_text("changed")
        with patch("work.run_checks", return_value=SimpleNamespace(returncode=1, stdout="FAIL")):
            with self.assertRaises(CheckFailed):
                self.cli("submit", "one", "dev", "test\n改善提案｜案｜根拠｜確認｜失敗数｜0｜再試験")
        idea, = self.cli("proposals")
        self.assertEqual(self.cli("status")["active_and_done"]["one"]["history"][-1]["action"], "check_failed")
        self.assertEqual(self.cli("cancel", "one", "stop")["open_proposals"], 1)
        with patch("work.load_cases", return_value=[]):
            self.assertEqual(self.cli("plan", "--with-proposals"), dict(tasks=[], proposals=[idea]))
        self.cli("triage", idea["id"], "coordinator", "declined", "out of scope")
        self.assertFalse(self.cli("proposals"))

    def test_invalid_or_unauthorized_never_saved(self):
        for args in [("propose", "one", "other", "a", "b", "c", *self.forecast),
                     ("propose", "one", "dev", "a", " ", "c", *self.forecast),
                     ("propose", "one", "dev", "a"*501, "b", "c", *self.forecast),
                     ("submit", "one", "dev", "ok\n改善提案｜案｜根拠"),
                     ("approve", "one", "peer", "premature", "--proposal", "a", "b", "c", "失敗数", "0", "再試験")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.cli(*args)
        self.assertEqual(self.cli("proposals"), [])
        path = self.root/"tracking/proposals.json"
        path.symlink_to(self.source)
        with self.assertRaises(ValueError):
            self.cli("propose", "one", "dev", "a", "b", "c", *self.forecast)
        self.assertEqual(self.source.read_text(), "old")


if __name__ == "__main__":
    unittest.main()
