"""Compare original SVG and bitmap presentation only in a temporary test build."""
import json
from pathlib import Path
import sys
sys.path.insert(0,"tests")
import phase41 as bench

def instrument(root):
    view=root/"view.js"
    code=view.read_text()
    start=code.index("const blob = await prepare(")
    end=code.index("pixels += cost;",start)
    view.write_text(code[:start]+"""const kept = await placeBitmap(images[end], type, plan, placements[end], urls, current);
                if (!kept || !current()) return;
                retainedImages=sum(retainedImages,kept);
                """+code[end:]+"\n"+Path(__file__).with_name("bitmap.js").read_text())
    bench.inject(root,"view.js",[
        ("const revoke = (urls) => urls.forEach(url => URL.revokeObjectURL(url));",
         "const revoke = urls => {releaseSurfaces(urls);urls.forEach(url=>URL.revokeObjectURL(url))};"),
        ("const previous = displays.get(host);",
         "sample.surfaces=host.querySelectorAll('canvas').length;sample.kept=retainedImages;const previous = displays.get(host);")])

def verify(index,row):
    if row["urls"] or row["surfaces"]!=[0,12,0,1][index-1]:
        raise RuntimeError("Unexpected resource count")

def run():
    target=Path("target/phase53")
    target.mkdir(parents=True,exist_ok=True)
    blocks=[]
    deck=bench.fixture()
    with bench.sync_playwright() as pw:
        for i,tag in enumerate("abba"):
            trial=tag=="b"
            block=bench.run(pw,Path("dist"),deck,20,10,target/f"{i}-{tag}.png",
                            instrument if trial else None,verify if trial else None)
            block.update(tag=tag,inputHash=bench.sha(deck))
            blocks.append(block)
            (target/"samples.json").write_text(json.dumps(blocks))
            if not block["rssPeak"]:
                raise RuntimeError("Missing RSS")
            print(tag,"RSS MiB",round(block["rssPeak"]/2**20,1))
    bench.summary(blocks)
    changed={name for b in blocks for name,h in b["hashes"].items()
             if blocks[0]["hashes"][name]!=h}
    if changed:
        raise RuntimeError(f"Not pixel equivalent: {sorted(changed)}")

if __name__=="__main__":
    run()
