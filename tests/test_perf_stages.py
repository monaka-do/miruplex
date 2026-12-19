"""Deterministic tests for temporary SVG clocks and phase reporting."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from perf import instrument_svg
from perf_controls import controls
from perf_metrics import summarize
from test_perf import browser, samples


class SvgStageTests(unittest.TestCase):
    def test_injected_clocks_partition_original_interval(self):
        # Simulate phase41's temporary copy with a deterministic Window clock.
        source = """
        let now=0;
        const performance={now:()=>now};
        const sample={};
        class DOMParser {constructor(){now+=1}}
        function validateSvg(){now+=2}
        const document={importNode(){now+=3},adoptNode(){now+=3}};
        async function prepareFonts(){await Promise.resolve();now+=4}
        function layoutText(){now+=5}
        async function render(){
            let start=performance.now();const doc = new DOMParser();
            validateSvg(doc);
            const candidate = document.METHOD(doc.documentElement);
            await prepareFonts(candidate);
            layoutText(candidate, null);
            sample.svg=performance.now()-start;start=performance.now();
            now+=21;
        }
        render().then(()=>{
            const assert=require("node:assert/strict");
            assert.equal(sample.svg,15);
            assert.deepEqual(sample.svgStages,{parse:1,validate:2,transfer:3,fonts:4,layout:5});
        });
        """
        with TemporaryDirectory() as folder:
            root = Path(folder)
            view = root/"view.js"
            for method in ("importNode", "adoptNode"):
                view.write_text(source.replace("METHOD", method))
                instrument_svg(root)
                subprocess.run(["node", str(view)], check=True)
            view.write_text(source.replace("validateSvg(doc);", ""))
            with self.assertRaises(ValueError):
                instrument_svg(root)

    def test_incomplete_or_invalid_stages_rejected_on_both_arms(self):
        for i in (0, -1):
            for damage in (
                    lambda r: r.pop("svgStages"),
                    lambda r: r["svgStages"].pop("fonts"),
                    lambda r: r["svgStages"].update(unknown=0),
                    lambda r: r["svgStages"].update(parse=True, validate=0),
                    lambda r: r["svgStages"].update(transfer=-.1, fonts=.4),
                    lambda r: r["svgStages"].update(layout=float("inf")),
                    lambda r: r["svgStages"].update(parse=float("nan")),
                    lambda r: r["svgStages"].update(layout=.701)):
                blocks = browser()
                damage(blocks[i]["rows"][i])
                for check in (summarize, controls):
                    with self.subTest(arm=i, check=check.__name__, line=damage.__code__.co_firstlineno):
                        with self.assertRaises(ValueError):
                            check(samples(), blocks)

    def test_report_keeps_stage_quantiles_separate(self):
        blocks = browser()
        # phase41 serializes svg to four decimal places; keep precise nested stages.
        blocks[0]["rows"][0]["svgStages"]["transfer"] += .00005
        for block in blocks:
            if block["tag"] == "b":
                dense = [r for r in block["rows"] if r["scene"] == "dense"]
                dense[1]["svgStages"].update(parse=.1, layout=1.1)
                dense[-1]["svgStages"].update(parse=0, layout=1.2)
        report, failures = summarize(samples(), blocks)
        self.assertEqual(failures, [])
        self.assertIn("| dense | cycle 2 | Base | 4 | 0.500 / 0.500 |", report)
        self.assertIn("| dense | cycle 2 | Current | 4 | 0.100 / 0.100 |", report)
        self.assertIn("| dense | cycles 4+ | Current | 16 | 0.500 / 0.500 | "
                      "0.500 / 0.500 | 0.200 / 0.200 | 0.100 / 0.100 | 0.700 / 1.200 |", report)
        self.assertNotIn("SVG stages", summarize(samples(), [])[0])


if __name__ == "__main__":
    unittest.main()
