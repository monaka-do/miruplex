from contextlib import nullcontext, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import yaml

import verify
import work

from check_policy import dependency_checks, required_checks
from verify import BROWSER, SUITES


class PolicyTest(unittest.TestCase):
    def test_isolated_and_shared_inputs(self):
        for path in ("tests/word/reader.rs", "tests/word/word.ts", "tests/word/preflight.py"):
            self.assertEqual(dependency_checks([path], []), ["word"])
        for path in ("src/error.rs", "src/package.rs", "src/opc.rs", "Cargo.toml", "Cargo.lock"):
            self.assertEqual(set(dependency_checks([path], [])), {"rust", "build", "pptx_browser", "word", "excel","work","preview"})

    def test_h01_shared_changes(self):
        # Independent expectations: never derive these from the selector constants.
        minimum = {"build", "pptx_browser", "word", "excel"}
        for path in ("src/ooxml/xml.rs", "src/ooxml.rs", "src/ooxml/generated/wml.rs",
                     "src/session.rs", "src/drawing.rs", "src/lib.rs", "src/package.rs",
                     "src/error.rs", "src/opc.rs", "src/new_core.rs", "build.rs",
                     "Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "web/protocol.ts", "web/engine.ts",
                     "web/shared/a.ts", "tools/ooxml/generate.py", "spec/ooxml/types.yaml",
                     "tests/ooxml/parts.py", "tests/shared/check.py"):
            with self.subTest(path=path):
                self.assertLessEqual(minimum, set(dependency_checks([path], [])))
        self.assertLessEqual(minimum | {"spec"}, set(dependency_checks([], [{"scope": "shared"}])))
        self.assertIn("pptx_browser", BROWSER)
        for suite, script in (("word", "tools/word_contract.py"), ("excel", "tests/excel/contract.py")):
            self.assertTrue(any(script in cmd for cmd in SUITES[suite]), suite)

    def test_rebuild_inputs_require_isolated_and_existing_formats(self):
        mandatory = {"rebuild", "rust", "build", "word", "excel", "pptx_browser", "preview"}
        for path in ("src/rebuild/src/xml.rs", "src/rebuild/Cargo.lock",
                     "src/rebuild/tests/package.rs", "web/rebuild/worker.ts", "web/rebuild/view.ts",
                     "tools/rebuild/schema.py", "tools/rebuild/build.sh", "tools/rebuild/check_candidate.py",
                     "tests/rebuild/inputs.json", "tests/rebuild/test_candidate.py",
                     "docs/rebuild/xsd-sha256.json", "docs/rebuild/contracts.py",
                     "docs/rebuild/release/backlog.json", "docs/rebuild/release/first.yaml",
                     "rust-toolchain.toml", "package.json", "package-lock.json", "tsconfig.json",
                     "tools/verify.py", "tools/check_policy.py", "tools/test_check_policy.py",
                     "tools/work.py", "tools/harness/core.py"):
            with self.subTest(path=path):
                checks = dependency_checks([path], [])
                self.assertLessEqual(mandatory, set(checks))
                self.assertEqual(checks.count("rebuild"), 1)
        self.assertLessEqual({"node", "effects_browser", "links_browser"},
                             set(dependency_checks(["web/rebuild/view.ts"], [])))
        self.assertEqual(dependency_checks(["docs/rebuild/release/checks.md"], []), ["design", "work"])
        for path in ("src/ooxml/parts.rs", "tools/rebuild-other/check.py", "web/shared/view.ts"):
            self.assertNotIn("rebuild", dependency_checks([path], []))

    @staticmethod
    def complete_candidate(args, **kwargs):
        if "tools/rebuild/check_candidate.py" not in args:
            return
        wasm = kwargs["cwd"]/"target/rebuild-next/site/wasm.wasm"
        wasm.parent.mkdir(parents=True, exist_ok=True)
        wasm.write_bytes(b"\0asm\x01\0\0\0")
        proof = Path(args[-1])
        if (args[-2] != "--proof" or proof.name != "rebuild.json"
                or proof.parent.parent != (kwargs["cwd"]/"target/verify").resolve()):
            raise AssertionError("unexpected proof path")
        proof.write_text(json.dumps(dict(status="pass", proof=str(proof.resolve()),
                                         wasm=sha256(wasm.read_bytes()).hexdigest(), groups=[34, 70])))

    def test_ci_dispatches_rebuild_once(self):
        # Exercise actual CLI expansion and dispatch, without running any nested suites.
        command = [sys.executable, "-B", "tools/rebuild/check_candidate.py"]
        self.assertEqual(SUITES["rebuild"], [command])
        for args in (["--legacy","all"], ["all"], ["all", "rebuild", "rebuild"], ["rebuild"]):
            with (self.subTest(args=args), TemporaryDirectory() as folder,
                  patch.object(verify, "ROOT", Path(folder)), patch("harness.impact.STATE", Path(folder)/"target/impact"), patch.object(sys, "argv", ["verify.py", *args]),
                  patch("check_tracking.load", return_value={"cases": []}),
                  patch("harness.semantics.prepare"), patch("harness.semantics.finish"),
                  patch.object(verify, "browser_tests", return_value=nullcontext()),
                  patch.object(verify.subprocess, "run", side_effect=self.complete_candidate) as run,
                  redirect_stdout(StringIO())):
                self.assertEqual(verify.main(), 0)
                commands = [call.args[0] for call in run.call_args_list]
                proofs = list(verify.ROOT.glob("target/verify/*/rebuild.json"))
                self.assertEqual(len(proofs), 1)
                launched = [*command, "--proof", str(proofs[0].resolve())]
                self.assertEqual(commands.count(launched), 1)
                if "--legacy" in args:
                    self.assertIn([sys.executable, "tests/ooxml/candidate.py"], commands)
                else:
                    self.assertNotIn([sys.executable, "tests/ooxml/candidate.py"], commands)
                    if args == ["rebuild"]:
                        self.assertEqual(commands, [launched])

    def test_rebuild_fails_closed_even_if_candidate_exits_zero(self):
        for mutation in (None, {"proof": "another run"}, {"status": "skip"}, {"wasm": "old"},
                         {"groups": [34]}, {"groups": [34, 69]}):
            def incomplete(args, **kwargs):
                if mutation is not None:
                    self.complete_candidate(args, **kwargs)
                    proof = Path(args[-1])
                    proof.write_text(json.dumps(json.loads(proof.read_text()) | mutation))

            with (self.subTest(mutation=mutation), TemporaryDirectory() as folder,
                  patch.object(verify, "ROOT", Path(folder)), patch("harness.impact.STATE", Path(folder)/"target/impact"), patch.object(sys, "argv", ["verify.py", "rebuild"]),
                  patch.object(verify.subprocess, "run", side_effect=incomplete),
                  redirect_stdout(StringIO()) as log):
                self.assertEqual(verify.main(), 1)
                self.assertIn("rebuild evidence", log.getvalue())

    def test_common_semantics(self):
        self.assertIn("tools/test_semantics.py",[cmd[1] for cmd in SUITES["legacy_contracts"]])
        for item in ("src/lib.rs","tools/verify.py","docs/semantics/word.tsv", "tools/harness/semantics.py",
                     "src/ooxml/scene.rs", "tests/ooxml/meaning.py", "web/ooxml/app.js"):
            with self.subTest(item=item):
                self.assertLessEqual({"rust","build","excel","word","preview","pptx_browser"},
                                     set(dependency_checks([item], [])))

    def test_preview_blockers(self):
        from ooxml.release import blockers
        p = dict(id="private", priority="P0", status="identified", release_blocker=False,
                 target_version="engine-release-prototype")
        self.assertEqual(blockers([p, dict(p, id="resolved", status="resolved"),
                                   dict(p, id="other", target_version="another"),
                                   dict(p, id="product", priority="P1", release_blocker=True)]),
                         ["private", "product"])

    def test_preview_uses_built_worker(self):
        for path in ("src/ooxml/parts.rs", "web/ooxml/worker.js", "tests/ooxml/fixtures.py",
                     "tools/ooxml/release.py"):
            with self.subTest(path=path):
                self.assertLessEqual({"preview", "build", "pptx_browser", "word", "excel"},
                                     set(dependency_checks([path], [])))
        self.assertEqual([cmd[1] for cmd in SUITES["preview"]],
                         ["tools/ooxml/release.py", "tests/ooxml/preview.py", "tests/ooxml/word_gate.py"])

    def test_h01_format_routes(self):
        for path, scope, expected in [
                ("tests/excel/contract.py", "excel", {"excel"}),
                ("tests/word/reader.rs", "word", {"word"}),
                ("src/pptx.rs", "pptx", {"build", "pptx_browser"})]:
            self.assertEqual(set(dependency_checks([], [{"scope": scope}])), expected)
            self.assertEqual(set(dependency_checks([path], [])) - {"rust"}, expected)
        for path in ("src/sheet.rs", "src/excel/book.rs", "src/sheet/sheet.rs"):
            self.assertEqual(set(dependency_checks([path], [])), {"excel", "rust"})
        self.assertEqual(set(dependency_checks(["src/word/reader.rs"], [])), {"word", "rust"})

    def test_union_independent_of_order_and_duplicates(self):
        paths = ["tracking/cases.yaml", "tools/work.py", "web/main.ts", "web/main.ts"]
        rows = [{"scope": "word"}, {"scope": "pptx", "category": "charts"}]
        checks = dependency_checks(paths, rows)
        self.assertEqual(checks, dependency_checks(paths[::-1], rows[::-1]))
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
            checks = dependency_checks([path], [])
            self.assertIn(check, checks)
            self.assertTrue(set(checks) <= set(SUITES) | set(BROWSER))

    def test_unknown_scope_or_location(self):
        for scope in ("unregistered", None):
            with self.assertRaises(ValueError):
                dependency_checks(["tools/work.py"], [{"scope": scope}])
        for path in ("unknown/file", "/src/lib.rs", "tests/../web/main.ts"):
            with self.assertRaises(ValueError):
                dependency_checks([path], [])


class DevelopmentChecks(unittest.TestCase):
    def setUp(self):
        local = patch.dict("os.environ", GITHUB_ACTIONS="false")
        local.start()
        self.addCleanup(local.stop)

    def test_dirty_tree_including_index_and_unknown(self):
        from harness.dev_checks import select
        with TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                subprocess.run(["git", *args], cwd=root, check=True)
            git("init", "-q")
            base = root / "src/rebuild/src/package/office"
            word, book = base / "story/table.rs", base / "book/grid.rs"
            slides = base / "deck/effects.rs"
            formula = "let scale = w.min(width) / w / 15.;"
            safety = [(word, "if cols.len() > 64 {", formula),
                      (book, "let suppressed = value.zero && !s.zeros.0;", "let x = xs[j - 1];"),
                      (slides, "check_coverage(page)?;", "5400000 => (0., dist),")]
            for file, guard, line in safety:
                file.parent.mkdir(parents=True)
                file.write_text(guard + "\n" + line)
            git("add", ".")
            git("-c", "user.name=test", "-c", "user.email=test@example.org", "commit", "-qm", "initial")
            self.assertIsNone(select(root))
            for file, guard, line in safety:
                file.write_text("removed\n" + line)
                self.assertIsNone(select(root))
                file.write_text(guard + "\n" + line)
            initial = word.read_text()
            word.write_text(initial.replace("15.", "15.0"))
            before = select(root)
            self.assertEqual(before[0], "word")
            git("add", ".")
            self.assertEqual(select(root)[0], "word")
            word.write_text(initial.replace("15.", "16."))
            self.assertIsNone(select(root))  # mixed staged and unstaged
            git("add", ".")
            self.assertNotEqual(before, select(root))
            extra = root / "untracked\nfile"
            extra.touch()
            self.assertIsNone(select(root))
            extra.unlink()
            old = book.read_text()
            book.write_text(old.replace("];", "] + 1.;"))
            self.assertIsNone(select(root))
            book.write_text(old)
            word.unlink()
            self.assertIsNone(select(root))

    def test_dev_does_not_issue_gate_proof(self):
        for mode, script in (("word", "word_rules.py"), ("excel", "a14.py"), ("pptx", "test_a15.py")):
            with (self.subTest(mode=mode), TemporaryDirectory() as folder,
                  patch.object(verify, "ROOT", Path(folder)), patch("harness.impact.STATE", Path(folder)/"target/impact"), patch.object(sys, "argv", ["verify.py", "--dev"]),
                  patch("harness.dev_checks.select", return_value=(mode, "stamp")),
                  patch.object(verify.subprocess, "run") as run, redirect_stdout(StringIO()) as out):
                self.assertEqual(verify.main(), 0)
                commands = [c.args[0] for c in run.call_args_list]
                self.assertTrue(any(c[:2] == ["cargo", "test"] and "--all-targets" in c for c in commands))
                self.assertIn(script, str(commands))
                self.assertIn("PARTIAL", out.getvalue())
                self.assertNotIn("PASS", out.getvalue())
                self.assertFalse(list(Path(folder).rglob("rebuild.json")))

    def test_dev_ci_and_failure(self):
        with (TemporaryDirectory() as folder, patch.object(verify, "ROOT", Path(folder)), patch("harness.impact.STATE", Path(folder)/"target/impact"),
              patch.object(sys, "argv", ["verify.py", "--dev"]), redirect_stdout(StringIO()),
              patch("harness.dev_checks.select", return_value=("word", "first")) as select,
              patch.object(verify.subprocess, "run", side_effect=PolicyTest.complete_candidate) as run):
            with patch.dict("os.environ", GITHUB_ACTIONS="true"):
                self.assertEqual(verify.main(), 0)
                select.assert_not_called()
                self.assertTrue(list(Path(folder).rglob("rebuild.json")))
            run.side_effect = subprocess.CalledProcessError(1, "cargo")
            self.assertEqual(verify.main(), 1)
            self.assertEqual(len(list(Path(folder).rglob("rebuild.json"))), 1)

    def test_dev_fallback_and_stale(self):
        with (TemporaryDirectory() as folder, patch.object(verify, "ROOT", Path(folder)), patch("harness.impact.STATE", Path(folder)/"target/impact"),
              patch.object(sys, "argv", ["verify.py", "--dev"]), redirect_stdout(StringIO()),
              patch("harness.dev_checks.select", return_value=None) as select,
              patch.object(verify.subprocess, "run", side_effect=PolicyTest.complete_candidate) as run):
            self.assertEqual(verify.main(), 0)
            for suite in verify.ENGINE_SUITES:
                for command in SUITES[suite]:
                    self.assertTrue(any(c.args[0][:len(command)] == command for c in run.call_args_list))
            select.side_effect = [("excel", "first"), ("excel", "second")]
            self.assertEqual(verify.main(), 1)
            sys.argv.append("all")
            with self.assertRaises(SystemExit), patch("sys.stderr", StringIO()):
                verify.main()


class EngineChecks(unittest.TestCase):
    def test_timing_failure_and_privacy(self):
        from rebuild.check_timing import measure
        with TemporaryDirectory() as folder:
            path = Path(folder) / "timings.jsonl"
            with self.assertRaisesRegex(ValueError, "failed"):
                with measure(path, ["python", "-B", "tests/rebuild/example.py", "PRIVATE"]):
                    raise ValueError("failed")
            data = json.loads(path.read_text())
            self.assertEqual(data["check"], "example.py")
            self.assertFalse(data["ok"])
            self.assertGreaterEqual(data["seconds"], 0)
            self.assertNotIn("PRIVATE", path.read_text())

    def test_comparison_counts_all_occurrences(self):
        from rebuild.check_timing import compare
        case = dict(check='truth.py', seconds=1, ok=True)
        self.assertEqual(compare([case, case], [case, case])[0]['runs'], 2)
        for changed in ([case], [case, dict(case, ok=False)], [case, dict(case, check='other')]):
            with self.assertRaises(ValueError):
                compare([case, case], changed)

    def test_automatic_selection(self):
        for path in ('src/rebuild/src/xml.rs', 'web/rebuild/view.ts',
                     'tests/rebuild/e6.py', 'tools/rebuild/a8_scan.py',
                     'tools/verify.py', 'tools/check_policy.py', 'tools/work.py'):
            with self.subTest(path=path):
                checks = required_checks([path], [])
                self.assertIn('rebuild', checks)
                self.assertFalse(set(checks) - {'rebuild', 'spec', 'work', 'design', 'regressions'})
        for scope in ('word', 'excel', 'pptx', 'shared'):
            self.assertIn('rebuild', required_checks([], [{'scope': scope}]))
        self.assertEqual(required_checks(['docs/rebuild/vertical.md'], []), ['design', 'rebuild', 'work'])

    def test_ci_keeps_release_artifacts_out_of_engine_runs(self):
        workflow = yaml.safe_load((verify.ROOT / ".github/workflows/ci.yml").read_text())
        release = "github.ref == 'refs/heads/main' || github.base_ref == 'main'"
        self.assertEqual(workflow["env"]["RELEASE_CHECKS"], "${{ " + release + " }}")
        jobs = workflow["jobs"]
        self.assertEqual(jobs["performance"]["if"], release)
        self.assertIn("github.base_ref == 'main'", jobs["performance-controls"]["if"])
        self.assertIn("github.ref == 'refs/heads/main'", jobs["pages"]["if"])
        self.assertEqual(set(jobs["pages"]["needs"]), {"preview", "performance", "lean", "tla"})
        steps = jobs["preview"]["steps"]
        for marker in ("cargo clippy", "--legacy all", "target/pages/", "path: dist/"):
            step, = [x for x in steps if marker in yaml.safe_dump(x)]
            self.assertEqual(step["if"], "env.RELEASE_CHECKS == 'true'")
        engine, = [x for x in steps if 'python tools/verify.py all' in x.get('run', '')]
        self.assertEqual(engine["if"], "env.RELEASE_CHECKS != 'true'")
        for job in ("lean", "tla"):
            self.assertTrue(any("env.RELEASE_CHECKS == 'true' && '--legacy'" in x.get("run", "")
                                for x in jobs[job]["steps"]))

    def test_active_dispatch(self):
        for args in ([], ['all'], ['regressions'], ['all', 'rebuild']):
            with (self.subTest(args=args), TemporaryDirectory() as folder,
                  patch.object(verify, "ROOT", Path(folder)), patch("harness.impact.STATE", Path(folder)/"target/impact"), patch.object(sys, "argv", ["verify.py", *args]),
                  patch("check_tracking.load", return_value={"cases": [{"scope":"word","regression_test":"x"}]}),
                  patch("harness.semantics.prepare"), patch("harness.semantics.finish"),
                  patch.object(verify, "browser_tests", return_value=nullcontext()),
                  patch.object(verify.subprocess, "run", side_effect=PolicyTest.complete_candidate) as run,
                  redirect_stdout(StringIO())):
                self.assertEqual(verify.main(), 0)
                commands = [call.args[0] for call in run.call_args_list]
                self.assertIn([sys.executable, 'tools/regressions.py'], commands)
                if args == ['regressions']:
                    self.assertEqual(len(commands), 1)
                    continue
                self.assertEqual(sum('tools/rebuild/check_candidate.py' in c for c in commands), 1)
                for name in ('spec', 'design', 'work', 'regressions'):
                    for command in SUITES[name]:
                        self.assertIn(command, commands)
                self.assertIn([sys.executable, '-B', 'tests/test_office_variations.py'], commands)
                self.assertFalse(any(c[0] in ('cargo', 'npm') or any(
                    token in ' '.join(map(str, c)) for token in
                    ('tests/word/', 'tests/excel/', 'ooxml/', 'second_browser', 'pptx_browser',
                     'tools/check.py', 'tools/check_phase41.py', 'prototype_checks', 'word_contract', 'tools/demo.py')) for c in commands))


class EvidencePolicyTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.policy = self.root/"tools/evidence_policy.json"
        self.policy.parent.mkdir()
        self.config()
        self.seed = self.root/"evidence/seed.dat"
        self.seed.parent.mkdir()
        self.seed.write_bytes(b"existing")
        self.copy = self.seed.with_name("copy.PNG")
        task = dict(id="demo", priority=1, files=["tools/sample.py", "tools/evidence_policy.json"],
                    checks=["work"], goal="demo", acceptance="ok")
        state = {}
        work.assign(self.root, {"demo": task}, state, ["dev", "qa"])
        self.row = state["demo"]
        (self.root/"tools/sample.py").write_text("new")
        mock = patch("work.run_checks", return_value=subprocess.CompletedProcess([], 0, "PASS"))
        self.run_checks = mock.start()
        self.addCleanup(mock.stop)

    def config(self, limit=5_000_000, allow=()):
        self.policy.write_text(json.dumps(dict(max_bytes=limit, allow=allow)))

    def submit(self, reason="coordinator"):
        work.advance(self.root, self.row, "submit", "dev", "note", allow_protected=reason)
        self.assertEqual(self.row["stage"], "review")
        self.run_checks.assert_called_once()

    def test_over_limit_even_after_deletion(self):
        self.seed.unlink()
        self.copy.write_bytes(b"a"*5_000_001)
        with self.assertRaisesRegex(work.CheckFailed, "5000001"):
            self.submit()
        self.run_checks.assert_not_called()

    def test_all_evidence_subdirectories_count(self):
        self.config(2)
        folder = self.seed.parent/"__pycache__"
        folder.mkdir()
        (folder/"demo").write_bytes(b"ab")
        self.copy.write_bytes(b"c")
        with self.assertRaisesRegex(work.CheckFailed, "3 bytes"):
            self.submit()

    def test_exact_limit(self):
        self.copy.write_bytes(b"a"*5_000_000)
        self.submit()

    def test_same_size_replacement_counts_entire_blob(self):
        self.config(7)
        self.seed.write_bytes(b"replaced")
        with self.assertRaisesRegex(work.CheckFailed, "8"):
            self.submit()

    def test_duplicate_png(self):
        self.copy.write_bytes(self.seed.read_bytes())
        with self.assertRaisesRegex(work.CheckFailed, "duplicate"):
            self.submit()

    def test_duplicate_deleted_source(self):
        self.seed.rename(self.copy)
        with self.assertRaisesRegex(work.CheckFailed, "duplicate"):
            self.submit()

    def test_duplicate_in_batch(self):
        self.copy.write_bytes(b"new")
        self.copy.with_name("second.png").write_bytes(b"new")
        with self.assertRaisesRegex(work.CheckFailed, "duplicate"):
            self.submit()

    def test_duplicate_in_batch_other_extension(self):
        self.copy.write_bytes(b"new")
        self.copy.with_name("second.dat").write_bytes(b"new")
        with self.assertRaisesRegex(work.CheckFailed, "duplicate"):
            self.submit()

    def exception(self, reason):
        self.copy.write_bytes(self.seed.read_bytes())
        blob = subprocess.check_output(["git", "hash-object", "--no-filters", str(self.copy)],
                                       cwd=self.root, text=True).strip()
        self.config(1, [dict(path="evidence/copy.PNG", blob=blob, reason=reason)])

    def test_allow_reason(self):
        self.exception("independent reproduction")
        self.submit()

    def test_blank_reason(self):
        self.exception(" ")
        with self.assertRaisesRegex(work.CheckFailed, "reason"):
            self.submit()

    def test_wrong_blob(self):
        self.exception("independent reproduction")
        self.copy.write_bytes(b"changed")
        with self.assertRaises(work.CheckFailed):
            self.submit()

    def test_protected_even_when_assigned(self):
        self.config(10)
        with self.assertRaisesRegex(ValueError, "--allow-protected"):
            self.submit(None)

    def test_deleted_policy(self):
        self.policy.unlink()
        with self.assertRaises(work.CheckFailed):
            self.submit()

    def test_ordinary_submission(self):
        self.submit(None)


if __name__ == "__main__":
    unittest.main()
