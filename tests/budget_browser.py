"""Phase 5. Real PPTX and Chromium. Hold one decode to observe the other failing."""
import os
from io import BytesIO
from pathlib import Path
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
from playwright.sync_api import sync_playwright, expect

def fixture():
    deck=Presentation()
    image=BytesIO()
    Image.new("RGB",(3072,3072),"#237593").save(image,"PNG")
    for i in range(4):
        shapes=deck.slides.add_slide(deck.slide_layouts[6]).shapes
        shapes.add_textbox(Inches(1),Inches(.4),Inches(8),Inches(.75)).text=f"Memory trial   /   {i+1}"
        if i in (1,2):
            if i==2:
                image=BytesIO()
                Image.new("RGB",(4056,4056),"#224677").save(image,"PNG")
            for x in (1,5):
                shapes.add_picture(image,Inches(x),Inches(1.6),width=Inches(3.7))
    buf=BytesIO()
    deck.save(buf)
    return dict(name="memory.pptx",mimeType="application/octet-stream",buffer=buf.getvalue())

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page=browser.new_page(viewport={"width":1280,"height":880})
    page.add_init_script("""
      window.live=new Set();
      const make=URL.createObjectURL.bind(URL),drop=URL.revokeObjectURL.bind(URL);
      URL.createObjectURL=b=>{const u=make(b);live.add(u);return u};
      URL.revokeObjectURL=u=>{live.delete(u);drop(u)};
      const decode=SVGImageElement.prototype.decode;
      window.hold=fail=>{
        window.calls=0;
        const gate=new Promise(r=>window.release=r);
        SVGImageElement.prototype.decode=function(){
          calls++;
          if (fail && calls===1) return Promise.reject(Error("first"));
          return gate.then(()=>decode.call(this));
        };
      };
      window.restore=()=>{SVGImageElement.prototype.decode=decode};
    """)
    page.goto(os.getenv("MP_BEFORE","http://127.0.0.1:4173/"))
    host=page.locator("#slide")
    status=page.locator("#status")
    deck=fixture()
    def held():
        for _ in range(200):
            if page.evaluate("window.calls===2"):
                return
            page.wait_for_timeout(10)
        raise AssertionError("two decode calls expected")
    def load():
        page.locator("#file").set_input_files(deck)
    def move(n):
        page.locator("#page").fill(str(n))
        page.locator("#page").dispatch_event("change")
    load()
    expect(host).to_have_attribute("data-page","1")
    page.evaluate("hold(true)")
    move(2)
    held()
    if os.getenv("MP_BEFORE"):
        expect(status).to_contain_text("InvalidImage")
        assert page.evaluate("live.size===0")
        print("CT-43 pre-fix: URL revoked while second decode is held")
        browser.close()
        raise SystemExit
    page.evaluate("""async()=>{const {ledger}=await import('./budget.js');
      window.snapshot=()=>ledger.snapshot()}""")
    snapshot=lambda:page.evaluate("snapshot()")
    pending=snapshot()
    assert pending["owners"]==3 and pending["image"]>=3072**2*4
    assert page.evaluate("live.size===1")
    page.evaluate("release(); restore()")
    expect(status).to_contain_text("InvalidImage")
    expect(host).to_have_attribute("data-page","1")
    assert snapshot()["owners"]==2 and page.evaluate("live.size===0")
    print("CT-43 held through last decode, released on failure")
    move(2)
    expect(host).to_have_attribute("data-page","2")
    old=host.locator("svg").element_handle()
    prior=snapshot()
    assert 1024**2 < prior["image"] < 1100*1024 and page.evaluate("live.size===1")
    move(3)
    expect(status).to_contain_text("BudgetExceeded")
    assert old.evaluate("n=>n===document.querySelector('#slide svg')")
    assert snapshot()["total"]==prior["total"] and page.evaluate("live.size===1")
    # CT-103: keep the error and complete retained slide, not the focused
    # numeric input below it. Reject a layout shift outside the capture.
    box = host.bounding_box()
    assert box and box["y"] + box["height"] <= 760
    page.screenshot(path=Path(__file__).resolve().parents[1]/"target/evidence/screenshots/15-budget.png",
                    clip={"x": 0, "y": 0, "width": 1280, "height": 760})
    move(4)
    expect(host).to_have_attribute("data-page","4")
    assert snapshot()["image"]==0 and page.evaluate("live.size===0")
    move(3)
    expect(host).to_have_attribute("data-page","3")
    expect(status).to_contain_text("画像を縮小表示")
    assert snapshot()["image"]<128*1024
    move(4)
    expect(host).to_have_attribute("data-page","4")
    print("CT-25 shared image charged once, old DOM preserved on budget refusal, recovery OK")
    page.evaluate("hold(false)")
    move(2)
    held()
    load()
    expect(host.locator("svg")).to_have_count(0)
    assert snapshot()["image"]>0 and page.evaluate("live.size===1")
    page.evaluate("release(); restore()")
    expect(host).to_have_attribute("data-page","1")
    s=snapshot()
    assert s["owners"]==2 and s["image"]==0 and page.evaluate("live.size===0")
    assert 0<s["wasm"]<=128*1024**2 and s["peak"]<=256*1024**2
    assert s["reserved"]+s["wasm"]==128*1024**2
    print("CT-28 replacement, managed bytes after cleanup",s)
    browser.close()
