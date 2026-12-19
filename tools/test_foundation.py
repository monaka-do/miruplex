"""Run the exported project with the Python standard library in an empty directory."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from check_tracking import load
from export_harness import export
from harness.memory import review_hints, validate_guidance


class Targeting(unittest.TestCase):
    def test_legacy_replay_with_and_without_local_history(self):
        hints = load("tracking/review-hints.yaml")
        old = dict(id="word-p0-trial", cases=[f"CT-{n}" for n in range(156, 161)],
                   files=["tests/word/reader.rs"])
        history = {"old": dict(task=old, history=[dict(action="changes", note="ambiguous")])}
        for state in ({}, history):
            for n in range(157, 162):
                task = dict(cases=[f"CT-{n}"], files=["tests/word/boundaries.py"])
                notes = review_hints(task, state, hints)
                self.assertEqual(len(notes), int(n in {159, 161}))
                if notes:
                    self.assertIn("numPr" if n == 159 else "Fallback", notes[0]["untrusted_note"])
        with self.assertRaises(ValueError):
            validate_guidance(hints, {"CT-159"})

    def test_new_finding_does_not_spread_to_prior_cases(self):
        event = dict(action="changes", note="specific", cases=["A"], finding="C")
        old = dict(id="both", files=["src/f"], cases=["A", "B"])
        state = {"old": dict(task=old, history=[event])}
        for key in ("A", "B", "C"):
            self.assertEqual(bool(review_hints(dict(old, cases=[key]), state)), key in ("A", "C"))


class ExportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        archive = self.root/"demo.zip"
        export(archive)
        with ZipFile(archive) as z:
            self.assertFalse(any(n.startswith(("target/", "tracking/", "evidence/")) for n in z.namelist()))
            z.extractall(self.root)
        self.source = self.root/"src/label.py"
        self.config = self.root/"harness.json"

    def cli(self, *args, fail=False):
        result = subprocess.run([sys.executable, "-S", "-m", "harness", *args], cwd=self.root,
                                env={"PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1"},
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode != 0, fail, result.stderr or result.stdout)
        return result.stderr if fail else json.loads(result.stdout)

    def test_lifecycle(self):
        job = self.cli("cycle", "dev", "peer")
        self.assertEqual(job["task"]["cases"], ["LABEL-1"])
        self.assertEqual(self.cli("cycle", "dev", "peer"), job)
        self.source.write_text("def label(value): return value.replace(' ', '')\n")
        self.assertIn("checks failed", self.cli("submit", "trim-label", "dev", "test", fail=True))
        self.source.write_text("def label(value): return value.strip()\n")
        self.assertEqual(self.cli("submit", "trim-label", "dev", "fixed")["stage"], "review")
        self.cli("approve", "trim-label", "dev", "self", fail=True)
        self.cli("changes", "trim-label", "peer", "bad", "--case", "unknown", fail=True)
        self.cli("changes", "trim-label", "peer", "add test", "--case", "LABEL-1")
        with (self.root/"tests/test_label.py").open("a") as f:
            f.write("\n    def test_edges(self): self.assertEqual(label(' B '), 'B')\n")
        self.cli("submit", "trim-label", "dev", "added")
        self.source.write_text("def label(value):\n    return value.strip()\n")
        self.cli("approve", "trim-label", "peer", "stale", fail=True)
        self.cli("recheck", "trim-label", "dev", "format")
        self.assertEqual(self.cli("approve", "trim-label", "peer", "ok")["stage"], "done")
        self.assertEqual(self.cli("cycle", "dev", "peer")["next"], "idle")
        metrics = self.cli("metrics")
        self.assertEqual(metrics["check_failure"]["count"], 1)
        self.assertEqual(metrics["review_return"]["rate"], .5)

    def test_probe_isolation(self):
        before = self.source.read_bytes()
        self.assertEqual(self.cli("probe")["detected"], 1)
        path = self.root/"probes.json"
        probe = json.loads(path.read_text())[0]
        from harness.probes import evaluate
        from harness.__main__ import Project
        for change, expected in (("return value.strip()", "survived"), ("return (", "invalid")):
            report = evaluate(Project(self.root), [dict(probe, after=change)])
            self.assertEqual(report["probes"][0]["result"], expected)
        self.assertEqual(self.source.read_bytes(), before)
        (self.root/"tests/test_label.py").unlink()
        self.cli("verify", fail=True)

    def test_path_and_config_changes(self):
        self.cli("cycle", "dev", "peer")
        self.source.write_text("def label(value): return value.strip()\n")
        data = json.loads(self.config.read_text())
        data["checks"]["unit"] = ["{python}", "-V"]
        self.config.write_text(json.dumps(data))
        self.assertIn("configuration changed", self.cli("submit", "trim-label", "dev", "bad", fail=True))
        for name in ("../other", "/tmp/file", "src/../other", "target/work/state.json"):
            data["tasks"][0]["files"] = [name]
            self.config.write_text(json.dumps(data))
            self.cli("plan", fail=True)


if __name__ == "__main__":
    unittest.main()
