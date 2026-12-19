"""T15 dense-page diagnostic on temporary copies. No release gates.

A times the batch boundaries. B additionally times every SVG width query.
The first query may include a synchronous browser layout flush. Placement
includes JS and DOM writes, plus the instrumentation overhead in B.
"""
import argparse
import json
import math
from pathlib import Path
from statistics import median

import phase41 as bench
from perf import instrument_svg

COLD = 5


def instrument(root, detailed):
    instrument_svg(root)
    bench.inject(root, "view.js", [
        ("const layoutStart=", """sample.widthCalls=sample.sliceCalls=0;
            sample.firstRead=sample.otherReads=0;
            const layoutStart="""),
        ("const layoutEnd=performance.now();", """const layoutEnd=performance.now();
            sample.setup=sample.batchStart-layoutStart;
            sample.batch=sample.batchEnd-sample.batchStart;
            sample.release=layoutEnd-sample.batchEnd;
            sample.placement=sample.batch-sample.firstRead-sample.otherReads;
            delete sample.batchStart; delete sample.batchEnd;""")])
    edits = [
        ("document.body.append(box);", """document.body.append(box);
            sample.probes=runs.length;sample.batchStart=performance.now();"""),
        ("box.remove();", "sample.batchEnd=performance.now();box.remove();")]
    if detailed:
        for field, call in [("widthCalls", "probe.getComputedTextLength()"),
                            ("sliceCalls", "probe.getSubStringLength(start, length)")]:
            edits.append((f"return {call};", f"""
                const readStart=performance.now();
                const width={call};
                const dt=performance.now()-readStart;
                if(sample.widthCalls+sample.sliceCalls===0) sample.firstRead=dt;
                else sample.otherReads+=dt;
                sample.{field}++;
                return width;"""))
    bench.inject(root, "measurement.js", edits)


def validate(rows, cycles, detailed):
    if [r["scene"] for r in rows] != ["first"]*COLD + ["gallery", "dense", "uhd", "text"]*cycles:
        raise ValueError("Missing or out-of-order T15 sample")
    for row in rows:
        for key in ("probes", "widthCalls", "sliceCalls"):
            if type(row.get(key)) is not int or row[key] < 0:
                raise ValueError(f"Invalid {key}")
        if row["scene"] == "dense" and (row["probes"] != 152 or
                                      bool(row["widthCalls"] + row["sliceCalls"]) != detailed):
            raise ValueError("Unexpected dense fixture or missing width probes")
        row["layout"] = row["svgStages"]["layout"]
        for key in ("setup", "batch", "release", "firstRead", "otherReads", "placement", "layout"):
            v = row.get(key)
            if type(v) not in (int, float) or not math.isfinite(v) or v < 0:
                raise ValueError(f"Invalid {key}")
        # Parent runner rounds top-level durations independently to 0.0001 ms.
        if (abs(row["setup"] + row["batch"] + row["release"] - row["layout"]) > .0002 or
                abs(row["firstRead"] + row["otherReads"] + row["placement"] - row["batch"]) > .0003):
            raise ValueError("Inconsistent layout intervals")


def summary(blocks):
    print("Dense medians (ms); placement includes timer overhead. A has no per-query clocks.")
    print("arm cycles n setup batch release layout firstRead otherReads placement widthCalls sliceCalls")
    for arm in "ab":
        runs = [[r for r in b["rows"] if r["scene"] == "dense"] for b in blocks if b["arm"] == arm]
        for label, group in [("1", slice(0, 1)), ("2", slice(1, 2)), ("3", slice(2, 3)), ("4+", slice(3, None))]:
            rows = [r for run in runs for r in run[group]]
            def mid(key):
                return round(median(r[key] for r in rows), 3)
            print(arm, label, len(rows), *map(mid, ("setup", "batch", "release", "layout")),
                  *(map(mid, ("firstRead", "otherReads", "placement", "widthCalls", "sliceCalls"))
                    if arm == "b" else ["-"]*5))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cycles", type=int, default=7)
    parser.add_argument("--order", choices=["ab", "abba", "abbabaab"], default="abba")
    args = parser.parse_args()
    if args.cycles < 4:
        parser.error("At least four cycles required")
    deck = bench.fixture()
    blocks = []
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with bench.sync_playwright() as pw:
        for arm in args.order:
            block = bench.run(pw, args.dist, deck, args.cycles, COLD, None,
                              lambda root: instrument(root, arm == "b"))
            validate(block["rows"], args.cycles, arm == "b")
            if blocks and block["hashes"] != blocks[0]["hashes"]:
                raise ValueError("Timing changed screenshots")
            blocks.append(dict(arm=arm, **block))
    args.output.write_text(json.dumps(dict(inputHash=bench.sha(deck), blocks=blocks), allow_nan=False))
    summary(blocks)


if __name__ == "__main__":
    main()
