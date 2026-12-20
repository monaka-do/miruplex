"""Remove one selected suite at a time in memory, never editing the checkout."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import check_policy
import test_check_policy

original = check_policy.required_checks
for remove in (None, "excel", "word", "pptx_browser"):
    def select(files, rows):
        return [s for s in original(files, rows) if s != remove]

    case = test_check_policy.PolicyTest("test_h01_shared_changes")
    with patch.object(test_check_policy, "required_checks", select):
        result = case.run()
    print("omitted:", remove, "failures:", len(result.failures), "errors:", len(result.errors))
    if result.errors or result.testsRun != 1 or result.skipped:
        raise SystemExit("invalid test run")
    if bool(result.failures) != bool(remove):
        raise SystemExit("unexpected detection result")
    if remove and not all(remove in trace for _, trace in result.failures):
        raise SystemExit("unrelated failure")
