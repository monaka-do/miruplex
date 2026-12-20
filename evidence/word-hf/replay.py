"""Check the previous six synthetic DOCX and a deliberately wrong UTF-16 offset."""
import json
import os
import sys
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests/ooxml"))
from headers import fixture
from preview import ASSETS, COOKIE, Handler, SITE

def load(page, name, data):
    page.locator("#file").set_input_files(dict(name=name,mimeType="application/octet-stream",buffer=data))
    expect(page.locator("#status")).to_have_attribute("data-state","ready",timeout=12000)
    return page.locator("#preview")

def main():
    if not __debug__:
        raise ValueError("enable assertions")
    out = Path("target/hf/replay")
    out.mkdir(parents=True,exist_ok=True)
    source = Path(sys.argv[1]) if len(sys.argv)>1 else Path("target/hf")
    rejected = []
    rows = {}
    with ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(SITE))) as srv, sync_playwright() as pw:
        Thread(target=srv.serve_forever,daemon=True).start()
        origin=f"http://127.0.0.1:{srv.server_port}/"
        browser=pw.chromium.launch(executable_path=os.environ["CHROME_BIN"])
        version=browser.version
        ctx=browser.new_context(viewport=dict(width=1024,height=700),service_workers="block")
        ctx.add_cookies([dict(name=COOKIE[0],value=COOKIE[1],url=origin)])
        allowed={origin+a for a in ASSETS}
        ctx.route("**/*",lambda r:r.continue_() if r.request.method=="GET" and r.request.url in allowed else (rejected.append("network"),r.abort()))
        page=ctx.new_page()
        page.on("pageerror",lambda _:rejected.append("error"))
        for key,n in [("plain",0),("header",1),("footer",1),("both",2),("header-text",0),("footer-text",0)]:
            page.goto(origin)
            name=key+".docx"
            data=(source/name).read_bytes()
            root=load(page,name,data)
            assert "本文の表示テスト" in root.inner_text()
            for part,label in [("header","ヘッダー"),("footer","フッター")]:
                area=root.locator(".word-"+part)
                assert area.count()==int(key.startswith(part) or key=="both")
                if key==part+"-text":
                    expect(area).to_contain_text(label)
                elif area.count():
                    expect(area.locator("canvas")).to_be_visible()
            canvases=root.locator("canvas")
            expect(canvases).to_have_count(n)
            # Require visible non-white pixels, including in both copies of the shared logo.
            pixels=canvases.evaluate_all("""cs=>cs.map(c=>{
              const p=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
              let count=0;
              for(let i=0;i<p.length;i+=4)if(p[i+3]>100&&Math.min(p[i],p[i+1],p[i+2])<190)count++;
              return count;
            })""")
            assert all(x>50 for x in pixels)
            assert page.locator("#omissions").count()==0
            page.screenshot(path=out/(key+".png"),full_page=True)
            rows[name]=dict(input_sha256=sha256(data).hexdigest(),body=True,ink=pixels)
        page.add_init_script("""window.Worker=class extends Worker{constructor(...args){super(...args);
          this.addEventListener('message',({data})=>{
            const picture=data.stories[0].blocks[0].pictures[0];
            window.originalOffset=picture[0]; picture[0]=0;
          });}}""")
        mutations=[]
        for strict in (False,True):
            page.goto(origin)
            root=load(page,"mutant.docx",fixture(strict,"media"))
            p=root.locator(".word-header p")
            order=p.evaluate("""p=>Array.from(p.childNodes,n=>n.nodeName==="CANVAS"?["image"]:
              [n.textContent,Number(getComputedStyle(n.nodeType===1?n:p).fontWeight)>=600])""")
            assert page.evaluate("originalOffset")==7
            assert order!=[["上・通常",False],["A📚",True],["image"],["B",True]] and order[0]==["image"]
            mutations.append(dict(strict=strict,offset=0,detected=True))
        assert not rejected
        browser.close()
    assets={p.name:sha256(p.read_bytes()).hexdigest() for p in SITE.iterdir() if p.is_file()}
    result=dict(browser=version,viewport=[1024,700],assets=assets,cases=rows,mutations=mutations,unexpected=rejected)
    (out/"replay.json").write_text(json.dumps(result,indent=2)+"\n")
    print("PASS replay",len(rows),"mutations",len(mutations))
if __name__=="__main__":
    main()
