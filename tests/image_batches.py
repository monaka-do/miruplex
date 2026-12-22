"""Real Chromium checks for failure and cancellation across decode groups."""
import os
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from playwright.sync_api import sync_playwright, expect
from phase41 import fixture


deck = fixture()
broken = BytesIO()
with ZipFile(BytesIO(deck)) as src, ZipFile(broken,"w",ZIP_DEFLATED) as dst:
    for key in src.namelist():
        data=src.read(key)
        if key.startswith("ppt/media/image7."):
            # Header remains valid, decoder must reject the missing image data.
            data=data[:data.index(b"\xff\xda")]
        dst.writestr(key,data)

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    p=browser.new_page()
    p.add_init_script("""
    const urls=window.live=new Set(),make=URL.createObjectURL.bind(URL),drop=URL.revokeObjectURL.bind(URL);
    URL.createObjectURL=b=>{let u=make(b);urls.add(u);return u};
    URL.revokeObjectURL=u=>{urls.delete(u);drop(u)};
    const decode=SVGImageElement.prototype.decode;
    window.calls=0;
    SVGImageElement.prototype.decode=async function(){
        window.calls++;
        if(window.gate) await window.gate;
        return decode.call(this);
    };
    """)
    p.goto("http://127.0.0.1:4173/")
    host=p.locator("#slide")

    def load(buf):
        p.locator("#file").set_input_files(dict(name="t.pptx",mimeType="application/octet-stream",buffer=buf))
        expect(host).to_have_attribute("data-page","1")

    load(broken.getvalue())
    old=host.locator("svg").element_handle()
    p.locator("#next").click()
    expect(p.locator("#status")).to_contain_text("InvalidImage")
    assert old.evaluate("n=>n===document.querySelector('#slide svg')")
    assert p.evaluate("live.size===0 && calls===4")
    print("OK invalid JPEG in second batch: no partial publish, no URL left")

    load(deck)
    p.evaluate("""()=>{
        window.historyPages=[];
        const host=document.querySelector('#slide');
        new MutationObserver(()=>{historyPages.push(host.dataset.page);host.dataset.testCommit="done"}).observe(host,{childList:true});
        window.gate=new Promise(r=>window.release=r);
        window.calls=0;
        document.querySelector('#next').click();
    }""")
    expect(p.locator("#status")).to_contain_text("準備中")
    for _ in range(200):
        if p.evaluate("calls===4"):
            break
        p.wait_for_timeout(10)
    assert p.evaluate("calls===4 && live.size===4")
    p.evaluate("()=>{document.querySelector('#next').click();release()}")
    expect(host).to_have_attribute("data-page","3")
    assert p.evaluate("calls===4 && live.size===0 && historyPages.join(',')==='3'")
    print("OK CT-06 switch during decode: no stale publish or extra batch")
    p.evaluate("""()=>{
        const original=HTMLCanvasElement.prototype.toDataURL;
        window.encodes=0;
        HTMLCanvasElement.prototype.toDataURL=function(...args){
          window.encodes++;
          return original.apply(this,args);
        }
    }""")
    p.locator("#prev").click()
    expect(host).to_have_attribute("data-page","2")
    assert p.evaluate("encodes===12 && live.size===12")
    assert p.evaluate("""()=>[...document.querySelectorAll('#slide image')]
        .every(img=>live.has(img.getAttribute('href')))""")
    p.screenshot(path=Path(__file__).resolve().parents[1]/"target/evidence/screenshots/17-jpegs.png",full_page=True)
    p.locator("#next").click()
    expect(host).to_have_attribute("data-page","3")
    assert p.evaluate("live.size===0")
    print("OK 12 reduced images, only Blob URLs, all released")
    # Pause the first resized bitmap before prepare() can encode it.
    p.evaluate("""()=>{
        window.encodes=0;
        window.historyPages.length=0;
        delete document.querySelector('#slide').dataset.testCommit;
        const original=window.createImageBitmap;
        window.createImageBitmap=async (...args)=>{
            window.createImageBitmap=original;
            const bitmap=await original.apply(window,args);
            window.held=bitmap;
            await new Promise(resolve=>{
                window.resumeBitmap=resolve;
                document.querySelector('#slide').dataset.testBitmap="held";
            });
            return bitmap;
        };
        document.querySelector('#prev').click();
    }""")
    expect(host).to_have_attribute("data-test-bitmap","held")
    p.evaluate("()=>{document.querySelector('#next').click();resumeBitmap()}")
    expect(host).to_have_attribute("data-test-commit","done")
    assert p.evaluate("held.width===0 && encodes===0 && live.size===0 && historyPages.join(',')==='3'")
    print("OK CT-46 cancellation after bitmap decode skips PNG and releases bitmap")
    browser.close()
