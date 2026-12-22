"""T05/T09 real files, one engine. RSS is observational, never an absolute gate."""
import os
import hashlib
import threading
import re
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo
import psutil
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.util import Inches, Pt
from playwright.sync_api import sync_playwright, expect

def fixture(n):
    deck=Presentation()
    deck.slide_width=Inches(40/3)
    deck.slide_height=Inches(7.5)
    for i in range(2):
        shapes=deck.slides.add_slide(deck.slide_layouts[6]).shapes
        p=shapes.add_textbox(Inches(.6), Inches(.6), Inches(12), Inches(.8)).text_frame.paragraphs[0]
        p.text=f"Document {n}   /   Image budget   /   0{i+1}"
        p.font.size=Pt(30)
        if not i:
            for j,color in enumerate(["#245975","#067a68"]):
                image=Image.new("RGB",(3840,2160),color)
                draw=ImageDraw.Draw(image)
                for k in range(10):
                    h=(k*13+n*17+j*23)%94*14
                    draw.rectangle((300+334*k,1820-h,518+334*k,1820),fill="#b7e9dd")
                buf=BytesIO()
                image.save(buf,"JPEG",quality=82)
                shapes.add_picture(buf, Inches(.65+j*6.2), Inches(2), width=Inches(5.8))
    buf=BytesIO()
    deck.save(buf)
    fixed=BytesIO()
    with ZipFile(buf) as src, ZipFile(fixed,"w") as dst:
        for path in sorted(src.namelist()):
            dst.writestr(ZipInfo(path),src.read(path),compress_type=ZIP_DEFLATED)
    return dict(name=f"{n}.pptx",mimeType="application/octet-stream",buffer=fixed.getvalue())

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page=browser.new_page(viewport={"width":1280,"height":880})
    page.goto("http://127.0.0.1:4173/")
    expect(page.locator("output")).to_contain_text("接続成功")
    # A visible range depends on the host width even with no image plan.
    page.evaluate("""async()=>{
      const {observeViewport}=await import('/viewport.js');
      const host=document.body.appendChild(document.createElement('div'));
      host.style.cssText="width:200px;height:100px";
      host.id="range-host";
      window.watch=observeViewport(host,()=>({
        width:host.clientWidth,height:host.clientHeight,dpr:window.devicePixelRatio
      }));
      window.rangeHost=host;
      watch.set(box=>host.dataset.columns=String(Math.ceil(box.width/100)));
    }""")
    range_host=page.locator("#range-host")
    expect(range_host).to_have_attribute("data-columns","2")
    page.evaluate("rangeHost.style.width='350px'")
    expect(range_host).to_have_attribute("data-columns","4")
    page.evaluate("""()=>{
      watch.set(()=>rangeHost.dataset.columns="stale");
      watch.set();
      window.dispatchEvent(new Event('resize'));
    }""")
    page.wait_for_timeout(200)
    expect(range_host).to_have_attribute("data-columns","4")
    page.evaluate("""()=>{
      watch.set(()=>rangeHost.dataset.columns="disposed");
      watch.dispose();
      window.dispatchEvent(new Event('resize'));
    }""")
    page.wait_for_timeout(200)
    expect(range_host).to_have_attribute("data-columns","4")
    page.evaluate("rangeHost.remove()")
    decks=[fixture(i) for i in range(1,4)]
    print("T05 fixture SHA256",hashlib.sha256(decks[0]["buffer"]).hexdigest())
    proc=psutil.Process()
    def rss():
        total=0
        for child in proc.children(recursive=True):
            try:
                if any(x in child.name().lower() for x in ("chrome","chromium","headless")):
                    total+=child.memory_info().rss
            except psutil.Error:
                pass
        return total
    samples=[rss()]
    stop=threading.Event()
    def sample():
        while not stop.wait(.02):
            samples.append(rss())
    thread=threading.Thread(target=sample,daemon=True)
    thread.start()
    page.locator("#file").set_input_files(decks[0])
    host=page.locator("#slide")
    expect(host).to_have_attribute("data-page","1")
    page.wait_for_timeout(250)
    stop.set()
    thread.join()
    if os.name=="posix" and Path("/proc").exists():
        assert max(samples)>0
    page.evaluate("""async()=>{
      window.snap=()=>ledger.snapshot();
      window.ledger=(await import('./budget.js')).ledger;
    }""")
    def expanded():
        text=page.evaluate("document.querySelector('#detail').textContent")
        return int(re.search(r"([0-9,]+) B",text).group(1).replace(",",""))
    first=expanded()
    stats=page.evaluate("snap()")
    print("T05 Chromium",browser.version,"RSS bytes baseline/peak/end",samples[0],max(samples),samples[-1],
          "samples",len(samples),"image bytes",stats["image"])
    if os.getenv("MP_RSS_ONLY"):
        browser.close()
        raise SystemExit
    assert 0<stats["image"]<8*1024**2
    expect(host.locator("image")).to_have_count(2)
    page.screenshot(path=Path(__file__).resolve().parents[1]/"target/evidence/screenshots/16-4k.png")
    page.evaluate("""async()=>{
      const {viewer,mount}=await import('./main.js');
      window.views=[viewer]; window.roots=[document];
      for (let n=1;n<=2;n++) {
        const div=document.body.appendChild(document.createElement('div'));
        const root=div.attachShadow({mode:'open'});
        root.append(document.querySelector('style').cloneNode(true));
        for(const tag of ['header','main'])root.append(document.querySelector(tag).cloneNode(true));
        root.querySelector('#slide').replaceChildren();
        root.querySelector('#slide').removeAttribute('data-page');
        roots.push(root); views.push(mount(root));
      }
    }""")
    for i in (1,2):
        page.locator("#file").nth(i).set_input_files(decks[i])
    for i in range(3):
        expect(page.locator("#slide").nth(i)).to_contain_text(f"Document {i+1}")
    before=page.evaluate("snap()")
    assert before["owners"]==4 and before["image"]>2*stats["image"]
    assert before["peak"]<=256*1024**2 and before["image"]<=64*1024**2
    assert page.evaluate("document.querySelector('#slide').dataset.page")== "1"
    # CT-152. Observe the real CSS reads on one host during image -> text ->
    # resize -> image. A pending timer from page 1 must not measure page 2.
    page.evaluate("""()=>{
      const host=document.querySelector('#slide');
      const style=window.getComputedStyle;
      const width=Object.getOwnPropertyDescriptor(Element.prototype,'clientWidth').get;
      window.viewportReads={style:0,width:0};
      window.getComputedStyle=function(el,...args){
        if(el===host) viewportReads.style++;
        return style.call(window,el,...args);
      };
      Object.defineProperty(host,'clientWidth',{configurable:true,get(){
        viewportReads.width++;
        return width.call(this);
      }});
      window.restoreViewport=()=>{window.getComputedStyle=style;delete host.clientWidth};
      roots.forEach(r=>r.querySelector('#next').click());
    }""")
    for i in range(3):
        expect(page.locator("#slide").nth(i)).to_have_attribute("data-page","2")
        expect(page.locator("#slide").nth(i)).to_contain_text(f"Document {i+1}")
    assert page.evaluate("snap().image===0")
    page.evaluate("window.dispatchEvent(new Event('resize'))")
    page.wait_for_timeout(250)  # Allow the 100 ms resize debounce to expire.
    assert page.evaluate("viewportReads")==dict(style=0,width=0)
    page.evaluate("roots[0].querySelector('#prev').click()")
    expect(page.locator("#slide").first).to_have_attribute("data-page","1")
    assert page.evaluate("viewportReads.style>0 && viewportReads.width>0")
    page.evaluate("restoreViewport()")
    again=page.evaluate("document.querySelector('#detail').textContent")
    print("T09 three documents",before,"restored",again.splitlines()[-1])
    print("CT-44 first/reopened", first, expanded())
    assert expanded()>first*2
    for _ in range(5):
        for n in (2,1):
            page.evaluate("""n=>roots.forEach(r=>{
                if(r.querySelector('#slide').dataset.page!==String(n))r.querySelector('#next').click()
            })""",n)
            for i in range(3):
                expect(page.locator("#slide").nth(i)).to_have_attribute("data-page",str(n))
            assert page.evaluate("snap().owners===4")
            assert page.evaluate("snap().image")== (0 if n==2 else before["image"])
    print("T09 5 more round trips, stable image and owner counts")
    await_count=page.evaluate("""async()=>{
      await Promise.all(views.map(v=>v.dispose()));
      return snap().total;
    }""")
    assert await_count==0
    print("T09 all managed bytes returned")
    browser.close()
