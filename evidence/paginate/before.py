"""Measure the pinned Wordflow build on the same report mutations, off network."""
from pathlib import Path
from http.server import ThreadingHTTPServer
from threading import Thread
from functools import partial
from base64 import b64encode
import json,sys,subprocess,os
from playwright.sync_api import sync_playwright

E=Path(__file__).resolve().parent
ROOT=E.parents[1]
sys.path.insert(0,str(ROOT/'tests/rebuild'))
from candidate_browser import CandidateHandler, browser_font
from format_screen import AUDIT, OPEN
from paginate import make_inputs, digest

old=ROOT/'target/paginate/old'
proof=json.loads((E.parent/'wordflow/rebuild.json').read_bytes())
assert {p.name:digest(p.read_bytes()) for p in (old/'site').iterdir()}==proof['assets']
binary=digest((old/'office').read_bytes())
assert binary==json.loads((E.parent/'wordflow/result.json').read_bytes())['binary']
out=dict(wasm=proof['wasm'],binary=binary,checks={})
with ThreadingHTTPServer(('127.0.0.1',0),partial(CandidateHandler,directory=str(old/'site'))) as server,sync_playwright() as pw:
    server.served=[]
    t=Thread(target=server.serve_forever,daemon=True)
    t.start()
    try:
        with pw.chromium.launch(executable_path=os.getenv('CHROME_BIN','/usr/bin/chromium'),args=['--no-sandbox']) as browser:
            page=browser.new_page(viewport=dict(width=1280,height=880),device_scale_factor=1,service_workers='block')
            host='http://127.0.0.1:'+str(server.server_port)
            allowed={host+s for s in ['/','/view.js','/worker.js','/wasm.wasm']}
            errors=[]
            def intercept(route):
                if route.request.url in allowed and route.request.method=='GET':
                    return route.continue_()
                errors.append('unexpected request')
                return route.abort()
            page.context.route('**/*',intercept)
            page.goto(host+'/#reader')
            page.wait_for_function("typeof reader?.openSection==='function'")
            page.evaluate(AUDIT)
            out.update(browser=browser.version,font=browser_font(page,page.context.new_cdp_session(page)))
            for idx,(key,data,_) in enumerate(make_inputs(),1):
                status=json.loads(subprocess.check_output([old/'office'],input=data,timeout=20))['status']
                reply=page.evaluate(OPEN,[b64encode(data).decode(),idx,1])
                state=reply['state']
                rendered=reply['result']=='ok'
                assert state['live']==state['queue']==0 and state['executions']==state['releases']==idx
                assert rendered==bool(page.locator('#page>svg').count())==(state['history']==1)
                rec=dict(sha256=digest(data),native=status,load=state['load'],result=reply['result'],visible=rendered)
                out['checks'][key]=rec
                print(key,status,rec['load'],rec['result'],flush=True)
            assert not errors and server.served==[out['wasm']]*8
    finally:
        server.shutdown()
        t.join()
(E/'before.json').write_text(json.dumps(out,indent=2)+'\n')
