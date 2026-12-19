"""Paired Chromium runs against two already built dist directories."""
import argparse
import hashlib
import json
import math
import os
import shutil
import platform
from importlib.metadata import version as package_version
import threading
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor

sha = lambda data: hashlib.sha256(data).hexdigest()
scenes = ["text", "gallery", "dense", "uhd"]


def fixture():
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(40/3), Inches(7.5)

    def label(x, y, text, size, color="11264C"):
        frame = shapes.add_textbox(Inches(x), Inches(y), Inches(11 if size>18 else 2), Inches(.4)).text_frame
        run = frame.paragraphs[0].add_run()
        run.text = text
        run.font.size = Pt(size)
        run.font.bold = True
        run.font.color.rgb = RGBColor.from_string(color)

    def picture(w, h, seed, x, y, width):
        # Synthetic RGB test pattern. A distinct JPEG for every image resource.
        rng = np.random.default_rng(seed)
        j, i = np.ogrid[:h, :w]
        color = np.array([[29,65,194],[2,134,147],[99,74,185],[10,91,157]])[seed%4]
        field = np.broadcast_to(color,(h,w,3)).copy().astype(np.int16)
        for k in range(1,5):
            border = h*(.13*k+.18+.13*np.sin(i/w*6+seed+k*.82))
            field += (j>border)[:,:,None]*np.array([18,23,10],dtype=np.int16)
        field += rng.integers(-12,13,(h,w,1),dtype=np.int16)
        buf=BytesIO()
        Image.fromarray(field.clip(0,255).astype('uint8')).save(buf,format="JPEG",quality=85)
        shapes.add_picture(buf, Inches(x), Inches(y), width=Inches(width))

    for idx, title in enumerate(["文字スライド", "12枚の異なる画像", "テキスト 150 件", "4K 画像"]):
        shapes = deck.slides.add_slide(deck.slide_layouts[6]).shapes
        label(.55,.23,f"0{idx+1}    /    MIRUPLEX    +    BENCHMARK",14,"265DE8")
        label(.52,.71,title,29)
        if idx==0:
            for k in range(8):
                label(.6,1.65+.62*k,f"0{k+1}    プレビューの描画時間とメモリ使用量を測定します。",20)
        if idx==1:
            for k in range(12):
                picture(640,360,k,.65+k%4*3.06,1.65+k//4*1.84,2.87)
        if idx==2:
            for k in range(150):
                label(.53+k%10*1.22,1.61+k//10*.36,f"計測 {k+1:03}",12)
        if idx==3:
            picture(3840,2160,17,1.84,1.53,9.6)
    buf=BytesIO()
    deck.save(buf)
    out=BytesIO()
    with ZipFile(buf) as src, ZipFile(out,"w",ZIP_DEFLATED) as dst:
        for name in sorted(src.namelist()):
            with dst.open(name,"w") as f:
                f.write(src.read(name))
    return out.getvalue()


def slide_module(root):
    # Old distributions publish from main. Ignore stale dist files left by tsc.
    return "presentation.js" if '"./presentation.js"' in (root/"main.js").read_text() else "main.js"


def inject(root, name, edits):
    path=root/name
    s=path.read_text()
    for anchor, code in edits:
        if s.count(anchor)!=1:
            raise ValueError((name,anchor))
        s=s.replace(anchor,code)
    path.write_text(s)


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextmanager
def server(path, instrument=None):
    with TemporaryDirectory() as tmp:
        root=Path(tmp)/"web"
        shutil.copytree(path,root)
        opening="data.prior ? api.resume_deck(data.prior) : api.open_deck()" if "resume_deck" in (root/"probe.worker.js").read_text() else "api.open_deck()"
        inject(root,"probe.worker.js",[
            ("let count = 0;", "let count = 0, open=0, copy=0; const now=()=>performance.now();"),
            ("const ptr =", "const begin=now(); const ptr ="),
            (f"const deck = read({opening});", f"copy=now()-begin; const d0=now(); const deck=read({opening});open=now()-d0;"),
            ("const slide = read(api.inspect_slide(data.index));",
             "const a=now(); const len=api.inspect_slide(data.index); const b=now(); const slide=read(len); const c=now();"),
            ("send({ slide, images,", """const stats={copy, open, wasm:b-a, json:c-b, media:now()-c, replyBytes:len,
                imageBytes:total, capacity:api.memory.buffer.byteLength,sent:performance.timeOrigin+now()};
                copy=open=0;send({ stats, slide, images,""")])
        inject(root,slide_module(root),[
            ("const d = data.slide;", """const d=data.slide; window.sample=data.stats;
              sample.transit=performance.timeOrigin+performance.now()-sample.sent;delete sample.sent;""")])
        inject(root,"view.js",[
            ("const doc = new DOMParser()", "let start=performance.now();const doc = new DOMParser()"),
            ("const urls = [];", "sample.svg=performance.now()-start;start=performance.now();const urls = [];"),
            ("host.replaceChildren(candidate);","sample.decode=performance.now()-start;host.replaceChildren(candidate);")])
        if instrument:
            instrument(root)
        with ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,directory=root)) as http:
            t=threading.Thread(target=http.serve_forever,daemon=True)
            t.start()
            try:
                yield f"http://127.0.0.1:{http.server_port}/"
            finally:
                http.shutdown()
                t.join()


INIT = """
const live=new Set(),make=URL.createObjectURL.bind(URL),drop=URL.revokeObjectURL.bind(URL);
URL.createObjectURL=b=>{let u=make(b);live.add(u);return u};
URL.revokeObjectURL=u=>{live.delete(u);drop(u)};
let begin;
window.measure=(n)=>new Promise((resolve,reject)=>{
    const host=document.querySelector('#slide');
    const timeout=setTimeout(()=>reject(Error('timeout '+n)),15000);
    const observer=new MutationObserver(()=>{
        const status=document.querySelector('#status');
        if (status.classList.contains('error')) return reject(Error(status.textContent));
        if (host.dataset.page!==String(n)) return;
        observer.disconnect();
        const dom=performance.now()-begin;
        requestAnimationFrame(()=>requestAnimationFrame(()=>{
            clearTimeout(timeout);
            resolve({...window.sample,dom,frame:performance.now()-begin,urls:live.size,
                nodes:host.querySelectorAll('*').length});
        }));
    });
    observer.observe(document.body,{childList:true,subtree:true});
    begin=performance.now();
    if(n===0) throw Error('invalid');
    if(window.fresh) {
        window.fresh=false;
        document.querySelector('#file').dispatchEvent(new Event('change'));
    } else document.querySelector('#next').click();
})
"""


def run(pw, folder, deck, cycles, cold, shots, instrument=None):
    with server(folder,instrument) as url:
        browser=pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        page=browser.new_page(viewport={"width":1280,"height":880},device_scale_factor=1)
        page.add_init_script(INIT)
        page.goto(url)
        expect(page.locator("output")).to_contain_text("42")
        cdp=page.context.new_cdp_session(page)
        system=browser.new_browser_cdp_session()
        # Linux-only RSS samples for the Chromium process tree. This includes
        # shared pages and browser overhead, not just engine-owned allocations.
        pids={p['id'] for p in system.send("SystemInfo.getProcessInfo")['processInfo']}
        rss=[]
        stop=threading.Event()
        def observe():
            while not stop.wait(.025):
                total=0
                for pid in pids:
                    try:
                        total+=int(Path(f"/proc/{pid}/statm").read_text().split()[1])*os.sysconf("SC_PAGE_SIZE")
                    except (OSError,IndexError,ValueError):
                        pass
                if total:
                    rss.append(total)
        sampler=threading.Thread(target=observe,daemon=True)
        sampler.start()
        rows=[]
        hashes={}
        def record(index, name):
            row=page.evaluate("n=>measure(n)",index)
            assert row['urls']==[0,12,0,1][index-1]
            heap=cdp.send("Runtime.getHeapUsage")
            row.update(scene=name,jsHeap=heap["usedSize"],backing=heap.get("backingStorageSize"))
            rows.append({k:round(v,4) if isinstance(v,float) else v for k,v in row.items()})
        for i in range(cold):
            # Stage bytes before starting the timer. Recreate the Worker per open.
            page.evaluate("""()=>{const f=document.querySelector('#file');window.fresh=true;window.handler=f.onchange;f.onchange=null}""")
            page.locator("#file").set_input_files({"name":"benchmark.pptx","mimeType":"application/octet-stream","buffer":deck})
            page.evaluate("()=>{document.querySelector('#file').onchange=window.handler}")
            record(1,"first")
        for i in range(cycles):
            for index in [2,3,4,1]:
                name=scenes[index-1]
                record(index,name)
                if i==0:
                    pic=page.locator("#slide").screenshot()
                    hashes[name]=sha(pic)
                    if shots and index==2:
                        page.screenshot(path=shots,full_page=True)
        stop.set()
        sampler.join()
        version=browser.version
        browser.close()
        return dict(version=version,hashes=hashes,rows=rows,rssPeak=max(rss,default=None),samples=len(rss))


def summary(blocks):
    for tag in sorted({b["tag"] for b in blocks}):
        for name in ["first",*scenes]:
            rows=[r for b in blocks if b["tag"]==tag for r in b["rows"] if r["scene"]==name]
            def q(k,p):
                return sorted(r[k] for r in rows)[math.ceil(p*len(rows))-1]
            print(tag,name,len(rows),*(f"{k}={q(k,.5):.2f}/{q(k,.95):.2f}"
                  for k in ["dom","frame","wasm","media","svg","decode"]),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("before",type=Path)
    p.add_argument("after",type=Path,nargs="?")
    p.add_argument("--cycles",type=int,default=20)
    p.add_argument("--cold",type=int,default=10)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--shot",type=Path)
    args=p.parse_args()
    deck=fixture()
    blocks=[]
    with sync_playwright() as pw:
        for tag in ("abba" if args.after else "a"):
            folder=args.before if tag=="a" else args.after
            print("block",len(blocks),tag,sha(deck),flush=True)
            result=run(pw,folder,deck,args.cycles,args.cold,args.shot if tag=="b" else None)
            if blocks:
                assert result["hashes"]==blocks[0]["hashes"],"render mismatch"
            result.update(tag=tag,dist={f.name:sha(f.read_bytes()) for f in folder.iterdir() if f.is_file()})
            blocks.append(result)
            args.output.write_text(json.dumps(dict(inputHash=sha(deck),inputBytes=len(deck),system=platform.system(),machine=platform.machine(),packages={k:package_version(k) for k in ["python-pptx","Pillow","numpy","playwright"]},blocks=blocks),separators=(",",":")))
            summary(blocks)
