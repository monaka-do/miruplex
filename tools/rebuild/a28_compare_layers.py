"""Controlled z-order, cropping and byte-level noninterference. Offline only."""
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
import json
import os
from tempfile import mkdtemp
from threading import Thread

import numpy as np
from playwright.sync_api import sync_playwright

from a28_compare import JS, MODES, ROOT, SETUP, check, diff, fg, shot, trial, upload


def scene(change):
    # Authoring coordinates, 90 degrees clockwise, integer edges. Express the
    # cover and clipping in display space to identify exact preimages.
    y,x=np.indices((540,960))
    outside=(x<80)|(x>=890)|(y<50)|(y>=480)
    clipped=(x<120)|(y>=420)
    covered=(x>=190)&(x<400)&(y>=110)&(y<300)
    transparent=(x>=470)&(x<530)&(y>=140)&(y<270)
    glass=(x>=580)&(x<760)&(y>=120)&(y<300)
    edit={'crop':outside,'clip':clipped & ~outside,'cover':covered,
          'transparent':transparent,'glass':glass,'none':x<0}[change]
    source=np.zeros((960,540,4),np.uint8)
    source[:480]=[12,106,139,255]
    source[480:]=[205,155,90,255]
    source[np.rot90(transparent),3]=0
    source[np.rot90(edit),:3]=[244,9,61]
    # This step is trusted. Only the output goes to the display harness.
    result=np.rot90(source,-1).copy()
    result[outside|clipped|covered|(result[:,:,3]==0)]=0
    return result


PAINT="""async mode=>{
    const [frame,svg]=prepare(0);
    host.replaceChildren(frame);
    let wire;
    const clone=window.structuredClone;
    window.structuredClone=(value,options)=>{
        wire=value.slice();
        return clone(value,options);
    };
    try {
        const info=await paint(mode,samples[0],svg);
        if(info.rejected||!wire||urls.size)throw Error('transfer');
    }finally{window.structuredClone=clone}
    const make=(name,attrs)=>{
        const e=document.createElementNS(svg.namespaceURI,name);
        for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
        return e;
    };
    const back=make('rect',{width:960,height:540,fill:'#1d2844'});
    const raster=frame.querySelector('[data-test-bg]');
    if(raster instanceof HTMLCanvasElement){
        const rear=svg.cloneNode(false);
        rear.style.cssText='position:absolute;left:0;top:0';
        rear.append(back);frame.prepend(rear);
    }else svg.prepend(back);
    const front=make('g',{});
    front.append(make('rect',{x:190,y:110,width:210,height:190,fill:'#a72120'}),
        make('rect',{x:580,y:120,width:180,height:180,fill:'#ffffff',opacity:0.5}));
    const text=make('text',{x:140,y:365,fill:'white','font-size':24});
    text.textContent='Z order';
    front.append(text);svg.append(front);
    await tick();
    const hash=await crypto.subtle.digest('SHA-256',wire);
    return {bytes:wire.byteLength,hash:Array.from(new Uint8Array(hash)),layers:frame.childElementCount};
}"""


def test(page,out):
    page.evaluate(JS.read_text())
    page.evaluate(SETUP)
    page.evaluate("""()=>{
      const s=document.createElementNS('http://www.w3.org/2000/svg','svg');
      s.setAttribute('width',960);s.setAttribute('height',540);
      s.setAttribute('viewBox','0 0 960 540');layers[0]=s;
    }""")
    report={}
    reference=None
    for mode in MODES:
        for change in ('none','crop','clip','cover','transparent','glass'):
            surface=scene(change)
            upload(page,0,surface)
            wire=page.evaluate(PAINT,mode)
            data,frame=shot(page)
            check(tuple(frame[89,126])==(205,155,90))
            check(tuple(frame[100,825])==(12,106,139))
            check(tuple(frame[160,320])==(167,33,32))
            check(tuple(frame[220,500])==(29,40,68))
            check(tuple(frame[180,100])==(29,40,68))
            check(np.any(np.all(frame[340:368,135:240]==255,axis=2)))
            page.evaluate("""async()=>{host.querySelector('svg:last-child > g:last-child').remove();await tick()}""")
            _,bare=shot(page)
            check(tuple(bare[160,320])==(29,40,68))
            check(tuple(bare[180,630])==tuple(surface[180,630,:3]))
            if change=='none':
                if reference is None:
                    reference=frame
                before,full,plane=wire,frame,bare
                report[mode]=dict(bytes=wire['bytes'],layers=wire['layers'],diffToImage=diff(frame,reference))
                (out/f'{mode}.png').write_bytes(data)
            else:
                same=change!='glass'
                check((wire==before)==same and np.array_equal(full,frame)==same and
                      np.array_equal(plane,bare)==same)
                report[mode][change]=diff(frame,full)[0]
    return report


def main():
    out=Path(mkdtemp(prefix='a28-layers-',dir=ROOT/'target'))
    print(out.relative_to(ROOT),flush=True)
    handler=partial(fg.CandidateHandler,directory=str(fg.vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server,sync_playwright() as api:
        server.served=[]
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            errors=[]
            browser=api.chromium.launch(args=['--no-sandbox'],executable_path=os.environ.get('CHROME_BIN','/usr/bin/chromium'))
            page=trial.reader(browser,f'http://127.0.0.1:{server.server_port}',1,errors)
            report=test(page,out)
            check(not errors)
            (out/'results.json').write_text(json.dumps(report,indent=2))
            browser.close()
        finally:
            server.shutdown()


if __name__=='__main__':
    main()
