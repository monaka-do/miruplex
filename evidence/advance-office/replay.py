"""Additional report corpus. Strict engine, actual Chromium worker, no deployment."""
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from functools import partial
from base64 import b64encode
import sys,os,json,subprocess
from playwright.sync_api import sync_playwright

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parents[1]/'tests/rebuild'))
import rich_screen as screen
from candidate_browser import CandidateHandler,vertical,WASM,browser_font,ensure
from formats import BIN,digest
from advance_observe import OBS

src=json.loads((D/'source.json').read_bytes())
proof=json.loads((D.parent/'advance/controls/word.json').read_bytes())
report=dict(binary=digest(BIN.read_bytes()),wasm=digest(WASM.read_bytes()),documents={})
assert all(report[k]==proof[k] for k in ('binary','wasm'))
screen.SHOTS=D/'screen'
screen.SHOTS.mkdir(exist_ok=True)
def check(page,session,ext,num):
    s=src[ext]
    data=(D/'files'/s['file']).read_bytes()
    assert digest(data)==s['sha256']
    cli=json.loads(subprocess.check_output([BIN],input=data,timeout=30))
    assert cli['status']==cli['load']=='strict' and len(cli['pages'])==len(s['pages'])
    key=s['file']
    result=report['documents'][key]=dict(sha256=s['sha256'],load='strict',pages=[])
    for pos,(want,host) in enumerate(zip(s['pages'],cli['pages'],strict=True),1):
        print(ext,pos,flush=True)
        assert len(host['items'])==len(want)
        for (uid,row),item in zip(want,host['items'],strict=True):
            assert row['text']==item['text'],(uid,row['text'],item['text'])
            if ext=='pptx':
                assert row['fill']==item['fill']
                if not row['text']:screen.PAINT[key,uid]=row['fill']
        reply=page.evaluate(screen.READ,[b64encode(data).decode(),num,pos])
        state=reply['state']
        assert (pos!=1 or reply['cleared']) and not reply['unchanged'] and state['history']==pos and state['committed']==state['generation']
        assert reply['result']=='ok' and state['load']=='strict' and state['position']==pos,(key,pos,reply['result'],state)
        assert state['live']==state['queue']==0 and state['executions']==state['releases'] and state['peak']<=state['budget']
        size,items,wireHash=screen.worker(reply,data,cli['kind'],pos,want,(key,pos))
        assert all(abs(x-y)<.001 for x,y in zip(size,host['size'],strict=True))
        observed=page.evaluate(OBS)
        ev=screen.capture(page,session,key,cli['kind'],pos,want,state,size,items)
        ev.update(workerSha256=wireHash,compressed=[],wrapped=[],position=pos)
        for (uid,r),det,obs,it,orig in zip(want,ev['elements'],observed,items,host['items'],strict=True):
            assert it['text']==orig['text'] and all(abs(x-y)<.001 for x,y in zip(it['rect'],orig['rect'],strict=True))
            if any(l['compressed'] for l in obs['lines']):ev['compressed'].append(uid)
            if len(obs['lines'])>1 and ext=='xlsx':ev['wrapped'].append(uid)
            if obs['lines']:
                det.update(lines=[dict(x=l['xy'][0],text=l['text']) for l in obs['lines']])
            if ext=='docx' and r['kind']=='paragraph':
                det['anchorOffset']=round(obs['lines'][0]['xy'][0]-obs['box'][0]-(obs['box'][2] if uid=='footer' else 0),3)
        result['pages'].append(ev)
        print('checked',len(items),'compressed',len(ev['compressed']),'wrap',len(ev['wrapped']),flush=True)
with ThreadingHTTPServer(('127.0.0.1',0),partial(CandidateHandler,directory=str(vertical.SITE))) as server,sync_playwright() as pw:
    server.served=[]
    thread=Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        with pw.chromium.launch(executable_path=os.environ.get('CHROME_BIN','/usr/bin/chromium'),args=['--no-sandbox']) as browser:
            report['browser']=browser.version
            page=browser.new_page(viewport=dict(width=1280,height=880),device_scale_factor=1,service_workers='block')
            base=f'http://127.0.0.1:{server.server_port}'
            allowed={base+p for p in ['/','/worker.js','/view.js','/wasm.wasm']}
            errors=[]
            def route(r):
                if r.request.url in allowed and r.request.method=='GET':return r.continue_()
                errors.append('unexpected request')
                return r.abort()
            page.context.route('**/*',route)
            for event in ('pageerror','console','websocket','popup'):
                page.on(event,lambda *_:errors.append('page issue'))
            page.goto(base+'/#reader')
            page.wait_for_function("typeof reader?.openSection==='function'")
            session=page.context.new_cdp_session(page)
            report['font']=browser_font(page,session)
            page.evaluate(screen.AUDIT)
            for i,ext in enumerate(src,1):check(page,session,ext,i)
            report['network']=dict(responses=len(server.served),blocked=len(errors))
            assert not errors and len(server.served)==9 and set(server.served)=={report['wasm']},errors
            page.close()
    finally:
        server.shutdown()
        thread.join()
(D/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
