"""Deterministic controls for performance gates, independent of CPU speed."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import unittest
from perf_controls import controls
from perf_validation import CASES
from perf_metrics import browser_phases, quantiles, regression, summarize, write_report


def samples():
    def case(spec):
        def row():
            ms = dict.fromkeys(["copy", "open", "json_decode", "media", *spec["slides"]], 0)
            ms["copy"] = 5
            return dict(ms=dict(ms, total=5), capacity=2**20)
        def stage():
            return dict(calls=dict.fromkeys(spec["required"], 1), ms=dict.fromkeys(spec["required"], .2))
        return dict(rows=[[row(), row()] for _ in range(32)], stages=[stage() for _ in range(16)])
    return dict(builds=[dict(size=100, hash="same") for _ in range(3)],
                cases={name: case(spec) for name, spec in CASES.items()})


def browser(base="images", current="images"):
    def row(scene, mode):
        calls = int(mode == "all" or scene in ("gallery", "uhd"))
        return dict(scene=scene, dom=40, frame=60, roundtrip=2, json=1, svg=2, decode=1,
                    svgStages=dict(parse=.5, validate=.5, transfer=.2, fonts=.1, layout=.7),
                    viewportMode=mode, viewportCalls=None if mode == "legacy" else calls,
                    viewportMs=None if mode == "legacy" else calls * .5)

    sequence = ["first"] * 5 + ["gallery", "dense", "uhd", "text"] * 7
    return [dict(tag=tag, version="test", rows=[
        row(scene, base if tag == "a" else current) for scene in sequence]) for tag in "abbabaab"]


class PerformanceTests(unittest.TestCase):
    def test_image_stage_accounting(self):
        from phase51 import validate
        rows = [dict(scene=name, bitmap=0, canvas=0, png=0, svgDecode=0, decode=2,
                     resizes=0, placements=count)
                for name, count in zip(("first", "gallery", "dense", "uhd", "text"),
                                       (0, 12, 0, 1, 0))]
        rows[3].update(bitmap=1, canvas=.25, png=.25, svgDecode=.5, resizes=1)
        validate(rows, 1, 1)
        for bad in (dict(canvas=None), dict(bitmap=float("nan")), dict(png=-1),
                    dict(placements=0), dict(resizes=0), dict(svgDecode=.6)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate([*rows[:3], rows[3] | bad, rows[4]], 1, 1)


    def test_spikes_and_floor(self):
        data = samples()
        for _, candidate in data["cases"]["mixed"]["rows"][:7]:
            candidate["ms"].update(total=100, copy=100)
        self.assertEqual(summarize(data, [])[1], [])
        self.assertFalse(regression([(.1, .3)] * 32, ratio=1.2, floor=.30))
        self.assertFalse(regression([(10, 11)] * 32, ratio=1.2, floor=.30))

    def test_ct104_frequent_slowdown_with_variable_magnitude(self):
        pairs = [(1, 1.36)] * 18 + [(1, 1.1)] * 11 + [(1, .9)] * 3
        self.assertTrue(regression(pairs, ratio=1.2, floor=.30))
        self.assertFalse(regression([(1, 2)] * 23 + [(1, .8)] * 9, ratio=1.2, floor=.30))

    def test_sustained_delay_and_growth(self):
        data = samples()
        case = data["cases"]["mixed"]
        for _, candidate in case["rows"][:24]:
            # Spread the 3 ms loss so no individual stage crosses its own gate.
            candidate["ms"].update(copy=6, total=8)
            for key in ("open", "json_decode", "media", "text", "gallery", "dense", "uhd"):
                candidate["ms"][key] = 2 / 7
            candidate["capacity"] *= 2
        data["builds"][1]["size"] = 120
        report, failures = summarize(data, [])
        self.assertIn("FAIL", report)
        self.assertEqual(failures, ["mixed/total", "mixed/capacity", "wasm/size"])

        with TemporaryDirectory() as folder:
            out = Path(folder)
            self.assertEqual(write_report(out, data, []), failures)
            self.assertEqual((out/"summary.md").read_text(encoding="utf-8"), report)
            details = (out/"failures.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(details), 3)
            for detail in details:
                self.assertIn("- " + detail, report)
                self.assertNotIn("::", detail)
            self.assertIn("mixed/total gate medians 5.000000 → 8.000000 ms", details[0])
            self.assertIn("slower 24/32 pairs (limits >20% and >0.30 ms and >=24/32)", details[0])
            self.assertIn("mixed/capacity 1048576 → 2097152 bytes", details[1])
            self.assertIn("wasm/size 100 → 120 bytes (limit >10%)", details[2])

    def test_pass_has_no_failure_file(self):
        with TemporaryDirectory() as folder:
            out = Path(folder)
            self.assertEqual(write_report(out, samples(), []), [])
            self.assertFalse((out/"failures.txt").exists())

    def test_browser_order_and_warmup(self):
        blocks = browser()
        for block in blocks:
            seen = set()
            for row in block["rows"]:
                scene = row["scene"]
                slow = block["tag"] == "b" and (scene not in seen or scene == "gallery")
                row.update(dom=70 if slow else 10, transit=-.1001, frame=90)
                seen.add(scene)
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

    def test_browser_phases_partition_every_launch(self):
        blocks = browser()
        for block in blocks:
            block["rows"][0].update(dom=30, frame=50)
            dense = [r for r in block["rows"] if r["scene"] == "dense"]
            for cycle, row in enumerate(dense, 1):
                delay = 1000 if cycle == 1 and block["tag"] == "b" else 0
                row.update(dom=40 + cycle + delay, frame=60 + cycle + delay)
        report, failures = summarize(samples(), blocks)
        # Cycle 1 appears in the diagnostics but remains outside every gate.
        self.assertEqual(failures, [])
        self.assertIn("| first | cold | 4 | 30.000 / 30.000 |", report)
        self.assertIn("| first | reopen | 16 | 40.000 / 40.000 |", report)
        self.assertIn("| dense | cycle 1 | 4 | 41.000 / 41.000 | 1041.000 / 1041.000 | "
                      "61.000 / 61.000 | 1061.000 / 1061.000 |", report)
        self.assertIn("| dense | cycle 2 | 4 | 42.000 / 42.000 |", report)
        self.assertIn("| dense | cycle 3 | 4 | 43.000 / 43.000 |", report)
        self.assertIn("| dense | cycles 4+ | 16 | 45.500 / 47.000 |", report)
        phases = list(browser_phases(blocks))
        for arm, tag in enumerate(("a", "b"), 2):
            actual = [id(row) for phase in phases for row in phase[arm]]
            expected = [id(row) for block in blocks if block["tag"] == tag for row in block["rows"]]
            self.assertCountEqual(actual, expected)
        self.assertNotIn("startup and later cycles", summarize(samples(), [])[0])

    def test_second_cycle_spikes_still_reach_tail_gate(self):
        blocks = browser()
        for block in blocks:
            if block["tag"] == "b":
                dense = [r for r in block["rows"] if r["scene"] == "dense"]
                dense[1].update(dom=540, frame=560)
        report, failures = summarize(samples(), blocks)
        self.assertEqual(failures, ["Tail/dense"])
        self.assertIn("| dense | cycle 2 | 4 | 40.000 / 40.000 | 540.000 / 540.000 |", report)
        self.assertIn("| DOM/dense | 40.000 / 40.000 | 40.000 / 540.000 |", report)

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

    def test_ct153_viewport_report(self):
        blocks = browser(base="all")
        # A call can be faster than the clock resolution. Exclude the first
        # screenshot cycle but retain the cold sample and all warm samples.
        for block in blocks:
            if block["tag"] == "a":
                block["rows"][0]["viewportMs"] = 0
            block["rows"][5]["viewportMs"] = 10
        report, failures = summarize(samples(), blocks)
        self.assertEqual(failures, [])
        self.assertIn("| cold | 4/4 | 0.000 / 0.000 | 0/4 | 0.000 / 0.000 |", report)
        self.assertIn("| first | 16/16 | 0.500 / 0.500 | 0/16 | 0.000 / 0.000 |", report)
        self.assertIn("| dense | 24/24 | 0.500 / 0.500 | 0/24 | 0.000 / 0.000 |", report)
        self.assertIn("| gallery | 24/24 | 0.500 / 0.500 | 24/24 | 0.500 / 0.500 |", report)
        report, _ = summarize(samples(), browser(base="legacy"))
        self.assertIn("| uhd | N/A | N/A | 24/24 | 0.500 / 0.500 |", report)

    def test_ct153_instrumentation_ignores_resize(self):
        from perf import instrument_viewport
        with TemporaryDirectory() as folder:
            root = Path(folder)
            main = root/"main.js"
            (root/"view.js").write_text("host.clientWidth / viewport.width")
            for mode, arg, expected in (("all", ", viewport()", 1), ("images", ", viewport", 0),
                                       ("legacy", "", None)):
                main.write_text("""
                    %s
                    function publish(work, read) { if (work) read(); }
                    function render(work) {
                        const data = {stats:{},work}, sample=data.stats;
                        delete sample.sent;
                        publish(data.work%s);
                        viewport(); // A resize callback must not charge this sample.
                        return data.stats;
                    }
                """ % ("const viewport = ()=>{};" if mode == "legacy" else
                       "function viewport() { return {width: 1280}; }", arg))
                # Exercise the split presenter as well as old, inline releases.
                if mode == "images":
                    (root/"presentation.js").write_text(main.read_text())
                    main.write_text('import "./presentation.js"; function viewport() {}')
                instrument_viewport(root)
                check = """
                    const assert=require("node:assert/strict");
                    const result=render(false);
                    assert.equal(result.viewportMode, "%s");
                    assert.equal(result.viewportCalls, %s);
                    if (result.viewportMode === "images") {
                        assert.equal(result.viewportMs, 0);
                        assert.equal(render(true).viewportCalls, 1);
                    }
                """ % (mode, "null" if expected is None else expected)
                rendered = root/"presentation.js" if mode == "images" else main
                subprocess.run(["node", "-e", rendered.read_text()+check], check=True)

    def test_ct153_different_viewport_modes_are_not_aa(self):
        blocks = browser(base="all")
        self.assertEqual(summarize(samples(), blocks)[1], [])
        with self.assertRaisesRegex(ValueError, "identical viewport modes"):
            controls(samples(), blocks)

    def test_ct153_invalid_viewport_samples(self):
        for damage in (
                lambda b: b[0]["rows"][0].pop("viewportMode"),
                lambda b: b[-1]["rows"][-1].pop("viewportCalls"),
                lambda b: b[1]["rows"][5].pop("viewportMs"),
                lambda b: b[1]["rows"][5].update(viewportCalls=False),
                lambda b: b[1]["rows"][5].update(viewportCalls=0, viewportMs=0),
                lambda b: b[1]["rows"][6].update(viewportCalls=1),
                lambda b: b[1]["rows"][6].update(viewportMs=.1),
                lambda b: b[0]["rows"][0].update(viewportMode="all", viewportCalls=1, viewportMs=0),
                lambda b: b[0]["rows"][1].update(viewportMs=float("nan")),
                lambda b: b[0]["rows"][1].update(viewportMs=-1),
                lambda b: b[0]["rows"][1].update(viewportMs=41)):
            blocks = browser()
            damage(blocks)
            for check in (summarize, controls):
                with self.subTest(line=damage.__code__.co_firstlineno, check=check.__name__):
                    with self.assertRaises(ValueError):
                        check(samples(), blocks)

    def test_missing_measurements_fail_before_gating(self):
        for damage in (
                lambda w, b: w["cases"].pop("charts"),
                lambda w, b: [r["ms"].pop("copy") for pair in w["cases"]["mixed"]["rows"] for r in pair],
                lambda w, b: w["cases"]["mixed"]["rows"][-1][1]["ms"].pop("open"),
                lambda w, b: w["cases"]["charts"]["rows"][0][0]["ms"].update(total=0),
                lambda w, b: w["cases"]["charts"]["rows"][0][0].update(capacity=False),
                lambda w, b: w["cases"]["charts"]["rows"][-1][1]["ms"].update(media=float("nan")),
                lambda w, b: w["cases"]["mixed"]["stages"][-1]["calls"].update(text=0),
                lambda w, b: w["cases"]["charts"]["stages"][1]["ms"].update(chart_parse=-1),
                lambda w, b: w["builds"][0].update(size=0),
                lambda w, b: b[0]["rows"][1].update(roundtrip=-1),
                lambda w, b: b[1]["rows"][0].update(decode=float("inf")),
                lambda w, b: b[-1]["rows"][-1].pop("svg"),
                lambda w, b: b[2].update(version="other"),
                lambda w, b: b[3]["rows"].reverse(),
                lambda w, b: b[4]["rows"].pop()):
            data, blocks = samples(), browser()
            damage(data, blocks)
            with self.subTest(line=damage.__code__.co_firstlineno):
                for check in (summarize, controls):
                    with self.assertRaises(ValueError):
                        check(data, blocks)

    def test_browser_required_and_release_builds(self):
        data = samples()
        with TemporaryDirectory() as folder:
            out = Path(folder)
            with self.assertRaises(ValueError):
                write_report(out, data, [], require_browser=True)
            self.assertFalse((out/"summary.md").exists())
        with self.assertRaises(ValueError):
            controls(data, [])
        data["builds"][0]["hash"] = "base"
        self.assertEqual(summarize(data, browser())[1], [])

    def test_bad_samples(self):
        self.assertEqual(quantiles(range(1, 21)), (10.5, 19))
        for values in [[], [-1], [float("nan")], [float("inf")]]:
            with self.assertRaises(ValueError):
                quantiles(values)
        data = samples()
        data["cases"]["mixed"]["rows"].pop()
        with self.assertRaises(ValueError):
            summarize(data, [])


if __name__ == "__main__":
    unittest.main()
