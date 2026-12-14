"""Optional architecture probes only. Python Playwright with installed Chromium shell. No network."""
from playwright.sync_api import sync_playwright
import os,json
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path=os.environ.get("CHROME_BIN"))
    page=browser.new_page()
    page.set_content('<main>old</main>')
    result=page.evaluate("""async () => {
      const ns="http://www.w3.org/2000/svg";
      const check=x=>{if(!x)throw Error('probe failed')};
      const canvas=document.createElement('canvas');canvas.width=canvas.height=2;
      const blob=await new Promise(r=>canvas.toBlob(r));
      const url=URL.createObjectURL(blob), bad=URL.createObjectURL(new Blob(['invalid'],{type:'image/png'}));
      const main=document.querySelector('main');
      const svg=()=>document.createElementNS(ns,'svg');
      const img=async (root,u)=>{
        const el=document.createElementNS(ns,'image');root.append(el);
        el.setAttribute('width','2');el.setAttribute('height','2');
        const ok=new Promise(r=>{el.onload=()=>r(true);el.onerror=()=>r(false)});
        el.setAttribute('href',u);
        if(typeof el.decode==='function'){try {await el.decode();return true} catch {return false}}
        return ok;
      };
      const probe=async()=>{
        const a=svg();const good=await img(a,url);
        const b=svg();const invalid=await img(b,bad);
        check(good&&!invalid);
        check(main.textContent==='old');main.replaceChildren(a);
        const c=svg();check(await img(c,url));main.replaceChildren(c);
        const canFetch=async()=>{try{return (await fetch(url)).ok}catch{return false}};
        check(await canFetch());main.replaceChildren();URL.revokeObjectURL(url);
        check(!await canFetch());URL.revokeObjectURL(bad);
        return {decode:typeof SVGImageElement.prototype.decode,valid:good,invalid,sharedBeforeRevocation:true,fetchAfterRevocation:false};
      };
      const images=await Promise.race([probe(),new Promise((_,reject)=>setTimeout(()=>reject(Error('image timeout')),5000))]);
      const mem=new WebAssembly.Memory({initial:1,maximum:2});
      const old=mem.buffer;const before=old.byteLength;mem.grow(1);const after=mem.buffer.byteLength;
      let rejected=false;try{mem.grow(1)}catch(e){rejected=e instanceof RangeError}
      check(before===65536&&after===131072&&rejected);
      return {images,wasm:{before,after,oldViewBytes:old.byteLength,aboveMaxRejected:rejected}};
    }""")
    print(json.dumps(dict(chromium=browser.version,**result),indent=2))
    browser.close()
