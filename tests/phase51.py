"""Alternate two dist builds. Inject timers only in temporary server copies."""
import argparse
import json
import math
from pathlib import Path
from statistics import median
import phase41 as bench


def instrument(root):
    # Also used by the release benchmark. Preserve the original timers there.
    bench.inject(root,"images.js",[
        ("const bitmap = await", "sample.resizes++;const t=performance.now();const bitmap = await"),
        ("const canvas = ", "sample.bitmap+=performance.now()-t;const canvas = "),
        ("const blob = ", "const enc=performance.now();const blob = "),
        ("if (!blob)", "sample.png+=performance.now()-enc;if (!blob)")])
    bench.inject(root,"view.js",[
        ("const urls = [];", "Object.assign(sample,{bitmap:0,png:0,svgDecode:0,resizes:0});const urls = [];"),
        ("const results = await Promise.allSettled(pending);",
         "const tick=performance.now();const results=await Promise.allSettled(pending);sample.svgDecode+=performance.now()-tick;"),
        ("const previous = displays.get(host);", "sample.kept=retainedImages;const previous = displays.get(host);")])


def detailed(root):
    """Only for this standalone diagnostic. No extra clocks in perf.py."""
    instrument(root)
    # The adjacent bitmap/canvas/PNG intervals share both boundaries. Canvas
    # includes surface setup and drawImage, PNG includes reading back pixels.
    bench.inject(root, "images.js", [
        ("sample.bitmap+=performance.now()-t;",
         "const paintStart=performance.now();sample.bitmap+=paintStart-t;"),
        ("const enc=performance.now();",
         "const enc=performance.now();sample.canvas+=enc-paintStart;")])
    # The fixture places each resource once. Count nodes, not batches. Time
    # only the remaining wait for each batch, not individual parallel decodes.
    bench.inject(root, "view.js", [
        ("svgDecode:0,resizes:0", "svgDecode:0,resizes:0,canvas:0,placements:0"),
        ("const tick=performance.now();",
         "sample.placements+=pending.length;const tick=performance.now();")])


STAGES = ("bitmap", "canvas", "png", "svgDecode")


def validate(rows, cold, cycles):
    expected = ["first"] * cold + ["gallery", "dense", "uhd", "text"] * cycles
    if [r.get("scene") for r in rows] != expected:
        raise ValueError("Missing or out-of-order T15 samples")
    for i, row in enumerate(rows):
        count = {"gallery": 12, "uhd": 1}.get(row["scene"], 0)
        for key in (*STAGES, "decode"):
            value = row.get(key)
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError(f"Invalid {key} in sample {i}")
        for key in ("resizes", "placements"):
            if type(row.get(key)) is not int or not 0 <= row[key] <= count:
                raise ValueError(f"Invalid {key} in sample {i}")
        if row["placements"] != count or (not count and row["svgDecode"]):
            raise ValueError(f"Unexpected SVG decode in sample {i}")
        if not row["resizes"] and (row["bitmap"] or row["canvas"] or row["png"]):
            raise ValueError(f"Unexpected resize in sample {i}")
        # phase41 rounds each interval independently to four decimal places.
        if sum(row[k] for k in STAGES) > row["decode"] + 0.0003:
            raise ValueError(f"Overlapping image intervals in sample {i}")


def summary(blocks):
    print("Image stages in ms, median/p95 per request. bitmap includes resize, "
          "canvas includes setup, svgDecode is the batch wait. Counts are totals.")
    for tag in sorted({b["tag"] for b in blocks}):
        for scene in ["first", *bench.scenes]:
            rows = [r for b in blocks if b["tag"] == tag for r in b["rows"] if r["scene"] == scene]
            def stats(key):
                values = sorted(r[key] for r in rows)
                return f"{key}={median(values):.3f}/{values[math.ceil(.95*len(rows))-1]:.3f}"
            print(tag, scene, len(rows), *(stats(k) for k in STAGES),
                  "resizes", sum(r["resizes"] for r in rows),
                  "placements", sum(r["placements"] for r in rows))


def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before",type=Path)
    parser.add_argument("after",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--cycles",type=int,default=20)
    parser.add_argument("--cold",type=int,default=10)
    parser.add_argument("--order",default="abbabaab",choices=["a","ab","abba","abbabaab"])
    args=parser.parse_args()
    if min(args.cycles, args.cold) < 1:
        parser.error("cycles and cold must both be positive")
    deck=bench.fixture()
    blocks=[]
    hashes={}
    with bench.sync_playwright() as pw:
        for tag in args.order:
            folder=args.before if tag=="a" else args.after
            b=bench.run(pw,folder,deck,args.cycles,args.cold,None,detailed)
            validate(b["rows"], args.cold, args.cycles)
            if hashes.setdefault(tag,b["hashes"])!=b["hashes"]:
                raise RuntimeError("Inconsistent screenshot within one build")
            b.update(tag=tag,dist={f.name:bench.sha(f.read_bytes()) for f in folder.iterdir() if f.is_file()})
            blocks.append(b)
            args.output.write_text(json.dumps(dict(inputHash=bench.sha(deck),inputBytes=len(deck),blocks=blocks),separators=(",",":")))
    bench.summary(blocks)
    summary(blocks)

if __name__=="__main__":
    run()
