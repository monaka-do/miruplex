"""Deterministic controls for performance gates, independent of CPU speed."""
import unittest
from perf_metrics import quantiles, regression, summarize


def samples():
    def row(ms):
        return dict(ms={"total": ms}, capacity=2**20)
    return dict(builds=[dict(size=100), dict(size=100)], cases={
        "fixture": dict(rows=[[row(5), row(5)] for _ in range(32)],
                        stages=[dict(calls={"xml": 1}, ms={"xml": .2}) for _ in range(16)])})


class PerformanceTests(unittest.TestCase):
    def test_spikes_and_floor(self):
        data = samples()
        for _, candidate in data["cases"]["fixture"]["rows"][:7]:
            candidate["ms"]["total"] = 100
        self.assertEqual(summarize(data, [])[1], [])
        self.assertFalse(regression([(.1, .3)] * 32, ratio=1.2, floor=.30))
        self.assertFalse(regression([(10, 11)] * 32, ratio=1.2, floor=.30))

    def test_ct104_frequent_slowdown_with_variable_magnitude(self):
        pairs = [(1, 1.36)] * 18 + [(1, 1.1)] * 11 + [(1, .9)] * 3
        self.assertTrue(regression(pairs, ratio=1.2, floor=.30))
        self.assertFalse(regression([(1, 2)] * 23 + [(1, .8)] * 9, ratio=1.2, floor=.30))

    def test_sustained_delay_and_growth(self):
        data = samples()
        case = data["cases"]["fixture"]
        for _, candidate in case["rows"][:24]:
            candidate["ms"]["total"] += 3
            candidate["capacity"] *= 2
        data["builds"][1]["size"] = 120
        report, failures = summarize(data, [])
        self.assertIn("FAIL", report)
        self.assertEqual(failures, ["fixture/total", "fixture/capacity", "wasm/size"])

    def test_browser_order_and_warmup(self):
        blocks = []
        for tag in "abbabaab":
            rows = []
            for scene in ("first", "text", "gallery", "dense", "uhd"):
                for i in range(5 if scene == "first" else 7):
                    slow = tag == "b" and (not i or scene == "gallery")
                    rows.append(dict(scene=scene, dom=70 if slow else 10, json=1,
                                     transit=-.1001, roundtrip=3, svg=1, decode=1, frame=90))
            blocks.append(dict(tag=tag, rows=rows))
        self.assertEqual(summarize(samples(), blocks)[1], ["DOM/gallery"])
        with self.assertRaises(ValueError):
            summarize(samples(), blocks[:-1])
        # CT-105: a signed cross-clock delta is not a duration. Actual negative
        # same-clock durations must still fail, not be clamped to zero.
        blocks[1]["rows"][1]["roundtrip"] = -.1
        with self.assertRaises(ValueError):
            summarize(samples(), blocks)

    def test_bad_samples(self):
        self.assertEqual(quantiles(range(1, 21)), (10.5, 19))
        for values in [[], [-1], [float("nan")], [float("inf")]]:
            with self.assertRaises(ValueError):
                quantiles(values)
        data = samples()
        data["cases"]["fixture"]["rows"].pop()
        with self.assertRaises(ValueError):
            summarize(data, [])


if __name__ == "__main__":
    unittest.main()
