"""Isolate the base64 decoder. A and B use the same build and WASM."""
import base64
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from PIL import Image
import phase41 as bench
from phase51 import instrument


def urls(deck):
    result=[]
    with ZipFile(BytesIO(deck)) as z:
        for name in z.namelist():
            if not name.startswith("ppt/media/"):
                continue
            with Image.open(BytesIO(z.read(name))) as img:
                if img.size!=(640,360):
                    continue
                buf=BytesIO()
                img.resize((256,144),Image.Resampling.LANCZOS).save(buf,"PNG")
                result.append("data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode())
    return result


def run():
    deck=bench.fixture()
    if sys.argv[1:]==["--urls"]:
        print(json.dumps(urls(deck)))
        return
    folder=Path("dist")
    target=Path("target/phase52")
    target.mkdir(exist_ok=True,parents=True)
    blocks=[]
    with bench.sync_playwright() as pw:
        for i,tag in enumerate("abba"):
            def setup(root):
                instrument(root)
                replacement="const typed = {};" if tag=="a" else (
                    'const typed = Uint8Array; if (!typed.fromBase64) throw Error("native decoder unavailable");')
                bench.inject(root,"images.js",[("const typed = Uint8Array;",replacement)])
            b=bench.run(pw,folder,deck,20,10,target/f"{i}-{tag}.png",setup)
            b.update(tag=tag,inputHash=bench.sha(deck))
            blocks.append(b)
            (target/"samples.json").write_text(json.dumps(blocks))
            if b["hashes"]!=blocks[0]["hashes"]:
                raise RuntimeError("Slide pixels changed")
            if not b["rssPeak"]:
                raise RuntimeError("RSS unavailable")
            gallery=[r for r in b["rows"] if r["scene"]=="gallery"]
            if any(r["resizes"]!=12 for r in gallery):
                raise RuntimeError("Unexpected resize count")
            first=next(r for r in blocks[0]["rows"] if r["scene"]=="gallery")
            if any(r["kept"]!=first["kept"] for r in gallery):
                raise RuntimeError("Image retention changed")
            print(tag,"RSS MiB",round(b["rssPeak"]/2**20,1),"gallery PNG p50 ms",
                  sorted(r["png"] for r in gallery)[9],"kept bytes",gallery[0]["kept"])
    bench.summary(blocks)


if __name__=="__main__":
    run()
