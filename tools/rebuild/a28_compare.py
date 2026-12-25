"""A28 isolated five-way rendering benchmark. Never imported by the product."""
from base64 import b64encode
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import math
import os
import struct
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory, mkdtemp
from threading import Thread
import zlib

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

import a28_mask_cost as trial
from a28_mask_cost import ROOT, check, fg
from a28_compare_mask import surfaces

MODES = ['image','svg','rect','png','rgba']
JS = Path(__file__).with_suffix('.js')
SETUP = """async () => {
    window.samples={};
    window.layers={};
    window.urls=new Set();
    window.creations=0;
    const create=URL.createObjectURL.bind(URL), revoke=URL.revokeObjectURL.bind(URL);
    URL.createObjectURL=b=>{
        if(b.type!=='image/png'||b.size>524288) throw Error('unexpected Blob');
        const url=create(b); urls.add(url); creations++; return url;
    };
    URL.revokeObjectURL=url=>{ if(!urls.delete(url)) throw Error('unexpected revoke'); revoke(url) };
    window.host=document.createElement('div');
    host.style.cssText='position:fixed;left:0;top:0;width:960px;height:540px;background:white;z-index:5';
    document.body.append(host);
    window.prepare=pos=>{
        const frame=document.createElement('div');
        frame.style.cssText='width:960px;height:540px;position:relative';
        const svg=layers[pos].cloneNode(true);
        svg.style.cssText='position:relative;display:block;background:transparent';
        frame.append(svg);
        return [frame,svg];
    };
    window.tick=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
}"""
RUN = """async ([mode,pos])=>{
    const [frame,svg]=prepare(pos);
    frame.style.visibility="hidden";host.append(frame);
    const start=performance.now();
    const result=await paint(mode,samples[pos],svg);
    const ready=performance.now()-start;
    if(urls.size) throw Error('leaked URL');
    if(result.rejected) {
        if(frame.querySelector('[data-test-bg]')) throw Error('partial');
        frame.remove();return {rejected:true,ready};
    }
    frame.style.visibility="visible";host.replaceChildren(frame);
    await tick();
    return {...result,ready,elapsed:performance.now()-start};
}"""


def upload(page, pos, pixels):
    check(pixels.shape==(540,960,4))
    enc=b64encode(zlib.compress(pixels.tobytes())).decode()
    page.evaluate("""async ([id,enc])=>{
        const bytes=Uint8Array.from(atob(enc),c=>c.charCodeAt(0));
        const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate'));
        samples[id]=new Uint8Array(await new Response(stream).arrayBuffer());
    }""",[pos,enc])


def layer(page,pos,raw,parts):
    if pos:
        check(page.evaluate('([d,n])=>reader.openCompatible(new Uint8Array(d),2,n)',[list(raw),pos])=='ok')
        page.evaluate('document.fonts.ready')
        fg.check_slide(page.locator('#page > svg'),parts,pos)
    page.evaluate("""n=>{
        const svg=document.querySelector('#page > svg').cloneNode(true);
        if(!n) svg.replaceChildren();
        layers[n]=svg;
    }""",pos)


def shot(page):
    data=page.screenshot(clip=dict(x=0,y=0,width=960,height=540))
    return data,np.array(Image.open(BytesIO(data)).convert('RGB'))


def diff(a,b):
    d=np.abs(a.astype('i2')-b)
    return [int(np.any(d,axis=2).sum()),int(d.max()),round(float(d.mean()),6)]


def reference(page,pos,pixels):
    # Independent rasterizer for the control plane. Never export an unmasked overlay.
    buf=BytesIO()
    Image.fromarray(pixels).save(buf,'PNG')
    page.evaluate("""async ([n,b64])=>{
        const [frame,svg]=prepare(n);
        const img=new Image();
        img.src='data:image/png;base64,'+b64;
        await img.decode();
        img.style.cssText='position:absolute;left:0;top:0';
        frame.insertBefore(img,svg);
        frame.style.visibility="visible";host.replaceChildren(frame);
        await tick();
    }""",[pos,b64encode(buf.getvalue()).decode()])
    return shot(page)[1]


def vertical(a):
    count=0
    prior=set()
    for row in a.view('<u4').reshape(540,960):
        edges=np.r_[0,np.where(row[1:]!=row[:-1])[0]+1,960]
        current=set(zip(edges[:-1],edges[1:],row[edges[:-1]]))
        count+=len(current-prior)
        prior=current
    return count


def boundaries(page):
    page.evaluate("()=>{layers[9]=layers[0]}")
    # Exact lengths and cardinalities, separated by one. Alternate the first
    # pixels on each row so vertical merging cannot lower the count.
    results={}
    for limit in (32768,32769,4096,4097):
        a=np.zeros((540,960,4),dtype='u1')
        a[:,:,3]=255
        if limit>4097:
            for y in range(540):
                n=(limit//540)+(y<limit%540)
                a[y,:,0]=(np.minimum(np.arange(960),n-1)+y)%2
        else:
            a.view('<u4').reshape(-1)[:limit]=np.arange(limit,dtype='u4')+0xff000000
        upload(page,9,a)
        for mode in ['svg','rect']:
            result=page.evaluate(RUN,[mode,9])
            check(bool(result.get('rejected'))==(limit in (32769,4097)))
            results[f'{mode}-{limit}']=result.get('rects','rejected')
    return results


def stats(rows):
    valid=[r for r in rows if not r.get('rejected')]
    if not valid:
        return {'rejected':len(rows),'rejectionMs':round(median(r['ready'] for r in rows[1:]),3)}
    check(len(rows)==len(valid))
    summary=dict(firstMs=round(rows[0]['ready'],3),n=len(rows)-1)
    for field in ['ready','elapsed','encodeMs','buildMs','cpuMs','heapMiB','rssMiB']:
        values=sorted(x[field] for x in rows[1:])
        summary[field]=[round(median(values),3),round(values[math.ceil(.95*len(values))-1],3)]
    for field in ['bytes','rects','pathLength']:
        check(len({r.get(field) for r in valid})==1)
        summary[field]=valid[0].get(field)
    return summary


def process(session):
    rows=session.send('SystemInfo.getProcessInfo')['processInfo']
    rss=0
    for proc in rows:
        try:
            rss+=int(Path(f"/proc/{proc['id']}/statm").read_text().split()[1])
        except FileNotFoundError:
            pass
    return sum(p['cpuTime'] for p in rows),rss*os.sysconf('SC_PAGE_SIZE')/2**20


def inspect(browser,server,binary,out):
    errors=[]
    origin=f'http://127.0.0.1:{server.server_port}'
    one,two=[trial.reader(browser,origin,n,errors) for n in (1,2)]
    base,masked,privacy=surfaces(one,two,binary)
    two.close()
    parts=fg.derivative()
    raw=fg.fg.pack(parts)
    page=one
    page.evaluate(JS.read_text())
    page.evaluate(SETUP)
    control=base.copy()
    control[40:470,110:770]=0
    data={0:base,1:masked[1],4:masked[4],2:control}
    report=dict(browser=browser.version,wasm=fg.digest(fg.WASM.read_bytes()),privacy=privacy,
                scenes={},results={},fidelity={},visits={},rounds=11)
    refs={}
    for pos in [1,4,2,0]:
        layer(page,pos,raw,parts)
        upload(page,pos,data[pos])
        report['scenes'][pos]=dict(trial.cost(page,data[pos]),vertical=vertical(data[pos]))
        refs[pos]=reference(page,pos,data[pos]),reference(page,pos,base if pos!=2 else control)
    page.evaluate("()=>document.querySelector('#page').replaceChildren()")
    # Time only the display path from a prepared redacted surface. Rotate
    # method order per round, and alternate slide order. No screenshot in CPU window.
    session=browser.new_browser_cdp_session()
    cdp=page.context.new_cdp_session(page)
    timings={(m,p):[] for m in MODES for p in data}
    for i in range(report['rounds']):
        for m in MODES[i%5:]+MODES[:i%5]:
            for pos in ([0,1,4,2] if i%2==0 else [2,4,1,0]):
                page.evaluate('()=>host.replaceChildren()')
                cdp.send('HeapProfiler.collectGarbage')
                cpu,_=process(session)
                result=page.evaluate(RUN,[m,pos])
                after,rss=process(session)
                result.update(cpuMs=(after-cpu)*1000,rssMiB=rss,
                              heapMiB=cdp.send('Runtime.getHeapUsage')['usedSize']/2**20)
                if m=='svg':
                    check(bool(result.get('rejected'))!=report['scenes'][pos]['accepted'])
                elif m=='rect':
                    count=report['scenes'][pos]['vertical']
                    check(bool(result.get('rejected'))==(count>32768))
                    if count<=32768:
                        check(result['rects']==count)
                elif result.get('rejected'):
                    raise ValueError((m,pos,'encoder cap'))
                timings[m,pos].append(result)
    for (m,pos),rows in timings.items():
        report['results'][f'{m}-{pos}']=stats(rows)
    for m in MODES:
        visits={}
        for pos in [0,2,1,4,1,4,1,4]:
            if page.evaluate(RUN,[m,pos]).get('rejected'):
                continue
            png,composed=shot(page)
            check(visits.setdefault(pos,fg.digest(png))==fg.digest(png))
            # Remove the foreground and verify the entire remaining raster.
            page.evaluate("""()=>host.querySelectorAll('svg > :not([data-test-bg])').forEach(n=>n.remove())""")
            _,plane=shot(page)
            rgba=data[pos]
            page.evaluate("async()=>{host.style.background='black';await tick()}")
            _,dark=shot(page)
            page.evaluate("()=>{host.style.background='white'}")
            expected=np.where(rgba[:,:,3,None]==0,255,rgba[:,:,:3])
            result=dict(background=diff(plane,expected),black=diff(dark,rgba[:,:,:3]),composite=diff(composed,refs[pos][0]),
                        unmasked=diff(composed,refs[pos][1]))
            key=f'{m}-{pos}'
            check(report['fidelity'].setdefault(key,result)==result)
            if pos in (1,2):
                (out/f'{key}.png').write_bytes(png)
        report['visits'][m]=visits
    report['boundary']=boundaries(page)
    # Fill a valid PNG to the byte boundary using a private zero-filled test chunk.
    buf=BytesIO()
    Image.new('RGB',(960,540),'red').save(buf,'PNG')
    png=buf.getvalue()
    extra=524288-len(png)-12
    body=b'teSt'+bytes(extra)
    png=png[:-12]+struct.pack('>I',extra)+body+struct.pack('>I',zlib.crc32(body))+png[-12:]
    check(len(png)==524288)
    report['security']=page.evaluate(SAFETY,[MODES,b64encode(png).decode()])
    check(not errors and set(server.served)=={report['wasm']})
    report['externalAttempts']=len(errors)
    (out/'raw.json').write_text(json.dumps({f'{m}-{p}':v for (m,p),v in timings.items()}))
    (out/'report.json').write_text(json.dumps(report,indent=2))


def main():
    out=Path(mkdtemp(prefix='a28-compare-',dir=ROOT/'target'))
    print(out.relative_to(ROOT),flush=True)
    with TemporaryDirectory(dir=ROOT/'target') as tmp:
        binary=trial.build(Path(tmp))
        with ThreadingHTTPServer(('127.0.0.1',0),partial(fg.CandidateHandler,directory=str(fg.vertical.SITE))) as server, sync_playwright() as api:
            server.served=[]
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                browser=api.chromium.launch(args=['--no-sandbox'],executable_path=os.environ.get('CHROME_BIN','/usr/bin/chromium'))
                inspect(browser,server,binary,out)
                browser.close()
            finally:
                server.shutdown()


SAFETY = """async ([modes,exact])=>{
    let denied=0,cancelled=0;
    const blank=()=>{const [f,s]=prepare(0);host.replaceChildren(f);return s};
    const forbid=async (mode,input,svg)=>{
        let failed=false;
        try{await paint(mode,input,svg)}catch{failed=true}
        if(!failed||urls.size||svg.parentNode?.querySelector('[data-test-bg]'))throw Error("unsafe acceptance");
        denied++;
    };
    const hidden=samples[0].slice();
    hidden[0]=123;hidden[3]=0;
    for(const mode of modes){
        await forbid(mode,hidden,blank());
        await forbid(mode,hidden.slice(1),blank());
        await forbid(mode,new Uint8Array(hidden.length+1),blank());
        const s=blank();
        const a=document.createElementNS(s.namespaceURI,"g");
        a.setAttribute("href","https://invalid.example/rejected");
        s.append(a);
        await forbid(mode,samples[0],s);
    }
    const save=HTMLCanvasElement.prototype.toBlob;
    for(const mode of ['png','image']){
        try {
            HTMLCanvasElement.prototype.toBlob=cb=>cb(new Blob([new Uint8Array([1,2,3])],{type:"image/png"}));
            await forbid(mode,samples[0],blank());
            const valid=Uint8Array.from(atob(exact),c=>c.charCodeAt(0));
            HTMLCanvasElement.prototype.toBlob=cb=>cb(new Blob([valid],{type:"image/png"}));
            if((await paint(mode,samples[0],blank())).bytes!==524288)throw Error("boundary");
            HTMLCanvasElement.prototype.toBlob=cb=>cb(new Blob([new Uint8Array(524289)],{type:"image/png"}));
            if(!(await paint(mode,samples[0],blank())).rejected)throw Error("oversize");
        } finally {HTMLCanvasElement.prototype.toBlob=save}
        const s=blank();
        const pending=paint(mode,samples[0],s);
        const replacement=blank();
        try {await pending;throw Error("stale result")}
        catch(e){if(e.message==="stale result" || urls.size || replacement.children.length ||
            s.parentNode.querySelector('[data-test-bg]'))throw e;}
        cancelled++;
    }
    // Replace the old surface while the decoder or SVG image is pending.
    for(const mode of ['png','image']){
        const old=blank(), next=prepare(0)[0];
        const swap=()=>host.replaceChildren(next);
        const bitmap=window.createImageBitmap, prepend=old.prepend.bind(old);
        if(mode==='png') window.createImageBitmap=(...args)=>{const p=bitmap.apply(window,args);swap();return p};
        else old.prepend=node=>{prepend(node);swap()};
        try {await forbid(mode,samples[0],old)} finally {window.createImageBitmap=bitmap}
        if(host.firstChild!==next||host.querySelector('[data-test-bg]'))throw Error('late paint');
        cancelled++;
    }
    await forbid("external",samples[0],blank());
    return {denied,cancelled,blobCreated:creations,unreleased:urls.size};
}"""

if __name__=='__main__':
    main()
