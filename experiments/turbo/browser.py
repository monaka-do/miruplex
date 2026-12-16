"""Real Miruplex UI timing, native browser path vs two libjpeg-turbo builds."""
import json
from pathlib import Path
import shutil
import sys
sys.path.insert(0,"tests")
import phase41 as bench
import importlib.util
import math
import numpy as np
from PIL import Image
spec=importlib.util.spec_from_file_location("bitmap_trial","experiments/phase53/browser.py")
bitmap=importlib.util.module_from_spec(spec)
spec.loader.exec_module(bitmap)
from phase51 import instrument

target=Path("target/turbo")

def setup(root,mode):
    decoder,destination=mode.split("-")
    instrument(root)
    if destination=="bitmap":
        bitmap.instrument(root)
        # Generated experiment only. Reuse the same decoder hook and scratch budget.
        with (root/"images.js").open("a") as f:
            f.write("""
export async function trialBitmap(data,type,plan) {
    const t=performance.now();
    sample.resizes++;
    let bitmap;
    if (turbo && type==="image/jpeg") {
        sample.turbo=(sample.turbo||0)+1;
        const pixels=turbo(data,plan.w,plan.h);
        bitmap=await createImageBitmap(new ImageData(pixels,plan.w,plan.h));
    } else {
        bitmap=await createImageBitmap(new Blob([data],{type}),{
            resizeWidth:plan.w,resizeHeight:plan.h,resizeQuality:"high"});
    }
    sample.bitmap+=performance.now()-t;
    return bitmap;
}
""")
        view=root/"view.js"
        code=view.read_text()
        a=code.index("const bitmap=await createImageBitmap(")
        b=code.index("    try {",a)
        view.write_text('import {trialBitmap} from "./images.js";\n'+code[:a]+
                        "const bitmap=await trialBitmap(data,type,plan);\n"+code[b:])
    mode=decoder
    if mode=="canvas":
        return
    for fname in ("codec.mjs","codec.wasm"):
        shutil.copy2(target/fname,root/fname)
    shutil.copy2("experiments/turbo/bind.mjs",root/"bind.mjs")
    denom={"full":1,"half":2}[mode]
    bench.inject(root,"main.js",[("export const viewer = mount(document);",
        f'import {{enable}} from "./bind.mjs"; await enable({denom}); export const viewer = mount(document);')])
    bench.inject(root,"images.js",[("const rgba = turbo(data, plan.w, plan.h);",
        "sample.turbo=(sample.turbo||0)+1;const rgba = turbo(data, plan.w, plan.h);")])

def run():
    deck=bench.fixture()
    blocks=[]
    order=["canvas-png","full-bitmap","half-png","canvas-bitmap","full-png","half-bitmap"]
    with bench.sync_playwright() as pw:
        for i,mode in enumerate(order+order[::-1]):
            direct=mode.endswith("-bitmap")
            def capture(name,pic):
                (target/f"{i}-{name}.png").write_bytes(pic)
            block=bench.run(pw,Path("dist"),deck,20,10,target/f"{i}-{mode}.png",
                            lambda root:setup(root,mode),bitmap.verify if direct else None,capture)
            block.update(tag=mode,inputHash=bench.sha(deck))
            blocks.append(block)
            (target/"browser.json").write_text(json.dumps(blocks,separators=(",",":")))
            if not block["rssPeak"]:
                raise ValueError("RSS missing")
            for row in block["rows"]:
                count={"gallery":12,"uhd":1}.get(row["scene"],0)
                if row.get("turbo",0)!=(0 if mode.startswith("canvas-") else count) or row["resizes"]!=count:
                    raise ValueError("Unexpected JPEG backend or count")
                if direct and row["png"]!=0:
                    raise ValueError("PNG encode on bitmap path")
            print(mode,"RSS MiB",round(block["rssPeak"]/2**20,2),flush=True)
    issues=[]
    for i,b in enumerate(blocks):
        if b["hashes"]!=next(x["hashes"] for x in blocks if x["tag"]==b["tag"]):
            issues.append((i,"unstable pixels"))
        for name in ("text","dense"):
            if blocks[0]["hashes"][name]!=b["hashes"][name]:
                issues.append((i,"text changed"))
        if not b["tag"].endswith("-bitmap"):
            continue
        ref=order.index(b["tag"].replace("-bitmap","-png"))
        for name in ("gallery","uhd"):
            def rgb(index):
                with Image.open(target/f"{index}-{name}.png") as im:
                    return np.asarray(im.convert("RGB"),dtype=np.int16)
            diff=np.abs(rgb(i)-rgb(ref))
            print(i,name,"vs same decoder PNG: max",diff.max(),"MAE",round(diff.mean(),3))
            if diff.any():
                issues.append((i,name,"pixel mismatch"))
    for mode in order:
        for scene in ("gallery","uhd"):
            rows=[r for b in blocks if b["tag"]==mode for r in b["rows"] if r["scene"]==scene]
            def q(k,p):
                return sorted(r[k] for r in rows)[math.ceil(p*len(rows))-1]
            print(mode,scene,len(rows),*(f"{k}={q(k,.5):.2f}/{q(k,.95):.2f}"
                  for k in ("frame","dom","bitmap","png","svgDecode","kept")))
    if issues:
        raise RuntimeError(f"Presentation comparison failed: {issues}")

if __name__=="__main__":
    run()
