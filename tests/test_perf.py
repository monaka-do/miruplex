"""Deterministic controls for performance gates, independent of CPU speed."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from perf_controls import controls
from perf_metrics import quantiles, regression, summarize, write_report


def samples():
    def row(ms):
        return dict(ms={"total": ms}, capacity=2**20)
    return dict(builds=[dict(size=100), dict(size=100)], cases={
        "fixture": dict(rows=[[row(5), row(5)] for _ in range(32)],
                        stages=[dict(calls={"xml": 1}, ms={"xml": .2}) for _ in range(16)])})


def browser():
    sequence = ["first"] * 5 + ["gallery", "dense", "uhd", "text"] * 7
    return [dict(tag=tag, version="test", rows=[
        dict(scene=scene, dom=40, frame=60, roundtrip=2, json=1, svg=2, decode=1)
        for scene in sequence]) for tag in "abbabaab"]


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

        with TemporaryDirectory() as folder:
            out = Path(folder)
            self.assertEqual(write_report(out, data, []), failures)
            self.assertEqual((out/"summary.md").read_text(encoding="utf-8"), report)
            details = (out/"failures.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(details), 3)
            for detail in details:
                self.assertIn("- " + detail, report)
                self.assertNotIn("::", detail)
            self.assertIn("fixture/total gate medians 5.000000 → 8.000000 ms", details[0])
            self.assertIn("slower 24/32 pairs (limits >20% and >0.30 ms and >=24/32)", details[0])
            self.assertIn("fixture/capacity 1048576 → 2097152 bytes", details[1])
            self.assertIn("wasm/size 100 → 120 bytes (limit >10%)", details[2])

    def test_pass_has_no_failure_file(self):
        with TemporaryDirectory() as folder:
            out = Path(folder)
            self.assertEqual(write_report(out, samples(), []), [])
            self.assertFalse((out/"failures.txt").exists())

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
        # The displayed pooled median is 10 but the four block medians
        # are 40, 40, 40 and 10. The gate uses their median, 40.
        for i, block in enumerate(b for b in blocks if b["tag"] == "b"):
            gallery = [r for r in block["rows"] if r["scene"] == "gallery"][1:]
            for r in gallery[:3 if i < 3 else 6]:
                r["dom"] = 10
        report, failures = summarize(samples(), blocks)
        self.assertCountEqual(failures, ["DOM/gallery", "DOM/cold", "Tail/gallery"])
        self.assertIn("DOM/gallery gate medians 10.000000 → 40.000000 ms", report)
        self.assertIn("slower 3/4 pairs (limits >35% and >4.00 ms and >=3/4)", report)
        with self.assertRaises(ValueError):
            summarize(samples(), blocks[:-1])
        # CT-105: a signed cross-clock delta is not a duration. Actual negative
        # same-clock durations must still fail, not be clamped to zero.
        blocks[1]["rows"][1]["roundtrip"] = -.1
        with self.assertRaises(ValueError):
            summarize(samples(), blocks)

    def test_independent_browser_signals(self):
        for cold, tail, paint, expected in [
                (200, 0, 0, "DOM/cold"), (0, 1500, 0, "Tail/first"),
                (0, 0, 100, "Paint/first")]:
            blocks = browser()
            for b in blocks:
                if b["tag"] == "b":
                    for i, row in enumerate(b["rows"][:5]):
                        delay = cold if i == 0 else tail if i == 1 else 0
                        row["dom"] += delay
                        row["frame"] += delay + paint
            self.assertEqual(summarize(samples(), blocks)[1], [expected])

    def test_isolated_noise_and_invalid_clock(self):
        blocks = browser()
        for row in blocks[1]["rows"][:3]:
            row["dom"] += 1500
            row["frame"] += 1800
        self.assertEqual(summarize(samples(), blocks)[1], [])
        blocks[2]["rows"][1]["frame"] = 10
        with self.assertRaises(ValueError):
            summarize(samples(), blocks)

    def test_consistent_delay_requires_every_pair(self):
        for delays, expected in [([10, 10, 10, 4], []), ([12, 12, 6, 6], []),
                                 ([10, 10, 10, 5], ["DOM/dense"])]:
            blocks = browser()
            for block, delta in zip((b for b in blocks if b["tag"] == "b"), delays):
                for row in block["rows"]:
                    if row["scene"] == "dense":
                        row["dom"] += delta
                        row["frame"] += delta
            self.assertEqual(summarize(samples(), blocks)[1], expected)

    def test_controls_on_identical_builds(self):
        data = samples()
        for build in data["builds"]:
            build["hash"] = "same"
        for scene in ["mixed", "charts"]:
            case = samples()["cases"]["fixture"]
            for pair in case["rows"]:
                for row in pair:
                    row["ms"].update(dict.fromkeys(
                        "copy open json_decode media gallery dense uhd text line32 columns3d".split(), 1))
            data["cases"][scene] = case
        blocks = browser()
        result = controls(data, blocks)
        self.assertEqual(result["aa_failures"], [])
        self.assertEqual(len(result["probes"]), 5)
        for probe in result["probes"].values():
            self.assertEqual(probe["status"], "detected")
        self.assertEqual(result["probes"]["dense+10ms"]["legacy"], "missed")
        self.assertEqual(blocks, browser())
        data["builds"][0]["hash"] = "different"
        with self.assertRaises(ValueError):
            controls(data, blocks)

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
