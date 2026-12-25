"""Additional isolated measurement of JPEG-derived pixels and WebAssembly copies."""
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from zipfile import ZipFile

import numpy as np
from playwright.sync_api import sync_playwright

import a2823
from a28_compare import JS, MODES, ROOT, RUN, SETUP, check, diff, fg, shot, trial, upload


def jpeg():
    host=a2823.host
    raw,=[v for k,v in host.pinned(host.inputs()).items() if k.startswith('af4dfc3a')]
    index,size,pin=host.PINS['af4dfc3a']
    with ZipFile(BytesIO(raw)) as z:
        part=z.read(z.infolist()[index-1])
    check(len(part)==size)
    host.admit(part,False,pin)
    with TemporaryDirectory(dir=ROOT/'target') as tmp:
        folder=Path(tmp)
        (folder/'part').write_bytes(part)
        binary=a2823.build(folder,Path(__file__).with_name('a28_raster_probe.rs'))
        rgb,_=host.decode(binary,'photo')
    # Center crop after isolated decoding. Does not authorize releasing a
    # cropped JPEG or establish noninterference before lossy compression.
    rgba=np.zeros((540,960,4),np.uint8)
    rgba[:,83:877,:3]=np.frombuffer(rgb,np.uint8).reshape(596,794,3)[28:568]
    rgba[:,83:877,3]=255
    return rgba


def measure(page):
    page.evaluate(JS.read_text())
    page.evaluate(SETUP)
    page.evaluate("""()=>{
      const s=document.createElementNS('http://www.w3.org/2000/svg','svg');
      s.setAttribute('width',960);s.setAttribute('height',540);
      s.setAttribute('viewBox','0 0 960 540');layers[0]=s;
      const clone=window.structuredClone;
      window.structuredClone=(value,opt)=>{
          const mem=new WebAssembly.Memory({initial:Math.ceil(value.byteLength/65536),maximum:1024});
          const src=new Uint8Array(mem.buffer,0,value.length);
          src.set(value);
          const timings=[];
          for(let i=0;i<11;i++){
              const start=performance.now();
              const copy=src.slice();
              timings.push(performance.now()-start);
              if(copy.length!==value.length||copy.buffer===mem.buffer)throw Error('copy');
          }
          timings.shift();timings.sort((a,b)=>a-b);
          window.measurement={wasmBytes:mem.buffer.byteLength,copyBytes:value.length,
              copyMedianMs:(timings[4]+timings[5])/2};
          return clone(value,opt);
      }
    }""")
    rgba=jpeg()
    upload(page,0,rgba)
    report={'source':dict(trial.cost(page,rgba))}
    for mode in MODES:
        # Reset the measurement before each method, including encoder refusals.
        page.evaluate('()=>{window.measurement=null;host.replaceChildren()}')
        result=page.evaluate(RUN,[mode,0])
        row=dict(copy=page.evaluate('()=>window.measurement'),rejected=result.get('rejected',False))
        if not row['rejected']:
            check(row['copy']['copyBytes']==result['bytes'])
            row['difference']=diff(shot(page)[1],np.where(rgba[:,:,3,None]==0,255,rgba[:,:,:3]))
            row['canvasBytes']=page.evaluate('()=>[...host.querySelectorAll("canvas")].reduce((n,c)=>n+4*c.width*c.height,0)')
        report[mode]=row
    return report


def main():
    handler=partial(fg.CandidateHandler,directory=str(fg.vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server,sync_playwright() as api:
        server.served=[]
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            errors=[]
            browser=api.chromium.launch(args=['--no-sandbox'],executable_path=os.environ.get('CHROME_BIN','/usr/bin/chromium'))
            page=trial.reader(browser,f'http://127.0.0.1:{server.server_port}',1,errors)
            report=measure(page)
            check(not errors)
            print(json.dumps(report))
            browser.close()
        finally:
            server.shutdown()


if __name__=='__main__':
    main()
