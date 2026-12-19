import json
import unittest

from work_metrics import metrics


def tracked(*actions):
    return dict(telemetry=1, history=[dict(action=a, note="private") for a in actions])


class MetricsTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
