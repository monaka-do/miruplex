"""Same observation protocol for snapshots on both sides of the four changes."""
from base64 import b64encode
from functools import partial
from http.server import ThreadingHTTPServer
import json
import os
from threading import Thread
from playwright.sync_api import sync_playwright

from candidate_browser import CandidateHandler, ROOT, ensure, browser_font, vertical
from formats import digest, unpack
from rich import pack
from rich_screen import controls, OPEN, AUDIT

OLD = ROOT/'target/advance/before/site'
EXCEL = 'examples/tracker.xlsx'
SLIDE = 'examples/meeting.pptx'
WORD = 'examples/plan.docx'
PART = 'xl/worksheets/sheet1.xml'


def cases():
    source,_ = controls()
    for key in (WORD,SLIDE,EXCEL):
        raw, pages = source[key]
        yield key,raw,pages
    for name,old,new in [
        ('missing',b'<f>SUM(E3:E7)</f><v>18</v>',b'<f>SUM(E3:E7)</f>'),
        ('narrow',b'width="24.7109375"',b'width="14.7109375"')]:
        parts = unpack(source[EXCEL][0])
        ensure(old in parts[PART],name)
        parts[PART] = parts[PART].replace(old,new,1)
        yield name+'.xlsx',pack(parts),source[EXCEL][1]


OBS = """()=>{
 const host=document.querySelector('#page'), root=host.querySelector('svg');
 const box=n=>{const b=n.getBoundingClientRect();return [b.x,b.y,b.width,b.height]};
 const line=t=>{
    const b=box(t),c=getComputedStyle(t),m=t.getScreenCTM();
    const p=new DOMPoint(t.x.baseVal.getItem(0).value,t.y.baseVal.getItem(0).value).matrixTransform(m);
    return {text:t.textContent,box:b,xy:[p.x,p.y],anchor:c.textAnchor,ink:c.fill,px:parseFloat(c.fontSize),
            family:c.fontFamily,bold:Number(c.fontWeight)>=600,italic:c.fontStyle==='italic',
            compressed:t.hasAttribute('textLength'),scale:[m.a,m.d]};
 };
 if(!root)return [];
 return Array.from(root.querySelectorAll('[data-order]'),g=>{
    const r=g.querySelector('rect');
    return {order:Number(g.dataset.order),row:Number(g.dataset.row),col:Number(g.dataset.column),
            box:box(g),fill:getComputedStyle(r).fill,stroke:getComputedStyle(r).stroke,
            lines:Array.from(g.querySelectorAll('text'),line),filter:getComputedStyle(g).filter,
            notice:g.getAttribute('aria-label')};
 });
}"""


def collect(site, path):
    path.mkdir(exist_ok=True,parents=True)
    assets={f.name:digest(f.read_bytes()) for f in site.iterdir() if f.is_file()}
    target=assets['wasm.wasm']
    handler=partial(CandidateHandler,directory=str(site))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as pw:
        server.served=[]
        t=Thread(target=server.serve_forever,daemon=True)
        t.start()
        try:
            with pw.chromium.launch(args=['--no-sandbox'],executable_path=(
                  None if os.environ.get('GITHUB_ACTIONS')=='true' else os.environ.get('CHROME_BIN','/usr/bin/chromium'))) as browser:
                page=browser.new_page(viewport=dict(width=1280,height=880),device_scale_factor=1,
                                      service_workers='block')
                base=f'http://127.0.0.1:{server.server_port}'
                allowed={base+p for p in ['/','/worker.js','/view.js','/wasm.wasm']}
                errors=[]
                def route(r):
                    if r.request.url in allowed and r.request.method=='GET':
                        return r.continue_()
                    errors.append('external')
                    return r.abort()
                page.context.route('**/*',route)
                for e in ('pageerror','console','websocket','popup'):
                    page.on(e,lambda *_:errors.append('page error'))
                page.goto(base+'/#reader')
                page.wait_for_function("typeof reader?.openSection==='function'")
                session=page.context.new_cdp_session(page)
                report=dict(browser=browser.version,assets=assets,font=browser_font(page,session),pages={})
                page.evaluate(AUDIT)
                for num,(key,data,pages) in enumerate(cases(),1):
                    for pos,expected in enumerate(pages,1):
                        reply=page.evaluate(OPEN,[b64encode(data).decode(),num,pos])
                        if key=='narrow.xlsx' and site==OLD and reply['result']=='viewer:invalid':
                            ensure(not page.evaluate(OBS) and reply['state']['history']==0,'stale narrow')
                            report['pages']['narrow.xlsx-1']=dict(sha256=digest(data),document=key,pos=pos,
                                                               rejected='viewer:invalid',elements={})
                            continue
                        ensure(reply['result']=='ok' and len(reply['receipts'])==1,(key,reply['result']))
                        section=json.loads(reply['receipts'][0]['source'])
                        obs=page.evaluate(OBS)
                        ensure(len(obs)==len(expected)==len(section['items']),(key,len(obs)))
                        label=key.replace('/','-')+'-'+str(pos)
                        png=page.screenshot(full_page=True)
                        (path/(label+'.png')).write_bytes(png)
                        elements={}
                        for i,((uid,_),row,item) in enumerate(zip(expected,obs,section['items'],strict=True)):
                            ensure(i==row['order'] and (item['row'],item['col'])==(row['row'],row['col']),uid)
                            elements[uid]=dict(row,wire=item)
                        report['pages'][label]=dict(sha256=digest(data),document=key,pos=pos,
                               screenshot=digest(png),size=section['size'],elements=elements)
                report['requests']=len(server.served)
                ensure(not errors and len(server.served)==6 and set(server.served)=={target},errors)
                page.close()
        finally:
            server.shutdown()
            t.join()
    (path/'observations.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print('Observation',target[:12],len(report['pages']))
    return report


if __name__=='__main__':
    import sys
    if sys.argv[1:]==['--before']:
        ensure(digest((OLD/'wasm.wasm').read_bytes())=='649447684dfa919322f8b93258b530e16280fa97841878c2261613e5eddfbe18','old build')
        collect(OLD,ROOT/'target/evidence/advance/before')
    else:
        collect(vertical.SITE,ROOT/'target/advance/current')
