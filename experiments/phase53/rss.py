"""Linux only. VmHWM is read in fresh exec'd children, never in fixture generator."""
from pathlib import Path
import statistics
import subprocess
import sys
from io import BytesIO
import zipfile

def high_water():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1])/1024
    raise RuntimeError("VmHWM unavailable")

def measure(name,mode):
    from PIL import Image
    Image.init()
    files=([f"ppt/media/image{i}.jpg" for i in range(1,13)] if name=="gallery"
           else ["ppt/media/image13.jpg"])
    size=(256,144) if name=="gallery" else (1024,576)
    with zipfile.ZipFile(BytesIO(sys.stdin.buffer.read())) as z:
        blobs=[z.read(file) for file in files]
    outputs=[]
    for data in blobs:
        with Image.open(BytesIO(data)) as img:
            if mode=="half":
                img.draft("RGB",size)
            outputs.append(img.resize(size,Image.Resampling.LANCZOS).tobytes())
    print(high_water())

if __name__=="__main__":
    if len(sys.argv)>1:
        measure(*sys.argv[1:])
    else:
        sys.path.insert(0,"tests")
        from phase41 import fixture
        deck=fixture()
        for name in ("gallery","uhd"):
            series={"full":[],"half":[]}
            for ch in "abbabaab":
                mode="full" if ch=="a" else "half"
                value=subprocess.check_output([sys.executable,__file__,name,mode],input=deck)
                series[mode].append(float(value))
            for mode,values in series.items():
                print(name,mode,"peak RSS MiB n=4 median/min/max",
                      *(round(x,2) for x in (statistics.median(values),min(values),max(values))))
