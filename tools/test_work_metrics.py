import json
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import work
from work_metrics import metrics


def tracked(*actions):
    return dict(telemetry=1, history=[dict(action=a, note="private") for a in actions])


class MetricsTest(unittest.TestCase):
    def test_approval_time_excludes_incomplete_and_unknown(self):
        one = dict(tracked("submit","approve"),stage="done",outcome={"elapsed_seconds":8})
        two = dict(tracked("check_failed","submit","approve"),stage="done",outcome={"elapsed_seconds":20})
        report = metrics({"one":one,"two":two,"unfinished":tracked("submit"),
                          "legacy":dict(stage="done",history=[])})
        self.assertEqual(report["approval_seconds"]["single_attempt"], dict(count=1,median=8))
        self.assertEqual(report["approval_seconds"]["multiple_attempts"], dict(count=1,median=20))
        self.assertEqual(report["approval_seconds"]["missing"],1)
        self.assertEqual(report["approval_seconds"]["all"],dict(count=2,median=14))

    def test_denominators(self):
        a = tracked("check_failed", "submit", "recheck", "changes", "submit", "approve")
        a["history"][3]["finding"] = "CT-162"
        report = metrics({"a": a, "archive/b": tracked("submit", "changes", "cancel"),
                          "pending": tracked("submit")})
        self.assertEqual(report["check_failure"], dict(count=1, total=6, rate=1/6))
        self.assertEqual(report["resubmission"], dict(count=1, total=4, rate=1/4))
        self.assertEqual(report["review_return"], dict(count=2, total=3, rate=2/3))
        self.assertEqual(report["review_with_finding"], dict(count=1, total=3, rate=1/3))
        self.assertIsNone(report["true_miss_rate"])
        for secret in ("private", "CT-162", "archive/b"):
            self.assertNotIn(secret, json.dumps(report))

    def test_old_unknown_and_observed_zero_are_distinct(self):
        old = dict(history=[dict(action="submit"), dict(action="changes")])
        report = metrics({"old": old, "new": tracked("submit")})
        self.assertEqual(report["assignments"], 1)
        self.assertEqual(report["legacy"]["review_return"]["rate"], 1)
        self.assertIsNone(report["legacy"]["review_with_finding"])
        self.assertIsNone(report["legacy"]["check_failure"])
        self.assertIsNone(report["review_with_finding"]["rate"])
        self.assertEqual(report["check_failure"]["rate"], 0)
        self.assertIsNone(metrics({})["check_failure"]["rate"])



class OutcomeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root/"tracking").mkdir()
        (self.root/"tools").mkdir()
        self.source = self.root/"tools/demo.py"
        self.source.write_text("old")
        self.ledger = self.root/"tracking/cases.yaml"
        self.cases = [{"id": "CT-01"}]
        self.save_cases()
        self.state = self.root/"target/work/state.json"
        task = dict(id="one", priority=1, goal="test", acceptance="check",
                    files=["tools/demo.py"], checks=["work"])
        (self.root/"tracking/work.yaml").write_text(json.dumps([task]))
        for override in (patch("work.ROOT", self.root), patch("work.verify_frozen_ooxml"),
                         patch("work.run_checks", return_value=SimpleNamespace(returncode=0, stdout="ok"))):
            self.run_checks = override.start()
            self.addCleanup(override.stop)
        with patch("harness.metrics.now", create=True, return_value="2026-01-01T23:59:57+00:00"):
            self.cli("assign", "dev", "qa")
        self.source.write_text("updated")

    def save_cases(self):
        self.ledger.write_text(json.dumps(dict(cases=self.cases)))

    def cli(self, *args):
        with patch("sys.argv", ["work", *args]), patch("sys.stdout", new_callable=StringIO) as result:
            work.main()
            return json.loads(result.getvalue())

    def approve(self):
        with patch("harness.metrics.now", create=True, return_value="2026-01-02T00:00:00+00:00"):
            self.cli("approve", "one", "qa", "verified")

    def task(self):
        return self.cli("status", "--task", "one")["active_and_done"]["one"]["outcome"]

    def test_completed_outcomes(self):
        self.cli("submit", "one", "dev", "new")
        with patch.object(self.run_checks.return_value, "returncode", 1), self.assertRaises(work.CheckFailed):
            self.cli("recheck", "one", "dev", "failure")

        def edit(*args):
            self.source.write_text("concurrent change")
            return SimpleNamespace(returncode=0, stdout="ok")
        with patch("work.run_checks", side_effect=edit), self.assertRaises(work.CheckFailed):
            self.cli("recheck", "one", "dev", "interrupted")
        self.cli("recheck", "one", "dev", "rechecked")
        self.cli("changes", "one", "qa", "revise")
        self.source.write_text("revised")
        self.cli("submit", "one", "dev", "fixed")
        self.approve()
        self.assertEqual(self.task()["version"], 2)
        self.cli("outcome", "one", "--ci-failed", "4321")
        self.cases.extend([
            dict(id="CT-02", registered_at="2026-01-01T23:59:59Z", files=["tools/demo.py"]),
            dict(id="CT-03", registered_at="2026-01-02T00:00:00Z", files=["tools/demo.py"]),
            dict(id="CT-04", registered_at="2026-01-02T00:00:01Z", files=["tools/demo.pyc"]),
            dict(id="CT-05", registered_at="2026-01-02T00:00:02Z", files=["tools/other", "tools/demo.py"])])
        for case in self.cases[1:]:
            case["registration_version"] = 2
        self.save_cases()
        report = self.cli("metrics")
        row = self.task()
        self.assertEqual(row, json.loads(self.state.read_text())["one"]["outcome"])
        self.assertEqual(row["ci_run_id"], "4321")
        self.assertNotIn("4321", json.dumps(report))
        for key, value in dict(ci_failed=1, related_cases=1, rechecks=3, returns=1, elapsed_seconds=3).items():
            self.assertEqual(row[key], value)
            self.assertEqual(report["outcomes"][key], dict(known=1, unknown=0, total=value, mean=value))
        with self.assertRaises(ValueError):
            self.cli("outcome", "one", "--ci-passed", "4322")
        self.assertEqual(self.task(), row)

    def test_unknown_and_zero(self):
        self.cli("submit", "one", "dev", "new")
        self.approve()
        self.assertIsNone(self.task()["ci_failed"])
        self.assertEqual(self.cli("metrics")["outcomes"]["ci_failed"],
                         dict(known=0, unknown=1, total=None, mean=None))
        self.cli("outcome", "one", "--ci-passed", "123")
        report = self.cli("metrics")
        for key in ("ci_failed", "related_cases", "rechecks", "returns"):
            self.assertEqual(self.task()[key], 0)
            self.assertEqual(report["outcomes"][key], dict(known=1, unknown=0, total=0, mean=0))
        self.cases.append(dict(id="CT-02"))
        self.save_cases()
        self.assertIsNone(self.task()["related_cases"])
        self.assertIsNone(self.cli("metrics")["outcomes"]["related_cases"]["total"])

    def test_retired_case_boundary(self):
        retired = {"CT-02": {"title": "removed", "reason": "before"}}
        self.ledger.write_text(json.dumps(dict(cases=self.cases, retired=retired)))
        self.cli("submit", "one", "dev", "new", "--allow-protected", "fixture")
        self.approve()
        self.cases.append(dict(id="CT-03", registration_version=2, registered_at="2026-01-02T00:00:01Z",
                               files=["tools/other.py"]))
        self.ledger.write_text(json.dumps(dict(cases=self.cases, retired=retired)))
        self.assertEqual(self.task()["related_cases"], 0)
        retired["CT-04"] = {"title": "removed", "reason": "after"}
        self.ledger.write_text(json.dumps(dict(cases=self.cases, retired=retired)))
        self.assertIsNone(self.task()["related_cases"])

    def test_incomplete_case_coverage(self):
        self.cli("submit", "one", "dev", "new")
        self.approve()
        for row in (dict(id="CT-02", registration_version=2, registered_at="2026-01-02T00:00:01Z",
                         files=[]),
                    dict(id="CT-03", registration_version=2, registered_at="2026-01-02T00:00:01Z",
                         files=["tools/demo.py"])):
            self.cases[1:] = [row]
            self.save_cases()
            self.assertIsNone(self.task()["related_cases"])
        self.ledger.unlink()
        self.assertIsNone(self.task()["related_cases"])

    def test_legacy_has_no_fabricated_values(self):
        self.cli("submit", "one", "dev", "new")
        self.approve()
        rows = json.loads(self.state.read_text())
        rows["one"].pop("outcome", None)
        self.state.write_text(json.dumps(rows))
        for key, values in self.cli("metrics")["outcomes"].items():
            self.assertIsNone(self.task()[key])
            self.assertEqual(values, dict(known=0, unknown=1, total=None, mean=None))
        self.assertEqual(json.loads(self.state.read_text()), rows)

    def test_ci_requires_approval(self):
        with self.assertRaises(ValueError):
            self.cli("outcome", "one", "--ci-passed", "123")
        self.cli("submit", "one", "dev", "new")
        self.approve()
        with self.assertRaises(ValueError):
            self.cli("outcome", "one", "--ci-failed", "invalid")


if __name__ == "__main__":
    unittest.main()
