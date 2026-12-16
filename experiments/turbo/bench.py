"""Local native integration. Requires Node canvas and sharp. Run at repo root."""
import json, math, statistics, subprocess, sys
from pathlib import Path
import numpy as np
sys.path.insert(0,"tests")
from phase41 import fixture
target=Path("target/turbo")
(target/"fixture.pptx").write_bytes(fixture())
samples=[]
for i,mode in enumerate(["canvas","full","half","half","full","canvas","full","half","canvas","canvas","half","full"]):
    data=subprocess.check_output(["node","experiments/turbo/run.mjs",mode,str(i)])
    samples.append(json.loads(data))
    (target/"samples.json").write_text(json.dumps(samples,separators=(",",":")))
print("fixture",samples[0]["fixtureHash"],"WASM",samples[0]["wasm"])
for mode in ("canvas","full","half"):
    blocks=[s for s in samples if s["mode"]==mode]
    print(mode,"peak RSS MiB",*[round(b["rssKiB"]/1024,2) for b in blocks])
    for index in [1,3]:
        rows=[r for s in blocks for r in s["records"] if r["index"]==index]
        assert len({r["hash"] for r in rows})==1
        def stat(k):
            a=sorted(r[k] for r in rows)
            return "/".join(f"{a[math.ceil(len(a)*p)-1]:.2f}" for p in (.5,.95))
        print(index,len(rows),*(k+"="+stat(k) for k in ("parse","decodeTime","ready","frame")),
              "kept",rows[0]["retained"],"planned",rows[0]["peak"])
        def pixels(tag):
            return np.fromfile(target/f"{tag}-{index}.rgba",np.uint8).reshape(-1,4)[:,:3].astype("float32")
        if mode!="full":
            diff=np.abs(pixels(mode)-pixels("full"))
            print("  vs turbo full: whole-slide RGB PSNR dB %.2f max %d"%
                  (10*math.log10(255**2/max(1e-12,np.mean(diff**2))),diff.max()))
