"""Alternate two dist builds. Inject timers only in temporary server copies."""
import argparse
import json
from pathlib import Path
import phase41 as bench

def instrument(root):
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

def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before",type=Path)
    parser.add_argument("after",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--cycles",type=int,default=20)
    parser.add_argument("--cold",type=int,default=10)
    parser.add_argument("--order",default="abbabaab",choices=["a","ab","abba","abbabaab"])
    args=parser.parse_args()
    deck=bench.fixture()
    blocks=[]
    hashes={}
    with bench.sync_playwright() as pw:
        for tag in args.order:
            folder=args.before if tag=="a" else args.after
            b=bench.run(pw,folder,deck,args.cycles,args.cold,None,instrument)
            if hashes.setdefault(tag,b["hashes"])!=b["hashes"]:
                raise RuntimeError("Inconsistent screenshot within one build")
            b.update(tag=tag,dist={f.name:bench.sha(f.read_bytes()) for f in folder.iterdir() if f.is_file()})
            blocks.append(b)
            args.output.write_text(json.dumps(dict(inputHash=bench.sha(deck),inputBytes=len(deck),blocks=blocks),separators=(",",":")))
    bench.summary(blocks)

if __name__=="__main__":
    run()
