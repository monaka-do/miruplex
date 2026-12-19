"""Test W5 without launching a browser."""
import unittest

from timing import evaluate


def samples():
    return {f"{width}-{case}-{state}": [dict(dom=25, frame=50) for _ in range(30)]
            for width in (390, 1100) for case in ("sample", "paragraphs")
            for state in ("first", "repeat")}


class TimingTest(unittest.TestCase):
    def test_exact_rank_and_limits(self):
        for case, limit in (("sample", 1000), ("paragraphs", 3000)):
            groups = samples()
            key = f"390-{case}-repeat"
            groups[key][0]["frame"] = 9000
            groups[key][1]["frame"] = limit
            self.assertEqual(evaluate(groups)[key]["p95"], limit)
            groups[key][1]["frame"] += 0.001
            with self.assertRaisesRegex(ValueError, "p95"):
                evaluate(groups)

    def test_exact_groups_and_counts(self):
        groups = samples()
        key = "1100-sample-first"
        rows = groups.pop(key)
        for altered in (groups, dict(groups, bogus=rows), groups | {key: rows[:-1]},
                        groups | {key: rows + rows[:1]}, groups | {key: None}):
            with self.assertRaises(ValueError):
                evaluate(altered)

    def test_failed_and_invalid_values_even_in_one_trial(self):
        for row in (None, {}, {"error": "timeout"}, {"error": "unexpected display"},
                    {"dom": 1, "frame": 2, "error": "bad"}, {"dom": -1, "frame": 2},
                    {"dom": 3, "frame": 2}, {"dom": False, "frame": 1},
                    *({"dom": 0, "frame": v} for v in (True, "1", None, float("nan"), float("inf"), 10000))):
            with self.subTest(row=row), self.assertRaises(ValueError):
                groups = samples()
                groups["1100-paragraphs-first"][29] = row
                evaluate(groups)


if __name__ == "__main__":
    unittest.main()
