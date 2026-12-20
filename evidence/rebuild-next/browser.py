"""Frozen, synthetic ZIP -> Worker -> wasm -> SVG -> Chromium. No user files."""
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread

from PIL import Image, ImageColor
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/rebuild"))
from verify import fixtures, pack, components, ensure, OUT

SITE = OUT / "site"
SHOTS = OUT / "screens"
SAMPLES = {"Strict/p/inherit":"red","Strict/p/changed-parent":"blue",
           "Strict/w/double":"word","Strict/s/implicit":"excel"}


class Static(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path not in ('/', '/worker.js', '/view.js', '/wasm.wasm'):
            self.send_error(404)
            return
        super().do_GET()


def request(page, blob):
    return page.evaluate("data=>viewer.open(new Uint8Array(data))", list(blob))


def snapshot(page):
    return page.evaluate("""()=>{
        const host=document.querySelector('#page'), selection=getSelection();
        selection.selectAllChildren(host);
        const selected=selection.toString();
        selection.removeAllRanges();
        const box=el=>{const {x,y,width,height}=el.getBoundingClientRect();return [x,y,width,height]};
        const items=Array.from(host.querySelectorAll('svg>svg'), g=>{
            const rect=g.querySelector('rect'), text=g.querySelector('text');
            return {order:+g.dataset.order,row:+g.dataset.row||0,col:+g.dataset.column||0,
                box:box(rect),fill:rect.getAttribute('fill'),text:text?.textContent??'',
                glyph:text?box(text):null}
        });
        return {items,selected,history:viewer.historyLength,text:host.textContent,
            children:host.childElementCount,guide:host.outerHTML.includes('GUIDE')};
    }""")


def a11y(session):
    return [n['name']['value'] for n in session.send('Accessibility.getFullAXTree')['nodes']
            if not n['ignored'] and n['role']['value']=='StaticText']


def check(key, expected, obs, png):
    kind = key.split('/')[1]
    rows = obs['items']
    texts = ['0','9'] if kind=='s' else expected['text']
    ensure([r['text'] for r in rows if r['text']]==texts and obs['ax']==texts, (key,obs))
    ensure(obs['children']==1 and not obs['guide'] and obs['text']==''.join(texts)
           and ''.join(obs['selected'].split())==obs['text'],(key,obs))
    image = Image.open(BytesIO(png)).convert("RGB")
    ensure(image.size==(1280,880),key)
    if kind=='p':
        expected_items=[(0,0,'TITLE',[96,48,384,96])]
        color=ImageColor.getrgb('#'+expected['fill'])
        ensure(rows[0]['fill']=='#'+expected['fill'],key)
        for x,y in [(110,60),(450,120),(470,52),(105,139)]:
            ensure(image.getpixel((x,y))==color,key)
        for x,y in [(95,60),(110,47),(480,60),(110,144)]:
            ensure(image.getpixel((x,y))==(255,255,255),key)
    elif kind=='s':
        expected_items=[(7,3,'',[160,144,80,24]),(7,4,'0',[240,144,80,24]),(8,1,'9',[0,168,80,24])]
    else:
        col=expected['rightColumn']
        x=(col-1)*1000/15
        expected_items=[(1,1,'L',[0,0,x,32]),(1,col,'R',[x,0,1000/15,32])]
    ensure(len(rows)==len(expected_items),key)
    for order,(row,col,text,box) in enumerate(expected_items):
        item=rows[order]
        ensure((item['order'],item['row'],item['col'],item['text'])==(order,row,col,text),key)
        ensure(all(abs(a-b)<=0.5 for a,b in zip(item['box'],box)),(key,item))
        x,y,w,h=box
        pixels=image.crop((round(x+1),round(y+1),round(x+w-1),round(y+h-1)))
        if text:
            tx,ty,tw,th=item['glyph']
            ensure(x<=tx<tx+tw<=x+w and y<=ty<ty+th<=y+h,key)
            ensure(len(set(pixels.getdata()))>1,(key,"no glyph pixels"))
        else:
            ensure(item['glyph'] is None and len(set(pixels.getdata()))==1,key)


def run(page, session):
    observed={}
    data=fixtures()
    old=None
    count=0
    for key,case in data.items():
        exp=case['expected']
        blob=pack(components(key,case['parts']))
        status=request(page,blob)
        obs=snapshot(page)
        obs['ax']=a11y(session)
        png=page.screenshot()
        obs['png']=sha256(png).hexdigest()
        if 'drawing' in exp:
            count+=1
            ensure(status=='ok' and obs['history']==count,(key,status,obs))
            check(key,exp['drawing'],obs,png)
            if key in SAMPLES:
                (SHOTS/(SAMPLES[key]+'.png')).write_bytes(png)
            old=obs
            page.evaluate("()=>window.previous=document.querySelector('#page').firstChild")
        else:
            wanted=next(k+':'+v for k,v in exp.items() if v!='ok')
            ensure(status==wanted and old==obs,(key,wanted,status,old,obs))
            ensure(page.evaluate("()=>previous===document.querySelector('#page').firstChild"),key)
        observed[key]={'status':status,'display':obs}
    ensure(count==18,'success count')
    (OUT/'browser.json').write_text(json.dumps(observed,indent=2)+'\n')
    print(f'Chromium synthetic ZIP: {len(observed)}, displayed {count}, unchanged {len(observed)-count}')
    return pack(components('Strict/p/inherit',data['Strict/p/inherit']['parts']))


def main():
    SHOTS.mkdir(parents=True,exist_ok=True)
    font=subprocess.check_output(['fc-match','-f','%{file}','Liberation Sans'],text=True)
    ensure(sha256(Path(font).read_bytes()).hexdigest()=='bade59d822652f76e6941aa87b40a87c13d1cc70db98ededb5011127efafd1d3','font')
    handler=partial(Static,directory=str(SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as api:
        Thread(target=server.serve_forever,daemon=True).start()
        origin='http://127.0.0.1:'+str(server.server_port)
        browser=api.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox'])
        ensure(browser.version=='156.0.8078.79',browser.version)
        page=browser.new_page(viewport={'width':1280,'height':880},device_scale_factor=1,service_workers='block')
        errors=[]
        def route(r):
            if r.request.url not in [origin+p for p in ['/', '/view.js','/worker.js','/wasm.wasm']]:
                errors.append('unexpected request')
                return r.abort()
            r.continue_()
        page.context.route('**/*',route)
        page.on('pageerror',lambda exc: errors.append(str(exc)[:100]))
        page.goto(origin)
        page.wait_for_function('!!window.viewer',timeout=5000)
        ensure(page.evaluate('()=>[devicePixelRatio,visualViewport.scale,scrollX,scrollY]')==[1,1,0,0],'zoom')
        session=page.context.new_cdp_session(page)
        blob=run(page,session)
        adversarial(page,blob)
        ensure(not errors,errors)
        browser.close()
        server.shutdown()


def adversarial(page,blob):
    # Obtain the unmodified production-path candidate from a dedicated Worker.
    result=page.evaluate("""async data=>{
        const bytes=()=>new Uint8Array(data);
        const real=window.Worker;
        const source=await new Promise((resolve,reject)=>{
            const w=new real('./worker.js',{type:'module'});
            w.onmessage=e=>{resolve(e.data);w.terminate()};
            w.onerror=reject;
            w.postMessage(bytes().buffer);
        });
        if(parseSvg(source).textContent!=='TITLE')throw Error('source');
        const bad=[
            source.replace('TITLE','<image href="https://example.invalid/"/>'),
            source.replace('TITLE','<script>throw 1</script>'),
            source.replace('<rect ','<rect onload="throw 1" '),
            source.replace('#CC0000','url(https://example.invalid/)'),
            source.replace('TITLE','&unknown;'),
            source.replace('TITLE','<use href="#missing"/>'),
            source.replace('TITLE','<foreignObject/>'),
            source.replace('TITLE','<a href="javascript:void(0)"/>'),
            source.replace('x="96.0000"', 'x="97.0000"'),
            source.replace('<text x="100.0000"', '<text x="900.0000"'),
            source.replace('TITLE','A'.repeat(262145)),
            source+' '.repeat(1048576),
            source.slice(0,-1)
        ];
        let rejected=0;
        for(const s of bad){
            if(s===source) throw Error('unchanged mutation '+rejected);
            try{parseSvg(s)}catch{rejected++; continue}
            throw Error('accepted unsafe input '+rejected);
        }
        const safe=parseSvg(source.replace('TITLE','&lt;tag&gt;&amp;'));
        if(safe.textContent!=='<tag>&'||safe.querySelector('tag'))throw Error('escape');
        const host=document.querySelector('#page'), old=host.firstChild, h=viewer.historyLength;
        function retained(){
            if(host.firstChild!==old || viewer.historyLength!==h)throw Error('unexpected commit');
        }
        const limit=await viewer.open(new Uint8Array(1048577));
        retained();
        const cancelled=viewer.open(bytes());viewer.cancel();
        if(await cancelled!=='cancelled')throw Error('cancel');
        retained();
        let fired=false;
        try{
            window.Worker=class extends EventTarget{
                postMessage(){setTimeout(()=>{
                    fired=true;
                    const e=new MessageEvent('message',{data:bad[0]});
                    this.onmessage?.(e);this.dispatchEvent(e);
                },0)}
                terminate(){}
            };
            const rejected=await viewer.open(bytes());
            if(!fired||rejected!=='viewer:invalid')throw Error('worker injection '+rejected);
            retained();
        }finally{window.Worker=real}
        const a=viewer.open(bytes()), b=viewer.open(bytes());
        const pair=await Promise.all([a,b]);
        if(pair.join()!=='cancelled,ok'||viewer.historyLength!==h+1)throw Error('race '+pair);
        return {rejected,limit,cancelled:true,invalidWorker:fired,pair};
    }""",list(blob))
    ensure(result['limit']=='package:limit',result)
    # A valid candidate cannot be replaced by a missing or external dependency.
    for profile in ['Strict','Transitional']:
        key=profile+'/p/inherit'
        for mode in ('missing','external'):
            files=components(key,fixtures()[key]['parts'])
            if mode=='missing':
                del files['ppt/slideLayouts/slideLayout1.xml']
            else:
                k='ppt/slides/_rels/slide1.xml.rels'
                files[k]=files[k].replace('Target=','TargetMode="External" Target=')
            old=snapshot(page)
            status=request(page,pack(files))
            ensure(status.startswith('package:') and snapshot(page)==old,(key,mode,status))
            result[profile+'/'+mode]=status
    key='Strict/w/implicit'
    parts=[x.replace('>L<','>&lt;&amp;&gt;<') for x in fixtures()[key]['parts']]
    ensure(request(page,pack(components(key,parts)))=='ok' and snapshot(page)['text']=='<&>R','entity roundtrip')
    print('adversarial',result)


if __name__=='__main__':
    main()
