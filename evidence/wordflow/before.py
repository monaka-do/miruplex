"""Isolated pre-change capture, not rerun in the candidate checks."""
import sys, json
from pathlib import Path
E=Path(__file__).resolve().parent
sys.path.insert(0,str(E.parents[1]/'tests/rebuild'))
from advance_observe import *
from rich_screen import distinct,DUPLICATES
def corpus():
    src,_=controls()
    yield WORD,*src[WORD]
    for k in DUPLICATES:
        raw,pages=src[k]
        yield k,distinct(raw),pages
    for ext,r in json.loads((E.parent/'advance-office/source.json').read_bytes()).items():
        yield ext,(E.parent/'advance-office/files'/r['file']).read_bytes(),r['pages']
def check(site,out):
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(CandidateHandler,directory=str(site)))
    server.served=[]
    thread=Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        with sync_playwright() as pw, pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox']) as b:
            page=b.new_page(viewport=dict(width=1280,height=880),device_scale_factor=1,service_workers='block')
            base=f'http://127.0.0.1:{server.server_port}'
            allowed={base+p for p in ['/','/worker.js','/view.js','/wasm.wasm']}
            errors=[]
            def route(r):
                if r.request.url in allowed and r.request.method=='GET':return r.continue_()
                errors.append('external')
                return r.abort()
            page.context.route('**/*',route)
            page.goto(base+'/#reader')
            page.wait_for_function("typeof reader?.openSection==='function'")
            page.evaluate(AUDIT)
            data=dict(browser=b.version,assets={f.name:digest(f.read_bytes())for f in site.iterdir()},pages={})
            for n,(key,raw,pages) in enumerate(corpus(),1):
                for pos,rows in enumerate(pages,1):
                    reply=page.evaluate(OPEN,[b64encode(raw).decode(),n,pos])
                    assert reply['result']=='ok'
                    body=json.loads(reply['receipts'][0]['source'])
                    obs=page.evaluate(OBS)
                    label=key.replace('/','-')+'-'+str(pos)
                    png=page.screenshot(full_page=True)
                    (out/(label+'.png')).write_bytes(png)
                    elem={}
                    for (uid,_),r,i in zip(rows,obs,body['items'],strict=True):
                        elem[uid]=dict(r,rect=i['rect'])
                    data['pages'][label]=dict(doc=key,pos=pos,sha256=digest(raw),png=digest(png),elements=elem)
            assert not errors and len(server.served)==15
            (out/'observations.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
if __name__=='__main__':
    out=E/'before'
    out.mkdir(exist_ok=True)
    check(ROOT/'target/wordflow/old/site',out)
