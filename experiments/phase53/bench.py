"""Run from repository root. Only generated baseline JPEG fixtures."""
from io import BytesIO
from pathlib import Path
import subprocess, sys, time, zipfile
import numpy as np
from PIL import Image, ImageDraw, features, __version__
sys.path.insert(0,"tests")
from phase41 import fixture

root=Path("target/phase53")
root.mkdir(parents=True,exist_ok=True)
with zipfile.ZipFile(BytesIO(fixture())) as deck:
    images=[deck.read(f"ppt/media/image{i}.jpg") for i in range(1,14)]
# High-frequency control: single-pixel horizontal/vertical lines and small text.
lines=Image.new("RGB",(640,360),"white")
draw=ImageDraw.Draw(lines)
for i in range(0,320,5):
    draw.line((i,0,i,359),fill="black")
    draw.line((320,i,639,i),fill="red")
draw.text((325,330),"Miruplex 1234567890",fill="black")
buf=BytesIO()
lines.save(buf,"JPEG",quality=85)
pairs=np.tile([0,255,0,255,255,0,255,0],(360,80)).astype(np.uint8)
stripe=BytesIO()
Image.fromarray(pairs).convert("RGB").save(stripe,"JPEG",quality=95)
cases={"stripes":([stripe.getvalue()],(256,144)),"gallery":(images[:12],(256,144)),"uhd":(images[12:],(1024,576)),
       "lines":([buf.getvalue()],(256,144))}

def render(data,target,mode):
    with Image.open(BytesIO(data)) as img:
        if mode!="full":
            img.draft(mode,target)
        if img.width<target[0] or img.height<target[1]:
            raise ValueError("undersized draft")
        size=img.size
        result=img.resize(target,Image.Resampling.LANCZOS)
        return size,result.tobytes()

def batch(files,target,mode):
    return [render(b,target,mode) for b in files]

def score(a,b):
    diff=np.abs(a.astype("float32")-b)
    return "PSNR %.2f dB abs-p99 %.0f max %d" % (
        10*np.log10(255**2/max(1e-12,np.mean(diff**2))),np.quantile(diff,.99),diff.max())

def pixels(rows):
    return np.frombuffer(b"".join(b for _,b in rows),np.uint8).reshape(-1,3)

print("Pillow",__version__,"turbo",features.version_feature("libjpeg_turbo"),
      "Node",subprocess.check_output(["node","-v"],text=True).strip(),flush=True)
refs={}
for name,(files,target) in cases.items():
    modes=["full","RGB","YCbCr"]
    samples={m:[] for m in modes}
    outputs={m:batch(files,target,m) for m in modes}
    if name in ("gallery","uhd"):
        for i in range(20):
            for m in modes[::1 if i%2==0 else -1]:
                start=time.perf_counter()
                batch(files,target,m)
                samples[m].append(1000*(time.perf_counter()-start))
        for m,t in samples.items():
            t.sort()
            print(name,m,outputs[m][0][0],len(t),round(t[9],3),round(t[18],3))
    if name in ("stripes","lines"):
        reduced=pixels(outputs["RGB"]).reshape(144,256,3).astype(np.int16)
        edge=max(np.abs(np.diff(reduced,axis=k)).max() for k in (0,1))
        print(name,"max adjacent delta",edge,"reject if >32",bool(edge>32))
    refs[name]=pixels(outputs["full"])
    print(name,"RGB",score(refs[name],pixels(outputs["RGB"])),flush=True)
    (root/(name+".ycc")).write_bytes(pixels(outputs["YCbCr"]).tobytes())
subprocess.run(["node","experiments/phase53/measure.mjs"],check=True)
for name,ref in refs.items():
    out=np.fromfile(root/(name+".rgba"),np.uint8).reshape(-1,4)
    assert np.all(out[:,3]==255)
    print(name,"YCbCr+SIMD",score(ref,out[:,:3]))
