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

    def cli(self, *args):
        import json
        from io import StringIO
        import work
        with patch("work.ROOT", self.root), patch("regressions.ROOT", self.root), \
             patch("work.verify_frozen_ooxml"), patch("sys.argv", ["work", *args]), \
             patch("sys.stdout", new_callable=StringIO) as out:
            work.main()
            return json.loads(out.getvalue())

    def review(self, generated=False):
        import json
        from types import SimpleNamespace
        test = self.root/self.data["test"]
        if generated:
            self.data["word_probe"] = dict(body="<w:p/>", text="expected")
            test.unlink()
        (self.root/"tracking/work.yaml").write_text(json.dumps([
            dict(id="demo", priority=1, goal="test", acceptance="check", files=["tools/demo.py"])]))
        self.cli("assign", "dev", "peer")
        (self.root/"tools").mkdir()
        (self.root/"tools/demo.py").write_text("new")
        with patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="PASS")):
            self.cli("submit", "demo", "dev", "ok")
        path = self.root/"target/finding"
        path.write_text(json.dumps(self.data))
        self.state = self.root/"target/work/state.json"
        self.test = test
        self.files = [self.state, self.md, self.path, self.test]
        self.old = self.snapshot()
        return ("changes", "demo", "peer", "check", "--finding", str(path))

    def snapshot(self):
        return [p.read_bytes() if p.exists() else None for p in self.files]

    def interrupt(self, target, generated=False):
        args = self.review(generated)
        replace = Path.replace

        def stop(path, dest):
            result = replace(path, dest)
            if dest == target:
                raise SystemExit("interrupt")
            return result

        with patch("regressions.run"), patch("regressions.subprocess.run"), \
             patch.object(Path, "replace", stop), self.assertRaises(SystemExit):
            self.cli(*args)

    def test_doctor_after_ledger(self):
        self.interrupt(self.path)
        self.assertNotEqual(self.before(), tuple(self.old[1:3]))
        interrupted = self.snapshot()
        self.assertIn(b'pending_finding', interrupted[0])
        times = [f.stat().st_mtime_ns for f in self.files]
        report = self.cli("doctor")
        self.assertEqual(report["status"], "pending")
        self.assertEqual(report["case"], "CT-33")
        self.assertEqual(report["files"]["tracking/cases.yaml"], "written")
        self.assertEqual(interrupted, self.snapshot())
        self.assertEqual(times, [f.stat().st_mtime_ns for f in self.files])
        with self.assertRaisesRegex(ValueError, "doctor"):
            self.cli("assign", "a", "b")
        self.assertEqual(self.cli("doctor", "--fix")["status"], "repaired")
        self.assertEqual(self.snapshot(), self.old)
        self.assertEqual(self.cli("doctor", "--fix")["status"], "clean")

    def test_doctor_partial_conflict(self):
        self.interrupt(self.md, generated=True)
        self.assertTrue(self.test.exists())
        report = self.cli("doctor")
        self.assertEqual(report["files"]["counterexamples.md"], "written")
        self.assertEqual(report["files"]["tracking/cases.yaml"], "original")
        generated = self.test.read_bytes()
        self.test.write_text("changed independently")
        before = self.snapshot()
        self.assertEqual(self.cli("doctor", "--fix")["status"], "conflict")
        self.assertEqual(before, self.snapshot())
        self.test.write_bytes(generated)
        self.assertEqual(self.cli("doctor", "--fix")["status"], "repaired")
        self.assertEqual(self.snapshot(), self.old)

    def test_doctor_temporary_inputs(self):
        from work import manifest
        args = self.review()
        before = manifest(self.root)
        replace = Path.replace
        seen = []

        def observe(path, dest):
            if dest == self.md:
                seen.append(manifest(self.root))
            return replace(path, dest)

        with patch("regressions.run"), patch("regressions.subprocess.run"), \
             patch.object(Path, "replace", observe):
            self.assertEqual(self.cli(*args)["findings"], ["CT-33"])
        self.assertEqual(seen, [before])
        self.assertEqual(self.cli("doctor")["status"], "clean")

    def test_doctor_with_proposal(self):
        import json
        from work import manifest
        args = self.review() + ("--proposal", "idea", "basis", "check", "duplicates", "0", "retry")
        proposals = self.root/"tracking/proposals.json"
        before = manifest(self.root)
        replace = Path.replace
        extras = []

        def stop(path, dest):
            if dest != proposals:
                return replace(path, dest)
            extras.extend(set(manifest(self.root)) - set(before))
            replace(path, dest)
            raise SystemExit("proposal saved before state")

        with patch("regressions.run"), patch("regressions.subprocess.run"), \
             patch.object(Path, "replace", stop), self.assertRaises(SystemExit):
            self.cli(*args)
        self.assertEqual(extras, [])
        recorded, = json.loads(proposals.read_text())
        self.assertEqual((recorded["metric"], recorded["predicted"], recorded["method"]),
                         ("duplicates", "0", "retry"))
        self.assertEqual(self.cli("doctor", "--fix")["status"], "repaired")
        with patch("regressions.run"), patch("regressions.subprocess.run"):
            self.assertEqual(self.cli(*args)["proposal_ids"], [recorded["id"]])
        self.assertEqual(json.loads(proposals.read_text()), [recorded])

    def test_doctor_retry(self):
        self.interrupt(self.path, generated=True)
        written = self.md.read_bytes()
        self.md.write_bytes(written + b"# human edit")
        frozen = self.snapshot()
        self.assertEqual(self.cli("doctor", "--fix")["status"], "conflict")
        self.assertEqual(self.snapshot(), frozen)
        self.md.write_bytes(written)
        replace = Path.replace

        def stop(path, dest):
            result = replace(path, dest)
            if dest == self.path:
                raise SystemExit("interrupted repair")
            return result

        with patch.object(Path, "replace", stop), self.assertRaises(SystemExit):
            self.cli("doctor", "--fix")
        files = self.cli("doctor")["files"]
        self.assertEqual(files["tracking/cases.yaml"], "original")
        self.assertEqual(files["counterexamples.md"], "written")
        self.assertEqual(self.cli("doctor", "--fix")["status"], "repaired")
        self.assertEqual(self.snapshot(), self.old)

    def test_doctor_after_plan(self):
        self.assertEqual(self.cli("doctor")["status"], "clean")
        self.assertFalse((self.root/"target").exists())
        self.interrupt(self.root/"target/work/state.json", generated=True)
        self.assertEqual(self.snapshot()[1:], self.old[1:])
        self.assertEqual(set(self.cli("doctor")["files"].values()), {"original"})
        self.assertEqual(self.cli("doctor", "--fix")["status"], "repaired")
        self.assertEqual(self.snapshot(), self.old)

    def test_doctor_after_generated_test(self):
        args = self.review(generated=True)
        with patch("regressions.run"), patch("regressions.subprocess.run"), \
             patch("review_finding._replace", side_effect=OSError("no space")), \
             self.assertRaises(OSError):
            self.cli(*args)
        self.assertEqual(self.cli("doctor")["files"][self.data["test"]], "written")
        self.assertEqual(self.cli("doctor", "--fix")["status"], "repaired")
        self.assertEqual(self.snapshot(), self.old)
        with patch("regressions.run"), patch("regressions.subprocess.run"):
            self.assertEqual(self.cli(*args)["findings"], ["CT-33"])
        ledger.check(ledger.load(self.path))
        self.assertEqual(self.cli("doctor")["status"], "clean")

    def test_doctor_validation_failure(self):
        self.data["fixture"] = "unknown"
        args = self.review(generated=True)
        with patch("regressions.run"), patch("regressions.subprocess.run"), \
             self.assertRaisesRegex(ValueError, "fixtures"):
            self.cli(*args)
        self.assertEqual(self.snapshot(), self.old)
        self.assertEqual(self.cli("doctor")["status"], "clean")

    def test_registration_metadata(self):
        from datetime import datetime, timezone
        args = self.review()
        before = datetime.now(timezone.utc)
        with patch("regressions.run"), patch("regressions.subprocess.run"):
            self.cli(*args)
        row = ledger.load(self.path)["cases"][-1]
        self.assertEqual(row.get("registration_version"), 2)
        self.assertEqual(row["files"], ["tools/demo.py"])
        registered = datetime.fromisoformat(row["registered_at"])
        self.assertLessEqual(before, registered)
        self.assertLessEqual(registered, datetime.now(timezone.utc))

    def test_registration_validation(self):
        doc = ledger.load(self.path)
        ledger.check(doc)  # Legacy entries have no registration fields.
        row = doc["cases"][-1]
        row.update(registration_version=2, registered_at="2026-12-21T01:02:03Z",
                   files=["src/lib.rs"])
        ledger.check(doc)
        for invalid in (dict(registration_version=1), dict(registered_at="2026-12-21"),
                        dict(registered_at="invalid"), dict(files="src/lib.rs"),
                        dict(files=["../x"]), dict(files=["/outside"]), dict(files=[""]),
                        dict(files=["a", "a"])):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ledger.check(dict(doc, cases=doc["cases"][:-1]+[dict(row, **invalid)]))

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
